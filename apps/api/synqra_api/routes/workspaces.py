"""Team workspaces: create, members, roles, invites, per-member credit caps."""

import hashlib
import secrets
import uuid
from datetime import timedelta
from typing import Any, Literal

from fastapi import APIRouter
from pydantic import BaseModel, EmailStr, Field
from sqlalchemy import func, select

from ..analytics import track
from ..billing.plans import plan
from ..config import get_settings
from ..deps import ContextDep, SessionDep, UserDep, require_role
from ..email import send_email
from ..errors import APIError
from ..models import AuditLog, Invite, TenantSettings, User, Workspace, WorkspaceMember, utcnow

router = APIRouter(prefix="/v1", tags=["workspaces"])
Role = Literal["admin", "member", "viewer"]


class WorkspaceIn(BaseModel):
    name: str = Field(min_length=1, max_length=120)


@router.post("/workspaces", status_code=201)
async def create_workspace(body: WorkspaceIn, session: SessionDep, user: UserDep) -> dict[str, Any]:
    owned = await session.scalar(
        select(func.count())
        .select_from(Workspace)
        .where(Workspace.owner_user_id == user.id, Workspace.type == "team", Workspace.status == "active")
    )
    if (owned or 0) >= 5:
        raise APIError(409, "limit_reached", "You can own up to 5 team workspaces")
    ws = Workspace(name=body.name.strip(), type="team", owner_user_id=user.id, plan_id="free")
    session.add(ws)
    await session.flush()
    session.add_all(
        [
            WorkspaceMember(workspace_id=ws.id, user_id=user.id, role="owner"),
            TenantSettings(workspace_id=ws.id, policy={}),
            AuditLog(
                workspace_id=ws.id,
                actor_id=user.id,
                action="workspace.create",
                resource_type="workspace",
                resource_id=str(ws.id),
                metadata_json={},
            ),
        ]
    )
    await session.commit()
    return {"id": ws.id, "name": ws.name, "type": ws.type, "plan_id": ws.plan_id, "role": "owner"}


@router.get("/workspace/members")
async def members(session: SessionDep, ctx: ContextDep) -> list[dict[str, Any]]:
    rows = await session.execute(
        select(User, WorkspaceMember)
        .join(WorkspaceMember, WorkspaceMember.user_id == User.id)
        .where(WorkspaceMember.workspace_id == ctx.workspace.id)
        .order_by(WorkspaceMember.joined_at)
    )
    return [
        {
            "user_id": u.id,
            "email": u.email,
            "display_name": u.display_name,
            "role": m.role,
            "monthly_credit_cap": m.monthly_credit_cap,
            "joined_at": m.joined_at,
        }
        for u, m in rows.all()
    ]


class MemberPatch(BaseModel):
    role: Literal["owner", "admin", "member", "viewer"] | None = None
    monthly_credit_cap: int | None = Field(default=None, ge=0)
    clear_cap: bool = False


async def _member(session: SessionDep, ws_id: uuid.UUID, user_id: uuid.UUID) -> WorkspaceMember:
    m = await session.get(WorkspaceMember, (ws_id, user_id))
    if m is None:
        raise APIError(404, "not_found", "Member not found")
    return m


async def _owners(session: SessionDep, ws_id: uuid.UUID) -> int:
    return int(
        await session.scalar(
            select(func.count())
            .select_from(WorkspaceMember)
            .where(WorkspaceMember.workspace_id == ws_id, WorkspaceMember.role == "owner")
        )
        or 0
    )


@router.patch("/workspace/members/{user_id}")
async def update_member(user_id: uuid.UUID, body: MemberPatch, session: SessionDep, ctx: ContextDep) -> dict[str, str]:
    require_role(ctx, "owner", "admin")
    m = await _member(session, ctx.workspace.id, user_id)
    if body.role:
        if (body.role == "owner" or m.role == "owner") and ctx.role != "owner":
            raise APIError(403, "forbidden_role", "Only owners can change owner roles")
        if m.role == "owner" and body.role != "owner" and await _owners(session, ctx.workspace.id) <= 1:
            raise APIError(409, "last_owner", "A workspace must keep at least one owner")
        m.role = body.role
    if body.clear_cap:
        m.monthly_credit_cap = None
    elif body.monthly_credit_cap is not None:
        m.monthly_credit_cap = body.monthly_credit_cap
    session.add(
        AuditLog(
            workspace_id=ctx.workspace.id,
            actor_id=ctx.user.id,
            action="member.update",
            resource_type="user",
            resource_id=str(user_id),
            metadata_json=body.model_dump(),
        )
    )
    await session.commit()
    return {"status": "ok"}


