"""Transactional email. Every message is recorded in `email_outbox`; with EMAIL_BACKEND=ses it is also sent
through Amazon SES (v2). In dev the outbox is the only destination, so nothing leaves the machine."""

import asyncio
import logging
import uuid
from html import escape

from sqlalchemy.ext.asyncio import AsyncSession

from .config import get_settings
from .models import EmailOutbox

log = logging.getLogger("synqra.email")


def _html(text: str, cta: tuple[str, str] | None) -> str:
    paras = "".join(f"<p style='margin:0 0 14px'>{escape(p)}</p>" for p in text.split("\n\n"))
    button = (
        (
            f"<p><a href='{escape(cta[1])}' style='background:#7B3FF2;color:#fff;padding:12px 20px;"
            f"border-radius:10px;text-decoration:none;font-weight:600'>{escape(cta[0])}</a></p>"
        )
        if cta
        else ""
    )
    return (
        f"<div style='font-family:Inter,Arial,sans-serif;color:#0B0F1A;max-width:560px;margin:auto'>"
        f"<p style='font-weight:800;font-size:20px;letter-spacing:.04em'>SYNQRA</p>{paras}{button}"
        f"<p style='color:#475569;font-size:12px'>Every AI. One Intelligence.</p></div>"
    )


async def send_email(
    session: AsyncSession,
    *,
    to: str,
    subject: str,
    text: str,
    kind: str,
    workspace_id: uuid.UUID | None = None,
    cta: tuple[str, str] | None = None,
) -> EmailOutbox:
    """Record and (if configured) send. Never raises on delivery failure — the outbox row shows the status."""
    s = get_settings()
    body = text + (f"\n\n{cta[0]}: {cta[1]}" if cta else "")
    row = EmailOutbox(
        workspace_id=workspace_id,
        to_address=to,
        subject=subject[:300],
        body_text=body,
        kind=kind,
        backend=s.email_backend,
        status="stored",
    )
    session.add(row)
    if s.email_backend == "ses":
        try:
            import boto3

            client = boto3.client("sesv2", region_name=s.aws_region)
            resp = await asyncio.to_thread(
                client.send_email,
                FromEmailAddress=s.email_from,
                Destination={"ToAddresses": [to]},
                Content={
                    "Simple": {
                        "Subject": {"Data": subject[:300]},
                        "Body": {"Text": {"Data": body}, "Html": {"Data": _html(text, cta)}},
                    }
                },
            )
            row.status, row.provider_message_id = "sent", str(resp.get("MessageId", ""))
        except Exception as exc:  # delivery problems must not break the user's action
            row.status = "failed"
            log.warning("email to %s failed: %s", to, type(exc).__name__)
    await session.flush()
    return row
