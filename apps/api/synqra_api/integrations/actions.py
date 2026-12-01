"""Execute APPROVED agent actions through connected integrations. Without a connection, the approved message
is kept in the task output (never silently dropped, never sent without approval)."""

import base64
import uuid
from email.message import EmailMessage
from typing import Any

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from ..models import Integration
from ..storage import get_storage
from ..studio.exports import MIME
from . import oauth
from .secrets import seal, unseal

PROVIDER_FOR = {"post_message": "slack", "send_email": "google"}
MAX_ATTACHMENTS_BYTES = 20 * 1024 * 1024


async def _integration(session: AsyncSession, workspace_id: uuid.UUID, provider: str) -> Integration | None:
    return await session.scalar(
        select(Integration).where(
            Integration.workspace_id == workspace_id, Integration.provider == provider, Integration.status == "connected"
        )
    )


def _outbox(action: str, params: dict[str, Any]) -> dict[str, Any]:
    app = "Slack" if action == "post_message" else "Gmail"
    return {
        "delivered": False,
        "status": "stored_in_outbox",
        "params": params,
        "note": f"{app} is not connected for this workspace; the approved message is stored in the task output. "
        f"Connect {app} in Admin → Integrations to send automatically.",
    }


async def execute_action(
    session: AsyncSession, workspace_id: uuid.UUID, action: str, params: dict[str, Any], artifacts: list[dict[str, Any]]
) -> dict[str, Any]:
    integ = await _integration(session, workspace_id, PROVIDER_FOR[action])
    if integ is None:
        return _outbox(action, params)
    bundle = unseal(integ.token_encrypted)
    try:
        if action == "post_message":
            names = ", ".join(a["name"] for a in artifacts)
            text = params["text"] + (f"\n_Deliverables are in SYNQRA: {names}_" if names else "")
            async with oauth.client() as c:
                r = await c.post(
                    "https://slack.com/api/chat.postMessage",
                    headers={"Authorization": f"Bearer {bundle['access_token']}"},
                    json={"channel": params["channel"], "text": text[:3900]},
                )
            d = r.json()
            if not d.get("ok"):
                return {
                    "delivered": False,
                    "status": "failed",
                    "params": params,
                    "note": f"Slack refused the message ({d.get('error', 'unknown error')}). "
                    "Check the channel name and that the SYNQRA app can post there.",
                }
            return {
                "delivered": True,
                "status": "sent",
                "params": params,
                "note": f"Posted to {params['channel']} in {integ.account_label}.",
                "ref": d.get("ts"),
            }

        token, updated = await oauth.google_access_token(bundle)
        if updated:
            integ.token_encrypted = seal(updated)
        msg = EmailMessage()
        msg["To"], msg["Subject"] = params["to"], params["subject"]
        msg.set_content(params["body"])
        total = 0
        for a in artifacts:
            data = await get_storage().get(a["key"])
            total += len(data)
            if total > MAX_ATTACHMENTS_BYTES:
                break
            maintype, subtype = MIME[a["format"]].split("/", 1)
            msg.add_attachment(data, maintype=maintype, subtype=subtype, filename=a["name"])
        raw = base64.urlsafe_b64encode(msg.as_bytes()).decode()
        async with oauth.client() as c:
            r = await c.post(
                "https://gmail.googleapis.com/gmail/v1/users/me/messages/send",
                headers={"Authorization": f"Bearer {token}"},
                json={"raw": raw},
            )
        if r.status_code >= 400:
            return {
                "delivered": False,
                "status": "failed",
                "params": params,
                "note": f"Gmail refused the message (HTTP {r.status_code}). Reconnect Gmail and retry.",
            }
        return {
            "delivered": True,
            "status": "sent",
            "params": params,
            "note": f"Emailed {params['to']} from {integ.account_label}.",
            "ref": r.json().get("id"),
        }
    except oauth.OAuthError as exc:
        integ.status = "error"
        return {"delivered": False, "status": "failed", "params": params, "note": str(exc)}
