"""Admin APIs. /v1/admin/workspace/* for workspace owners/admins; /v1/admin/platform/* for SYNQRA operators."""

import csv
import io
import json
from datetime import timedelta
from typing import Any

from fastapi import APIRouter, Response
from pydantic import BaseModel, Field
from sqlalchemy import case, func, or_, select

from ..analytics import VALUE_EVENTS
from ..billing import current_balance
from ..deps import ContextDep, SessionDep, UserDep, require_role
from ..errors import APIError
from ..models import (
    AuditLog,
    ProductEvent,
    ProductFeedback,
    TenantSettings,
    UsageEvent,
    User,
    Workspace,
    WorkspaceMember,
    utcnow,
)
from ..providers import get_registry

router = APIRouter(prefix="/v1/admin", tags=["admin"])


@router.get("/workspace/usage")
async def workspace_usage(session: SessionDep, ctx: ContextDep, days: int = 30) -> dict[str, Any]:
    require_role(ctx, "owner", "admin")
    since = utcnow() - timedelta(days=max(1, min(days, 365)))
    base = select(UsageEvent).where(UsageEvent.workspace_id == ctx.workspace.id, UsageEvent.created_at >= since)
    sub = base.subquery()
    by_model = (
        await session.execute(
            select(
                sub.c.model_id, sub.c.provider, func.count(), func.sum(sub.c.credits), func.avg(sub.c.latency_ms)
            ).group_by(sub.c.model_id, sub.c.provider)
        )
    ).all()
    by_user = (
        await session.execute(
            select(User.email, func.count(), func.sum(sub.c.credits))
            .join(User, User.id == sub.c.user_id)
            .group_by(User.email)
        )
    ).all()
    by_intent = (await session.execute(select(sub.c.intent, func.sum(sub.c.credits)).group_by(sub.c.intent))).all()
    return {
        "days": days,
        "balance": await current_balance(session, ctx.workspace.id),
        "by_model": [
            {"model_id": m, "provider": p, "requests": n, "credits": int(c or 0), "avg_latency_ms": int(lat or 0)}
            for m, p, n, c, lat in by_model
        ],
        "by_user": [{"email": e, "requests": n, "credits": int(c or 0)} for e, n, c in by_user],
        "by_intent": [{"intent": i, "credits": int(c or 0)} for i, c in by_intent],
    }


@router.get("/workspace/audit")
async def workspace_audit(
    session: SessionDep, ctx: ContextDep, q: str | None = None, action: str | None = None, limit: int = 100
) -> list[dict[str, Any]]:
    require_role(ctx, "owner", "admin")
    query = (
        select(AuditLog, User.email)
        .outerjoin(User, User.id == AuditLog.actor_id)
        .where(AuditLog.workspace_id == ctx.workspace.id)
    )
    if action:
        query = query.where(AuditLog.action.startswith(action))
    if q:
        like = f"%{q[:80]}%"
        query = query.where(or_(AuditLog.action.ilike(like), AuditLog.resource_id.ilike(like), User.email.ilike(like)))
    rows = (await session.execute(query.order_by(AuditLog.created_at.desc()).limit(min(limit, 500)))).all()
    return [
        {
            "at": a.created_at,
            "actor": email or "system",
            "action": a.action,
            "resource_type": a.resource_type,
            "resource_id": a.resource_id,
            "metadata": a.metadata_json,
        }
        for a, email in rows
    ]


def _csv_cell(v: object) -> str:
    """Neutralise spreadsheet formula injection in exported cells."""
    text = "" if v is None else str(v)
    return "'" + text if text[:1] in ("=", "+", "-", "@", "\t", "\r") else text


@router.get("/workspace/audit.csv")
async def workspace_audit_csv(session: SessionDep, ctx: ContextDep, days: int = 90) -> Response:
    """Audit log export for compliance reviews (owners/admins; up to 50,000 rows)."""
    require_role(ctx, "owner", "admin")
    since = utcnow() - timedelta(days=max(1, min(days, 3650)))
    rows = (
        await session.execute(
            select(AuditLog, User.email)
            .outerjoin(User, User.id == AuditLog.actor_id)
            .where(AuditLog.workspace_id == ctx.workspace.id, AuditLog.created_at >= since)
            .order_by(AuditLog.created_at.desc())
            .limit(50_000)
        )
    ).all()
    buf = io.StringIO()
    w = csv.writer(buf)
    w.writerow(["at", "actor", "action", "resource_type", "resource_id", "metadata"])
    for a, email in rows:
        w.writerow(
            [
                _csv_cell(x)
                for x in (
                    a.created_at.isoformat(),
                    email or "system",
                    a.action,
                    a.resource_type,
                    a.resource_id,
                    json.dumps(a.metadata_json, default=str),
                )
            ]
        )
    session.add(
        AuditLog(
            workspace_id=ctx.workspace.id,
            actor_id=ctx.user.id,
            action="audit.export",
            resource_type="workspace",
            resource_id=str(ctx.workspace.id),
            metadata_json={"rows": len(rows)},
        )
    )
    await session.commit()
    return Response(
        buf.getvalue(),
        media_type="text/csv; charset=utf-8",
        headers={"Content-Disposition": 'attachment; filename="synqra-audit.csv"', "Cache-Control": "no-store"},
    )


