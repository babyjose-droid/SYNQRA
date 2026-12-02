"""Pilot onboarding: first-run checklist, sample content, client analytics events, in-app feedback."""

from pathlib import Path
from typing import Any, Literal

from fastapi import APIRouter
from pydantic import BaseModel, Field
from sqlalchemy import func, select

from ..analytics import CLIENT_EVENTS, clean_props, track
from ..deps import ContextDep, SessionDep
from ..errors import APIError
from ..models import File, Integration, Invite, Message, ProductEvent, ProductFeedback, Task
from ..ratelimit import check_rate_limit
from .files import store_upload

router = APIRouter(prefix="/v1", tags=["onboarding"])
SAMPLE = Path(__file__).resolve().parents[2] / "config" / "samples" / "welcome-guide.md"
SAMPLE_NAME = "sample-northwind-plan.md"


async def _count(session: SessionDep, stmt: Any) -> int:
    return int(await session.scalar(stmt) or 0)


@router.get("/onboarding")
async def onboarding(session: SessionDep, ctx: ContextDep) -> dict[str, Any]:
    ws, uid = ctx.workspace.id, ctx.user.id
    chats = await _count(
        session, select(func.count()).select_from(Message).where(Message.workspace_id == ws, Message.role == "assistant")
    )
    files = await _count(
        session, select(func.count()).select_from(File).where(File.workspace_id == ws, File.status == "ready")
    )
    tasks = await _count(session, select(func.count()).select_from(Task).where(Task.workspace_id == ws))
    team = ctx.workspace.type == "team"
    steps = [
        {"id": "chat", "title": "Ask your first question", "done": chats > 0, "href": "/"},
        {"id": "file", "title": "Upload a file (or load the sample)", "done": files > 0, "href": "/files"},
        {"id": "research", "title": "Run a research task with sources", "done": tasks > 0, "href": "/research"},
    ]
    if team and ctx.role in ("owner", "admin"):
        invites = await _count(session, select(func.count()).select_from(Invite).where(Invite.workspace_id == ws))
        integ = await _count(session, select(func.count()).select_from(Integration).where(Integration.workspace_id == ws))
        steps += [
            {"id": "invite", "title": "Invite a teammate", "done": invites > 0, "href": "/team"},
            {"id": "integration", "title": "Connect Slack or Gmail", "done": integ > 0, "href": "/admin"},
        ]
    dismissed = await _count(
        session,
        select(func.count())
        .select_from(ProductEvent)
        .where(ProductEvent.workspace_id == ws, ProductEvent.user_id == uid, ProductEvent.name == "onboarding_dismissed"),
    )
    done = sum(1 for s in steps if s["done"])
    return {
        "steps": steps,
        "completed": done,
        "total": len(steps),
        "dismissed": dismissed > 0,
        "show": dismissed == 0 and done < len(steps),
    }


@router.post("/onboarding/sample", status_code=201)
async def load_sample(session: SessionDep, ctx: ContextDep) -> dict[str, Any]:
    """Add a fictional sample document to the workspace so new users can try cited file Q&A immediately."""
    existing = await session.scalar(
        select(File).where(File.workspace_id == ctx.workspace.id, File.filename == SAMPLE_NAME, File.status != "deleted")
    )
    if existing is not None:
        return {"file_id": existing.id, "status": existing.status, "created": False}
    track(session, "sample_loaded", ctx.workspace.id, ctx.user.id)
    f = await store_upload(session, ctx, SAMPLE_NAME, SAMPLE.read_bytes())
    return {"file_id": f.id, "status": f.status, "created": True}


class EventIn(BaseModel):
    name: str = Field(max_length=60)
    properties: dict[str, Any] = Field(default_factory=dict)


@router.post("/events", status_code=202)
async def client_event(body: EventIn, session: SessionDep, ctx: ContextDep) -> dict[str, str]:
    if body.name not in CLIENT_EVENTS:
        raise APIError(422, "unknown_event", "Unknown event")
    await check_rate_limit(f"events:{ctx.user.id}", limit=120)
    session.add(
        ProductEvent(
            workspace_id=ctx.workspace.id, user_id=ctx.user.id, name=body.name, properties=clean_props(body.properties)
        )
    )
    await session.commit()
    return {"status": "accepted"}


class ProductFeedbackIn(BaseModel):
    kind: Literal["bug", "idea", "praise", "other"]
    text: str = Field(min_length=3, max_length=2000)
    page: str | None = Field(default=None, max_length=200)


@router.post("/feedback/product", status_code=201)
async def product_feedback(body: ProductFeedbackIn, session: SessionDep, ctx: ContextDep) -> dict[str, str]:
    await check_rate_limit(f"pfeedback:{ctx.user.id}", limit=10)
    session.add(
        ProductFeedback(
            workspace_id=ctx.workspace.id, user_id=ctx.user.id, kind=body.kind, text=body.text.strip(), page=body.page
        )
    )
    await session.commit()
    return {"status": "thanks"}