@router.delete("/workspace/members/{user_id}", status_code=204)
async def remove_member(user_id: uuid.UUID, session: SessionDep, ctx: ContextDep) -> None:
    if user_id != ctx.user.id:
        require_role(ctx, "owner", "admin")
    if ctx.workspace.type == "personal":
        raise APIError(409, "personal_workspace", "Members cannot be removed from a personal workspace")
    m = await _member(session, ctx.workspace.id, user_id)
    if m.role == "owner" and await _owners(session, ctx.workspace.id) <= 1:
        raise APIError(409, "last_owner", "A workspace must keep at least one owner")
    if m.role == "owner" and ctx.role != "owner":
        raise APIError(403, "forbidden_role", "Only owners can remove owners")
    await session.delete(m)
    session.add(
        AuditLog(
            workspace_id=ctx.workspace.id,
            actor_id=ctx.user.id,
            action="member.remove",
            resource_type="user",
            resource_id=str(user_id),
            metadata_json={},
        )
    )
    await session.commit()


class InviteIn(BaseModel):
    email: EmailStr
    role: Role = "member"


@router.post("/workspace/invites", status_code=201)
async def invite(body: InviteIn, session: SessionDep, ctx: ContextDep) -> dict[str, Any]:
    require_role(ctx, "owner", "admin")
    if ctx.workspace.type == "personal":
        raise APIError(409, "personal_workspace", "Create a team workspace to invite people")
    seats = plan(ctx.workspace.plan_id).get("seats")
    count = await session.scalar(
        select(func.count()).select_from(WorkspaceMember).where(WorkspaceMember.workspace_id == ctx.workspace.id)
    )
    if seats is not None and (count or 0) >= seats:
        raise APIError(402, "seat_limit", f"Your plan includes {seats} seat(s). Upgrade to add members.")
    token = secrets.token_urlsafe(32)
    inv = Invite(
        workspace_id=ctx.workspace.id,
        email=body.email.lower(),
        role=body.role,
        token_hash=hashlib.sha256(token.encode()).hexdigest(),
        invited_by=ctx.user.id,
        expires_at=utcnow() + timedelta(days=7),
    )
    session.add(inv)
    session.add(
        AuditLog(
            workspace_id=ctx.workspace.id,
            actor_id=ctx.user.id,
            action="member.invite",
            resource_type="invite",
            resource_id=body.email.lower(),
            metadata_json={"role": body.role},
        )
    )
    url = f"{get_settings().public_app_url}/invite?token={token}"
    track(session, "invite_sent", ctx.workspace.id, ctx.user.id)
    mail = await send_email(
        session,
        to=inv.email,
        kind="invite",
        workspace_id=ctx.workspace.id,
        subject=f"{ctx.user.display_name} invited you to {ctx.workspace.name} on SYNQRA",
        text=f"{ctx.user.display_name} invited you to join the {ctx.workspace.name} workspace on SYNQRA as "
        f"{inv.role}.\n\nThe invite expires in 7 days. Sign in or create an account with this email address "
        "to accept it.",
        cta=("Accept invite", url),
    )
    await session.commit()
    out: dict[str, Any] = {
        "id": inv.id,
        "email": inv.email,
        "role": inv.role,
        "expires_at": inv.expires_at,
        "email_status": mail.status,
    }
    # Without a live email backend (dev), return the link so the admin can share it by hand.
    if mail.status != "sent":
        out["accept_url"] = url
    return out


class AcceptIn(BaseModel):
    token: str = Field(min_length=20, max_length=200)


@router.post("/invites/accept")
async def accept(body: AcceptIn, session: SessionDep, user: UserDep) -> dict[str, Any]:
    inv = await session.scalar(select(Invite).where(Invite.token_hash == hashlib.sha256(body.token.encode()).hexdigest()))
    if inv is None or inv.accepted_at is not None or inv.expires_at.replace(tzinfo=None) < utcnow().replace(tzinfo=None):
        raise APIError(404, "invalid_invite", "This invite is invalid or has expired")
    if inv.email != user.email:
        raise APIError(403, "invite_email_mismatch", "This invite was sent to a different email address")
    if await session.get(WorkspaceMember, (inv.workspace_id, user.id)) is None:
        session.add(WorkspaceMember(workspace_id=inv.workspace_id, user_id=user.id, role=inv.role))
    inv.accepted_at = utcnow()
    track(session, "invite_accepted", inv.workspace_id, user.id)
    session.add(
        AuditLog(
            workspace_id=inv.workspace_id,
            actor_id=user.id,
            action="member.join",
            resource_type="user",
            resource_id=str(user.id),
            metadata_json={"role": inv.role},
        )
    )
    await session.commit()
    return {"workspace_id": inv.workspace_id, "role": inv.role}
