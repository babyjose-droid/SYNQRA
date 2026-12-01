"""Workspace integrations (Slack, Gmail) connected by OAuth. Owners/admins only; tokens are encrypted at rest."""

from typing import Any, Literal
from urllib.parse import urlencode

from fastapi import APIRouter
from fastapi.responses import RedirectResponse
from sqlalchemy import select

from ..analytics import track
from ..config import get_settings
from ..deps import ContextDep, SessionDep, require_role
from ..errors import APIError
from ..integrations import oauth
from ..integrations.secrets import seal, unseal
from ..models import AuditLog, Integration, WorkspaceMember, utcnow

router = APIRouter(prefix="/v1/integrations", tags=["integrations"])
Provider = Literal["slack", "google", "gdrive", "microsoft", "notion"]
LABELS = {
    "slack": "Slack",
    "google": "Gmail",
    "gdrive": "Google Drive",
    "microsoft": "OneDrive & SharePoint",
    "notion": "Notion",
}
KIND = {"slack": "action", "google": "action", "gdrive": "documents", "microsoft": "documents", "notion": "documents"}


def _out(provider: str, row: Integration | None) -> dict[str, Any]:
    return {
        "provider": provider,
        "name": LABELS[provider],
        "kind": KIND[provider],
        "available": oauth.configured(provider),
        "status": row.status if row else "not_connected",
        "account": row.account_label if row else None,
        "scopes": row.scopes if row else None,
        "connected_at": row.created_at.isoformat() if row else None,
    }


@router.get("")
async def list_integrations(ctx: ContextDep, session: SessionDep) -> dict[str, Any]:
    rows = {
        r.provider: r for r in await session.scalars(select(Integration).where(Integration.workspace_id == ctx.workspace.id))
    }
    return {"data": [_out(p, rows.get(p)) for p in LABELS]}


@router.post("/{provider}/connect")
async def connect(provider: Provider, ctx: ContextDep) -> dict[str, str]:
    require_role(ctx, "owner", "admin")
    if not oauth.configured(provider):
        raise APIError(409, "integration_unavailable", f"{LABELS[provider]} is not configured on this deployment yet")
    state = oauth.make_state(provider, ctx.workspace.id, ctx.user.id)
    return {"authorize_url": oauth.authorize_url(provider, state)}


def _back(provider: str, result: str) -> RedirectResponse:
    q = urlencode({"integration": provider, "result": result})
    return RedirectResponse(f"{get_settings().public_app_url}/admin?{q}", status_code=302)


@router.get("/{provider}/callback")
async def callback(
    provider: Provider, session: SessionDep, state: str = "", code: str = "", error: str = ""
) -> RedirectResponse:
    """Browser redirect from the provider. Auth comes from the signed state, re-checked against membership."""
    try:
        st = oauth.read_state(state, provider)
    except oauth.OAuthError:
        return _back(provider, "invalid_state")
    if error or not code:
        return _back(provider, "denied")
    member = await session.scalar(
        select(WorkspaceMember).where(WorkspaceMember.workspace_id == st.workspace_id, WorkspaceMember.user_id == st.user_id)
    )
    if member is None or member.role not in ("owner", "admin"):
        return _back(provider, "forbidden")
    try:
        bundle, label, scopes = await oauth.exchange(provider, code)
    except oauth.OAuthError:
        return _back(provider, "failed")
    row = await session.scalar(
        select(Integration).where(Integration.workspace_id == st.workspace_id, Integration.provider == provider)
    )
    if row is None:
        row = Integration(
            workspace_id=st.workspace_id, provider=provider, connected_by=st.user_id, token_encrypted="", scopes=""
        )
        session.add(row)
    row.status, row.account_label, row.scopes = "connected", label[:200], scopes[:500]
    track(session, "integration_connected", st.workspace_id, st.user_id, provider=provider)
    row.token_encrypted, row.connected_by, row.updated_at = seal(bundle), st.user_id, utcnow()
    session.add(
        AuditLog(
            workspace_id=st.workspace_id,
            actor_id=st.user_id,
            action="integration.connect",
            resource_type="integration",
            resource_id=provider,
            metadata_json={"account": label[:200]},
        )
    )
    await session.commit()
    return _back(provider, "connected")


@router.delete("/{provider}")
async def disconnect(provider: Provider, ctx: ContextDep, session: SessionDep) -> dict[str, str]:
    require_role(ctx, "owner", "admin")
    row = await session.scalar(
        select(Integration).where(Integration.workspace_id == ctx.workspace.id, Integration.provider == provider)
    )
    if row is None:
        raise APIError(404, "not_found", "Integration not connected")
    try:
        await oauth.revoke(provider, unseal(row.token_encrypted))
    except ValueError:
        pass
    await session.delete(row)
    session.add(
        AuditLog(
            workspace_id=ctx.workspace.id,
            actor_id=ctx.user.id,
            action="integration.disconnect",
            resource_type="integration",
            resource_id=provider,
            metadata_json={},
        )
    )
    await session.commit()
    return {"status": "disconnected"}
