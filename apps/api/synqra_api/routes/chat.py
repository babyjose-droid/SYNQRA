"""Unified chat with routing, SSE streaming, usage metering and credits."""

import json
import time
import uuid
from collections.abc import AsyncIterator
from typing import Any

from fastapi import APIRouter
from fastapi.responses import StreamingResponse
from sqlalchemy import select

from ..billing import cost_credits, current_balance, estimate_credits, post_ledger
from ..config import get_settings
from ..db import session_scope
from ..deps import ContextDep, SessionDep
from ..errors import APIError
from ..files.retrieval import build_context, search
from ..models import Conversation, Message, TenantSettings, UsageEvent
from ..providers import ChatMessage, GenerateRequest, ProviderError, Usage, get_registry
from ..providers.base import estimate_tokens
from ..providers.registry import ModelSpec
from ..ratelimit import check_rate_limit
from ..routing import route
from ..schemas import ChatIn, ConversationOut, MessageOut, ModelOut

router = APIRouter(prefix="/v1", tags=["chat"])

SYSTEM_PROMPT = (
    "You are SYNQRA, a helpful, accurate assistant inside a unified AI workspace. "
    "Be concise, say when you are unsure, and never claim to have taken actions you did not take."
)
HISTORY_LIMIT = 20


def sse(event: str, data: dict[str, Any]) -> str:
    return f"event: {event}\ndata: {json.dumps(data, default=str)}\n\n"


@router.get("/models", response_model=list[ModelOut])
async def list_models() -> list[ModelOut]:
    return [
        ModelOut(
            id=m.id,
            provider=m.provider,
            display_name=m.display_name,
            context_tokens=m.context_tokens,
            price_input=m.price_input,
            price_output=m.price_output,
        )
        for m in get_registry().available()
    ]


async def _conversation(session: SessionDep, ctx: ContextDep, conv_id: uuid.UUID) -> Conversation:
    conv = await session.scalar(
        select(Conversation).where(Conversation.id == conv_id, Conversation.workspace_id == ctx.workspace.id)
    )
    if conv is None:
        raise APIError(404, "not_found", "Conversation not found")
    return conv


