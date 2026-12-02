"""Product analytics events. Server-side events are the source of truth for KPIs; a few UI events can be sent
by clients through an allow-list. Events never carry message text, file names or other customer content."""

import uuid
from typing import Any

from sqlalchemy.ext.asyncio import AsyncSession

from .models import ProductEvent

SERVER_EVENTS = {
    "signup",
    "chat_completed",
    "file_ready",
    "task_created",
    "task_completed",
    "invite_sent",
    "invite_accepted",
    "integration_connected",
    "payment_captured",
    "sample_loaded",
}
CLIENT_EVENTS = {"onboarding_viewed", "onboarding_dismissed", "onboarding_step_clicked", "feedback_opened"}
# Events that mean "the user got value" — used for activation.
VALUE_EVENTS = ("chat_completed", "task_completed")
_ALLOWED_PROPS = {"step", "task_type", "provider", "plan", "kind", "platform", "intent"}


def clean_props(props: dict[str, Any] | None) -> dict[str, Any]:
    out: dict[str, Any] = {}
    for k, v in (props or {}).items():
        if k in _ALLOWED_PROPS and isinstance(v, (str, int, float, bool)):
            out[k] = v[:60] if isinstance(v, str) else v
    return out


def track(session: AsyncSession, name: str, workspace_id: uuid.UUID, user_id: uuid.UUID | None, **props: Any) -> None:
    """Add an event to the current transaction (committed with the action it describes)."""
    assert name in SERVER_EVENTS or name in CLIENT_EVENTS, name
    session.add(ProductEvent(workspace_id=workspace_id, user_id=user_id, name=name, properties=clean_props(props)))
