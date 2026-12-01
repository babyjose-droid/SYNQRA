"""Durable tasks: research and agent runs, with pause/cancel/resume and approvals."""

import re
import uuid
from typing import Annotated, Any, Literal

from fastapi import APIRouter, Header, Response
from pydantic import BaseModel, Field
from sqlalchemy import select
from sqlalchemy.exc import IntegrityError

from ..analytics import track
from ..billing import current_balance
from ..billing.plans import check_member_cap, require_feature
from ..deps import Context, ContextDep, SessionDep, require_role
from ..errors import APIError
from ..jobs import enqueue
from ..models import Approval, AuditLog, ResearchSource, Task, utcnow
from ..ratelimit import check_rate_limit
from ..research.runner import plan_steps as research_steps
from ..storage import get_storage
from ..studio.exports import MIME, export
from ..tasks.common import TERMINAL, get_steps

router = APIRouter(prefix="/v1", tags=["tasks"])
DEFAULT_BUDGET = 15_000
RUNNERS = {"research": "research.run", "agent": "agent.run"}


class TaskIn(BaseModel):
    task_type: Literal["research", "agent"]
    title: str | None = Field(default=None, max_length=200)
    input: dict[str, Any]
    budget_cap: int = Field(default=DEFAULT_BUDGET, ge=100, le=1_000_000)


async def _task(session: SessionDep, ctx: Context, task_id: uuid.UUID) -> Task:
    t = await session.scalar(select(Task).where(Task.id == task_id, Task.workspace_id == ctx.workspace.id))
    if t is None:
        raise APIError(404, "not_found", "Task not found")
    return t


def _summary(t: Task) -> dict[str, Any]:
    return {
        "id": t.id,
        "task_type": t.task_type,
        "template": t.template,
        "title": t.title,
        "status": t.status,
        "budget_cap": t.budget_cap,
        "credits_used": t.credits_used,
        "error": t.error,
        "created_at": t.created_at,
        "updated_at": t.updated_at,
    }


@router.post("/tasks", status_code=201)
async def create_task(
    body: TaskIn,
    session: SessionDep,
    ctx: ContextDep,
    response: Response,
    idempotency_key: Annotated[str | None, Header(min_length=8, max_length=80)] = None,
) -> dict[str, Any]:
    """Start a task. With an Idempotency-Key, a retried request returns the original task (no double charge)."""
    require_role(ctx, "owner", "admin", "member")
    if idempotency_key:
        prior = await session.scalar(
            select(Task).where(Task.workspace_id == ctx.workspace.id, Task.idempotency_key == idempotency_key)
        )
        if prior is not None:
            response.status_code = 200
            return _summary(prior)
    await check_rate_limit(f"task:{ctx.user.id}", limit=20)
    await check_member_cap(session, ctx.workspace.id, ctx.user.id)
    if await current_balance(session, ctx.workspace.id) < 100:
        raise APIError(402, "insufficient_credits", "Top up credits to start a task")
    if body.task_type == "research":
        question = str(body.input.get("question", "")).strip()
        if not 5 <= len(question) <= 2000:
            raise APIError(422, "invalid_input", "Provide a research question (5–2000 characters)")
        task = Task(
            workspace_id=ctx.workspace.id,
            created_by=ctx.user.id,
            task_type="research",
            title=body.title or question[:200],
            input_json={"question": question},
            budget_cap=body.budget_cap,
        )
        session.add(task)
        await session.flush()
        session.add_all(research_steps(task))
    else:
        from ..agents.runner import create_agent_task

        require_feature(ctx.workspace.plan_id, "agents")
        task = await create_agent_task(session, ctx, body.input, body.title, body.budget_cap)
    task.idempotency_key = idempotency_key
    track(session, "task_created", ctx.workspace.id, ctx.user.id, task_type=body.task_type)
    session.add(
        AuditLog(
            workspace_id=ctx.workspace.id,
            actor_id=ctx.user.id,
            action="task.create",
            resource_type="task",
            resource_id=str(task.id),
            metadata_json={"type": body.task_type},
        )
    )
    try:
        await session.commit()
    except IntegrityError:
        # a concurrent retry with the same Idempotency-Key won the race
        await session.rollback()
        prior = await session.scalar(
            select(Task).where(Task.workspace_id == ctx.workspace.id, Task.idempotency_key == idempotency_key)
        )
        if prior is None:
            raise
        response.status_code = 200
        return _summary(prior)
    await enqueue(RUNNERS[task.task_type], {"task_id": str(task.id)})
    await session.refresh(task)
    return _summary(task)


@router.get("/tasks")
async def list_tasks(session: SessionDep, ctx: ContextDep, task_type: str | None = None) -> list[dict[str, Any]]:
    q = select(Task).where(Task.workspace_id == ctx.workspace.id)
    if task_type:
        q = q.where(Task.task_type == task_type)
    rows = await session.scalars(q.order_by(Task.created_at.desc()).limit(100))
    return [_summary(t) for t in rows.all()]


@router.get("/tasks/{task_id}")
async def get_task(task_id: uuid.UUID, session: SessionDep, ctx: ContextDep) -> dict[str, Any]:
    t = await _task(session, ctx, task_id)
    steps = await get_steps(session, t.id)
    sources = (
        await session.scalars(select(ResearchSource).where(ResearchSource.task_id == t.id).order_by(ResearchSource.n))
    ).all()
    approvals = (await session.scalars(select(Approval).where(Approval.task_id == t.id).order_by(Approval.created_at))).all()
    return {
        **_summary(t),
        "input": t.input_json,
        "output": t.output_json,
        "steps": [
            {
                "id": st.id,
                "seq": st.seq,
                "agent_type": st.agent_type,
                "title": st.title,
                "status": st.status,
                "output": st.output_json,
                "started_at": st.started_at,
                "ended_at": st.ended_at,
            }
            for st in steps
        ],
        "sources": [
            {"n": x.n, "title": x.title, "url": x.url, "snippet": x.snippet, "retrieved_at": x.retrieved_at} for x in sources
        ],
        "approvals": [
            {
                "id": a.id,
                "step_id": a.step_id,
                "action_type": a.action_type,
                "payload": a.payload_json,
                "decision": a.decision,
                "decided_at": a.decided_at,
            }
            for a in approvals
        ],
    }


