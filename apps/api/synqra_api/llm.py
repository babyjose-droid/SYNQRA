"""Non-streaming LLM calls for tasks and agents: routing, fallback, budget checks, metering and credits."""

import time
import uuid
from dataclasses import dataclass

from sqlalchemy.ext.asyncio import AsyncSession

from .billing import cost_credits, current_balance, estimate_credits, post_ledger
from .config import get_settings
from .models import TenantSettings, UsageEvent
from .providers import ChatMessage, GenerateRequest, ProviderError, Usage, get_registry
from .providers.base import estimate_tokens
from .routing import health as provider_health
from .routing import route


class BudgetExceeded(Exception):
    pass


class NoCredits(Exception):
    pass


@dataclass(frozen=True)
class LLMResult:
    text: str
    model_id: str
    provider: str
    credits: int
    usage: Usage


async def generate(
    session: AsyncSession,
    *,
    workspace_id: uuid.UUID,
    user_id: uuid.UUID,
    prompt: str,
    system: str,
    route_hint: str | None = None,
    budget_remaining: int | None = None,
    max_tokens: int | None = None,
    model_id: str | None = None,
) -> LLMResult:
    """Route by `route_hint` (or the prompt), check budget and balance, call with fallback, charge credits.
    The caller commits the session."""
    settings, registry = get_settings(), get_registry()
    max_tokens = max_tokens or settings.max_output_tokens
    tenant = await session.get(TenantSettings, workspace_id)
    input_est = estimate_tokens(system + prompt)
    decision = route(
        registry,
        route_hint or prompt,
        context_tokens=input_est + max_tokens,
        allowed_providers=tenant.allowed_providers if tenant else None,
        preferred_model=model_id,
    )
    if decision.primary is None:
        raise ProviderError("No eligible model", retryable=False)
    if model_id and decision.primary.id != model_id:
        raise ProviderError(f"Model {model_id} is not available to this workspace", retryable=False)
    chain = [decision.primary] if model_id else [decision.primary, *decision.fallbacks[:1]]
    estimate = estimate_credits(decision.primary, input_est, max_tokens)
    if budget_remaining is not None and estimate > budget_remaining:
        raise BudgetExceeded(f"Step needs about {estimate} credits; {budget_remaining} left in the task budget")
    if await current_balance(session, workspace_id) < estimate:
        raise NoCredits("Not enough credits")

    messages = [ChatMessage(role="user", content=prompt)]
    last_error: ProviderError | None = None
    for spec in chain:
        started = time.monotonic()
        parts: list[str] = []
        usage: Usage | None = None
        try:
            async for chunk in registry.provider_for(spec).stream(
                GenerateRequest(model_id=spec.id, messages=messages, system=system, max_tokens=max_tokens)
            ):
                if chunk.text:
                    parts.append(chunk.text)
                if chunk.usage:
                    usage = chunk.usage
        except ProviderError as exc:
            provider_health.record_failure(spec.provider, spec.id, exc.retryable)
            last_error = exc
            if parts or not exc.retryable:
                break
            continue
        provider_health.record_success(spec.provider, spec.id, (time.monotonic() - started) * 1000)
        text = "".join(parts)
        if usage is None or usage.input_tokens + usage.output_tokens == 0:
            usage = Usage(input_est, estimate_tokens(text))
        credits = cost_credits(spec, usage.input_tokens, usage.output_tokens)
        event = UsageEvent(
            workspace_id=workspace_id,
            user_id=user_id,
            conversation_id=None,
            provider=spec.provider,
            model_id=spec.id,
            intent=decision.intent,
            input_tokens=usage.input_tokens,
            output_tokens=usage.output_tokens,
            credits=credits,
            latency_ms=int((time.monotonic() - started) * 1000),
            outcome="ok",
        )
        session.add(event)
        await session.flush()
        await post_ledger(session, workspace_id, "debit", -credits, reference_id=f"usage:{event.id}")
        return LLMResult(text, spec.id, spec.provider, credits, usage)
    raise last_error or ProviderError("Provider failed")
