"""Shared durable-task helpers: step lifecycle, control checks (pause/cancel) and budget accounting."""

import uuid
from typing import Any

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from ..models import AuditLog, Task, TaskStep, utcnow

TERMINAL = {"completed", "failed", "cancelled"}


class Stop(Exception):
    """Raised when the task was paused or cancelled by a person; the runner exits cleanly."""


async def refresh_control(session: AsyncSession, task: Task) -> None:
    await session.refresh(task, attribute_names=["status"])
    if task.status in ("paused", "cancelled"):
        raise Stop(task.status)


async def get_steps(session: AsyncSession, task_id: uuid.UUID) -> list[TaskStep]:
    return list((await session.scalars(select(TaskStep).where(TaskStep.task_id == task_id).order_by(TaskStep.seq))).all())


async def start_step(session: AsyncSession, step: TaskStep) -> None:
    step.status, step.started_at = "running", utcnow()
    await session.commit()


async def finish_step(
    session: AsyncSession, task: Task, step: TaskStep, output: dict[str, Any], credits: int = 0, status: str = "done"
) -> None:
    step.status, step.ended_at = status, utcnow()
    step.output_json = output
    task.credits_used += credits
    await session.commit()


async def fail(session: AsyncSession, task: Task, step: TaskStep | None, message: str) -> None:
    if step is not None:
        step.status, step.ended_at = "failed", utcnow()
    task.status, task.error = "failed", message[:300]
    session.add(
        AuditLog(
            workspace_id=task.workspace_id,
            actor_id=None,
            action="task.failed",
            resource_type="task",
            resource_id=str(task.id),
            metadata_json={"error": message[:300]},
        )
    )
    await session.commit()


def budget_left(task: Task) -> int:
    return max(0, task.budget_cap - task.credits_used)