@router.post("/chat/completions")
async def chat(body: ChatIn, session: SessionDep, ctx: ContextDep) -> StreamingResponse:
    settings, registry = get_settings(), get_registry()
    await check_rate_limit(f"chat:{ctx.user.id}")

    if body.conversation_id:
        conv = await _conversation(session, ctx, body.conversation_id)
    else:
        conv = Conversation(
            workspace_id=ctx.workspace.id,
            created_by=ctx.user.id,
            title=body.message.strip()[:60] or "New chat",
            mode=body.mode,
        )
        session.add(conv)
        await session.flush()

    history = list(
        (
            await session.scalars(
                select(Message)
                .where(Message.conversation_id == conv.id)
                .order_by(Message.created_at.desc())
                .limit(HISTORY_LIMIT)
            )
        ).all()
    )[::-1]
    messages = [ChatMessage(role="user" if m.role == "user" else "assistant", content=m.content) for m in history]
    messages.append(ChatMessage(role="user", content=body.message))

    system = SYSTEM_PROMPT
    citations: list[dict[str, Any]] = []
    if body.knowledge_base_ids or body.file_ids:
        hits = await search(
            session, ctx.workspace.id, ctx.user.id, body.message, kb_ids=body.knowledge_base_ids, file_ids=body.file_ids
        )
        if hits:
            system = SYSTEM_PROMPT + "\n\n" + build_context(hits)
            citations = [
                {"n": i, "file_id": h.file_id, "filename": h.filename, "location": h.location}
                for i, h in enumerate(hits, start=1)
            ]
    input_estimate = estimate_tokens(system + "".join(m.content for m in messages))

    tenant = await session.get(TenantSettings, ctx.workspace.id)
    decision = route(
        registry,
        body.message,
        context_tokens=input_estimate + settings.max_output_tokens,
        allowed_providers=tenant.allowed_providers if tenant else None,
        preferred_model=body.model_preference if body.mode == "expert" else None,
    )
    if decision.primary is None:
        raise APIError(422, "no_eligible_model", "No enabled model meets this task's requirements")

    estimate = estimate_credits(decision.primary, input_estimate, settings.max_output_tokens)
    if await current_balance(session, ctx.workspace.id) < estimate:
        raise APIError(402, "insufficient_credits", f"This task needs about {estimate} credits; top up to continue")

    session.add(Message(conversation_id=conv.id, workspace_id=ctx.workspace.id, role="user", content=body.message))
    await session.commit()

    ws_id, user_id, conv_id = ctx.workspace.id, ctx.user.id, conv.id
    chain: list[ModelSpec] = [decision.primary, *decision.fallbacks[:1]]

    async def events() -> AsyncIterator[str]:
        started = time.monotonic()
        text_parts: list[str] = []
        usage: Usage | None = None
        used: ModelSpec | None = None
        error: ProviderError | None = None
        if citations:
            yield sse("citations", {"sources": citations})
        for attempt, spec in enumerate(chain):
            used, error = spec, None
            yield sse(
                "route",
                {
                    "conversation_id": conv_id,
                    "model_id": spec.id,
                    "provider": spec.provider,
                    "display_name": spec.display_name,
                    "intent": decision.intent,
                    "reason": decision.reason if attempt == 0 else "fallback after provider error",
                    "estimated_credits": estimate_credits(spec, input_estimate, settings.max_output_tokens),
                    "fallback_model_id": chain[attempt + 1].id if attempt + 1 < len(chain) else None,
                },
            )
            try:
                req = GenerateRequest(
                    model_id=spec.id, messages=messages, system=system, max_tokens=settings.max_output_tokens
                )
                async for chunk in registry.provider_for(spec).stream(req):
                    if chunk.text:
                        text_parts.append(chunk.text)
                        yield sse("token", {"text": chunk.text})
                    if chunk.usage:
                        usage = chunk.usage
                break
            except ProviderError as exc:
                error = exc
                if text_parts or not exc.retryable:
                    break  # never silently switch models mid-answer
        assert used is not None
        text = "".join(text_parts)
        if usage is None or (usage.input_tokens == 0 and usage.output_tokens == 0):
            usage = Usage(input_estimate, estimate_tokens(text) if text else 0)
        credits = cost_credits(used, usage.input_tokens, usage.output_tokens) if text else 0
        latency_ms = int((time.monotonic() - started) * 1000)
        outcome = "ok" if error is None else ("partial" if text else "error")

        async with session_scope() as s:
            msg_id = None
            if text:
                msg = Message(
                    conversation_id=conv_id,
                    workspace_id=ws_id,
                    role="assistant",
                    content=text,
                    provider=used.provider,
                    model_id=used.id,
                    input_tokens=usage.input_tokens,
                    output_tokens=usage.output_tokens,
                )
                s.add(msg)
                await s.flush()
                msg_id = msg.id
            event = UsageEvent(
                workspace_id=ws_id,
                user_id=user_id,
                conversation_id=conv_id,
                provider=used.provider,
                model_id=used.id,
                intent=decision.intent,
                input_tokens=usage.input_tokens,
                output_tokens=usage.output_tokens,
                credits=credits,
                latency_ms=latency_ms,
                outcome=outcome,
            )
            s.add(event)
            await s.flush()
            entry = await post_ledger(s, ws_id, "debit", -credits, reference_id=f"usage:{event.id}")
            await s.commit()

        yield sse(
            "usage",
            {
                "input_tokens": usage.input_tokens,
                "output_tokens": usage.output_tokens,
                "credits": credits,
                "balance_after": entry.balance_after,
                "latency_ms": latency_ms,
            },
        )
        if error is not None:
            yield sse("error", {"code": "provider_error", "message": "The model provider failed. Please retry."})
        else:
            yield sse("done", {"message_id": msg_id})

    return StreamingResponse(
        events(), media_type="text/event-stream", headers={"Cache-Control": "no-cache", "X-Accel-Buffering": "no"}
    )


@router.get("/conversations", response_model=list[ConversationOut])
async def conversations(session: SessionDep, ctx: ContextDep) -> list[Conversation]:
    rows = await session.scalars(
        select(Conversation)
        .where(Conversation.workspace_id == ctx.workspace.id)
        .order_by(Conversation.created_at.desc())
        .limit(50)
    )
    return list(rows.all())


@router.get("/conversations/{conv_id}/messages", response_model=list[MessageOut])
async def conversation_messages(conv_id: uuid.UUID, session: SessionDep, ctx: ContextDep) -> list[Message]:
    conv = await _conversation(session, ctx, conv_id)
    rows = await session.scalars(
        select(Message)
        .where(Message.conversation_id == conv.id, Message.workspace_id == ctx.workspace.id)
        .order_by(Message.created_at)
    )
    return list(rows.all())