async def _control(session: SessionDep, ctx: Context, task_id: uuid.UUID, action: str) -> dict[str, Any]:
    t = await _task(session, ctx, task_id)
    if t.created_by != ctx.user.id:
        require_role(ctx, "owner", "admin")
    if t.status in TERMINAL:
        raise APIError(409, "task_finished", f"Task is already {t.status}")
    if action == "pause":
        if t.status not in ("queued", "running"):
            raise APIError(409, "invalid_state", f"Cannot pause a {t.status} task")
        t.status = "paused"
    elif action == "resume":
        if t.status != "paused":
            raise APIError(409, "invalid_state", "Only paused tasks can be resumed")
        t.status = "queued"
    elif action == "cancel":
        t.status = "cancelled"
    session.add(
        AuditLog(
            workspace_id=ctx.workspace.id,
            actor_id=ctx.user.id,
            action=f"task.{action}",
            resource_type="task",
            resource_id=str(t.id),
            metadata_json={},
        )
    )
    await session.commit()
    if action == "resume":
        await enqueue(RUNNERS[t.task_type], {"task_id": str(t.id)})
    await session.refresh(t)
    return _summary(t)


@router.post("/tasks/{task_id}/pause")
async def pause(task_id: uuid.UUID, session: SessionDep, ctx: ContextDep) -> dict[str, Any]:
    return await _control(session, ctx, task_id, "pause")


@router.post("/tasks/{task_id}/resume")
async def resume(task_id: uuid.UUID, session: SessionDep, ctx: ContextDep) -> dict[str, Any]:
    return await _control(session, ctx, task_id, "resume")


@router.post("/tasks/{task_id}/cancel")
async def cancel(task_id: uuid.UUID, session: SessionDep, ctx: ContextDep) -> dict[str, Any]:
    return await _control(session, ctx, task_id, "cancel")


class ApproveIn(BaseModel):
    approval_id: uuid.UUID
    approved: bool
    edited_parameters: dict[str, Any] | None = None


@router.post("/tasks/{task_id}/approve")
async def approve(task_id: uuid.UUID, body: ApproveIn, session: SessionDep, ctx: ContextDep) -> dict[str, Any]:
    """Human decision on a gated action. Only workspace members with write roles may decide."""
    require_role(ctx, "owner", "admin", "member")
    t = await _task(session, ctx, task_id)
    a = await session.scalar(select(Approval).where(Approval.id == body.approval_id, Approval.task_id == t.id))
    if a is None:
        raise APIError(404, "not_found", "Approval not found")
    if a.decision != "pending" or t.status != "awaiting_approval":
        raise APIError(409, "already_decided", "This approval was already decided")
    if body.edited_parameters:
        from ..agents.tools import validate_params

        a.payload_json = {**a.payload_json, "params": validate_params(a.action_type, body.edited_parameters)}
    a.decision = "approved" if body.approved else "rejected"
    a.decided_by, a.decided_at = ctx.user.id, utcnow()
    t.status = "queued"
    session.add(
        AuditLog(
            workspace_id=ctx.workspace.id,
            actor_id=ctx.user.id,
            action=f"approval.{a.decision}",
            resource_type="approval",
            resource_id=str(a.id),
            metadata_json={"task_id": str(t.id), "action_type": a.action_type},
        )
    )
    await session.commit()
    await enqueue(RUNNERS[t.task_type], {"task_id": str(t.id)})
    await session.refresh(t)
    return _summary(t)


def _download(data: bytes, name: str, mime: str) -> Response:
    safe = re.sub(r"[^A-Za-z0-9._-]+", "_", name)[:120]
    return Response(
        content=data,
        media_type=mime,
        headers={"Content-Disposition": f'attachment; filename="{safe}"', "X-Content-Type-Options": "nosniff"},
    )


@router.get("/tasks/{task_id}/artifacts/{name}")
async def task_artifact(task_id: uuid.UUID, name: str, session: SessionDep, ctx: ContextDep) -> Response:
    t = await _task(session, ctx, task_id)
    art = next((a for a in t.output_json.get("artifacts", []) if a["name"] == name), None)
    if art is None:
        raise APIError(404, "not_found", "Artifact not found")
    return _download(await get_storage().get(art["key"]), art["name"], MIME[art["format"]])


@router.get("/tasks/{task_id}/export")
async def export_task(
    task_id: uuid.UUID, session: SessionDep, ctx: ContextDep, format: Literal["md", "docx", "pdf", "pptx", "xlsx"] = "md"
) -> Response:
    t = await _task(session, ctx, task_id)
    content = str(t.output_json.get("report") or t.output_json.get("deliverable") or "")
    if not content:
        raise APIError(409, "not_ready", "This task has no output to export yet")
    if t.task_type == "research":
        sources = (
            await session.scalars(select(ResearchSource).where(ResearchSource.task_id == t.id).order_by(ResearchSource.n))
        ).all()
        if sources:
            content += "\n\n## Sources\n" + "\n".join(f"- [{x.n}] {x.title} — {x.url}" for x in sources)
    return _download(export(format, t.title[:120], content), f"{t.title[:60]}.{format}", MIME[format])