class SettingsPatch(BaseModel):
    allowed_providers: list[str] | None = None
    clear_allowlist: bool = False
    retention_days: int | None = Field(default=None, ge=7, le=3650)
    monthly_budget_credits: int | None = Field(default=None, ge=0)
    allow_training: bool | None = None


@router.get("/workspace/settings")
async def get_settings_(session: SessionDep, ctx: ContextDep) -> dict[str, Any]:
    require_role(ctx, "owner", "admin")
    t = await session.get(TenantSettings, ctx.workspace.id)
    assert t is not None
    return {
        "data_region": t.data_region,
        "retention_days": t.retention_days,
        "allowed_providers": t.allowed_providers,
        "policy": t.policy,
        "providers_available": sorted({m.provider for m in get_registry().available()}),
    }


@router.patch("/workspace/settings")
async def patch_settings(body: SettingsPatch, session: SessionDep, ctx: ContextDep) -> dict[str, Any]:
    require_role(ctx, "owner", "admin")
    t = await session.get(TenantSettings, ctx.workspace.id)
    assert t is not None
    if body.clear_allowlist:
        t.allowed_providers = None
    elif body.allowed_providers is not None:
        known = {m.provider for m in get_registry().models}
        if not set(body.allowed_providers) <= known or not body.allowed_providers:
            raise APIError(422, "invalid_providers", f"Allowed providers must be a non-empty subset of {sorted(known)}")
        t.allowed_providers = sorted(set(body.allowed_providers))
    if body.retention_days is not None:
        t.retention_days = body.retention_days
    policy = dict(t.policy)
    if body.monthly_budget_credits is not None:
        policy["monthly_budget_credits"] = body.monthly_budget_credits
    if body.allow_training is not None:
        if body.allow_training:
            raise APIError(
                422,
                "not_permitted",
                "Training on customer content requires a legal review and per-user opt-in; it cannot be enabled here",
            )
        policy["allow_training"] = False
    t.policy = policy
    session.add(
        AuditLog(
            workspace_id=ctx.workspace.id,
            actor_id=ctx.user.id,
            action="policy.update",
            resource_type="tenant_settings",
            resource_id=str(ctx.workspace.id),
            metadata_json=body.model_dump(exclude_none=True),
        )
    )
    await session.commit()
    return await get_settings_(session, ctx)


def _platform(user: User) -> None:
    if not user.is_platform_admin:
        raise APIError(403, "forbidden", "Platform administrators only")


@router.get("/platform/providers")
async def platform_providers(session: SessionDep, user: UserDep) -> list[dict[str, Any]]:
    _platform(user)
    since = utcnow() - timedelta(hours=24)
    stats = {
        r[0]: r
        for r in (
            await session.execute(
                select(
                    UsageEvent.model_id,
                    func.count(),
                    func.sum(case((UsageEvent.outcome != "ok", 1), else_=0)),
                    func.avg(UsageEvent.latency_ms),
                    func.sum(UsageEvent.credits),
                )
                .where(UsageEvent.created_at >= since)
                .group_by(UsageEvent.model_id)
            )
        ).all()
    }
    reg = get_registry()
    out = []
    for m in reg.models:
        s = stats.get(m.id)
        n = int(s[1]) if s else 0
        out.append(
            {
                "model_id": m.id,
                "provider": m.provider,
                "display_name": m.display_name,
                "enabled": m.enabled,
                "configured": m.provider in reg.providers,
                "requests_24h": n,
                "error_rate_24h": round(int(s[2] or 0) / n, 4) if s and n else 0.0,
                "avg_latency_ms_24h": int(s[3] or 0) if s else 0,
                "credits_24h": int(s[4] or 0) if s else 0,
                "price_input": m.price_input,
                "price_output": m.price_output,
            }
        )
    return out


@router.get("/platform/tenants")
async def platform_tenants(session: SessionDep, user: UserDep) -> list[dict[str, Any]]:
    _platform(user)
    since = utcnow() - timedelta(days=30)
    members = dict(
        (
            await session.execute(select(WorkspaceMember.workspace_id, func.count()).group_by(WorkspaceMember.workspace_id))
        ).all()
    )
    used = dict(
        (
            await session.execute(
                select(UsageEvent.workspace_id, func.sum(UsageEvent.credits))
                .where(UsageEvent.created_at >= since)
                .group_by(UsageEvent.workspace_id)
            )
        ).all()
    )
    rows = (await session.scalars(select(Workspace).order_by(Workspace.created_at.desc()).limit(500))).all()
    return [
        {
            "id": w.id,
            "name": w.name,
            "type": w.type,
            "plan_id": w.plan_id,
            "status": w.status,
            "members": int(members.get(w.id, 0)),
            "credits_30d": int(used.get(w.id) or 0),
            "created_at": w.created_at,
        }
        for w in rows
    ]


