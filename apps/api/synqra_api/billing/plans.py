"""Plan catalogue and feature gates (config/plans.yaml)."""

import uuid
from datetime import UTC, datetime
from functools import lru_cache
from typing import Any

import yaml
from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession

from ..config import API_ROOT
from ..errors import APIError
from ..models import UsageEvent, WorkspaceMember


@lru_cache
def catalogue() -> dict[str, Any]:
    data: dict[str, Any] = yaml.safe_load((API_ROOT / "config" / "plans.yaml").read_text())
    return data


def plan(plan_id: str) -> dict[str, Any]:
    p = catalogue()["plans"].get(plan_id)
    if p is None:
        raise APIError(422, "invalid_plan", f"Unknown plan {plan_id}")
    return dict(p)


def has_feature(plan_id: str, feature: str) -> bool:
    return feature in catalogue()["plans"].get(plan_id, {}).get("features", [])


def require_feature(plan_id: str, feature: str) -> None:
    if not has_feature(plan_id, feature):
        needed = next((p["name"] for p in catalogue()["plans"].values() if feature in p["features"]), "a higher")
        raise APIError(403, "plan_upgrade_required", f"This feature needs the {needed} plan or higher")


async def check_member_cap(session: AsyncSession, workspace_id: uuid.UUID, user_id: uuid.UUID) -> None:
    """Per-member monthly credit caps set by workspace admins (pooled team credits)."""
    cap = await session.scalar(
        select(WorkspaceMember.monthly_credit_cap).where(
            WorkspaceMember.workspace_id == workspace_id, WorkspaceMember.user_id == user_id
        )
    )
    if cap is None:
        return
    start = datetime.now(UTC).replace(day=1, hour=0, minute=0, second=0, microsecond=0)
    used = await session.scalar(
        select(func.coalesce(func.sum(UsageEvent.credits), 0)).where(
            UsageEvent.workspace_id == workspace_id, UsageEvent.user_id == user_id, UsageEvent.created_at >= start
        )
    )
    if int(used or 0) >= cap:
        raise APIError(402, "member_cap_reached", "You have reached your monthly credit limit in this workspace")