@router.get("/platform/outbox")
async def platform_outbox(session: SessionDep, user: UserDep, limit: int = 50) -> list[dict[str, Any]]:
    """Recent transactional emails and their delivery status (support and dev)."""
    _platform(user)
    from ..models import EmailOutbox

    rows = await session.scalars(select(EmailOutbox).order_by(EmailOutbox.created_at.desc()).limit(min(limit, 200)))
    return [
        {
            "id": e.id,
            "to": e.to_address,
            "subject": e.subject,
            "kind": e.kind,
            "status": e.status,
            "backend": e.backend,
            "created_at": e.created_at,
            "body": e.body_text if e.backend == "outbox" else None,
        }
        for e in rows.all()
    ]


@router.get("/platform/kpis")
async def platform_kpis(session: SessionDep, user: UserDep, days: int = 30) -> dict[str, Any]:
    """Pilot KPIs from server-side product events (blueprint §17). Definitions are in docs/ONBOARDING.md."""
    _platform(user)
    days = max(7, min(days, 180))
    now = utcnow()
    since = now - timedelta(days=days)

    signups = (
        await session.execute(
            select(ProductEvent.user_id, ProductEvent.created_at).where(
                ProductEvent.name == "signup", ProductEvent.created_at >= since
            )
        )
    ).all()
    value_rows = (
        await session.execute(
            select(ProductEvent.user_id, func.min(ProductEvent.created_at))
            .where(ProductEvent.name.in_(VALUE_EVENTS))
            .group_by(ProductEvent.user_id)
        )
    ).all()
    first_value = {u: t for u, t in value_rows}

    def _naive(t: Any) -> Any:
        return t.replace(tzinfo=None) if t is not None else None

    activated = sum(1 for u, t in signups if u in first_value and _naive(first_value[u]) - _naive(t) <= timedelta(days=7))

    async def active_users(start: Any, end: Any) -> set[Any]:
        rows = await session.scalars(
            select(ProductEvent.user_id)
            .where(ProductEvent.name.in_(VALUE_EVENTS), ProductEvent.created_at >= start, ProductEvent.created_at < end)
            .distinct()
        )
        return {u for u in rows.all() if u is not None}

    wau = await active_users(now - timedelta(days=7), now)
    mau = await active_users(now - timedelta(days=30), now)
    # D7 retention: users who signed up 14–7 days ago and got value again on days 7–14 after sign-up
    cohort = (
        await session.execute(
            select(ProductEvent.user_id, ProductEvent.created_at).where(
                ProductEvent.name == "signup",
                ProductEvent.created_at >= now - timedelta(days=14),
                ProductEvent.created_at < now - timedelta(days=7),
            )
        )
    ).all()
    retained = 0
    for u, t in cohort:
        hit = await session.scalar(
            select(func.count())
            .select_from(ProductEvent)
            .where(
                ProductEvent.user_id == u,
                ProductEvent.name.in_(VALUE_EVENTS),
                ProductEvent.created_at >= t + timedelta(days=7),
                ProductEvent.created_at < t + timedelta(days=14),
            )
        )
        retained += 1 if hit else 0
    paid = await session.scalar(
        select(func.count()).select_from(Workspace).where(Workspace.plan_id != "free", Workspace.status == "active")
    )
    funnel = {
        name: int(
            await session.scalar(
                select(func.count(func.distinct(ProductEvent.user_id))).where(
                    ProductEvent.name == name, ProductEvent.created_at >= since
                )
            )
            or 0
        )
        for name in ("signup", "chat_completed", "file_ready", "task_completed", "invite_sent", "payment_captured")
    }

    def pct(a: int, b: int) -> float | None:
        return round(100 * a / b, 1) if b else None

    return {
        "window_days": days,
        "signups": len(signups),
        "activation_rate_pct": pct(activated, len(signups)),
        "wau": len(wau),
        "mau": len(mau),
        "stickiness_pct": pct(len(wau), len(mau)),
        "d7_retention_pct": pct(retained, len(cohort)),
        "d7_cohort_size": len(cohort),
        "paid_workspaces": int(paid or 0),
        "funnel_users": funnel,
    }


@router.get("/platform/feedback")
async def platform_feedback(session: SessionDep, user: UserDep, limit: int = 100) -> list[dict[str, Any]]:
    _platform(user)
    rows = (
        await session.execute(
            select(ProductFeedback, User.email, Workspace.name)
            .join(User, User.id == ProductFeedback.user_id)
            .join(Workspace, Workspace.id == ProductFeedback.workspace_id)
            .order_by(ProductFeedback.created_at.desc())
            .limit(min(limit, 500))
        )
    ).all()
    return [
        {
            "id": f.id,
            "at": f.created_at,
            "kind": f.kind,
            "text": f.text,
            "page": f.page,
            "status": f.status,
            "user": email,
            "workspace": ws,
        }
        for f, email, ws in rows
    ]
