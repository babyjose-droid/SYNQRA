"""Scheduled maintenance: retention sweeps and monthly renewals. Triggered daily by EventBridge → SQS."""

import logging
from datetime import timedelta

from sqlalchemy import delete, select, update

from .billing.fulfil import renew_due
from .db import session_scope
from .jobs import job
from .models import Asset, Conversation, DocumentChunk, Feedback, File, Message, Task, TenantSettings, UsageEvent, utcnow
from .storage import get_storage

log = logging.getLogger("synqra.maintenance")


@job("retention.sweep")
async def retention_sweep(_: dict[str, str] | None = None) -> None:
    storage = get_storage()
    async with session_scope() as s:
        for t in (await s.scalars(select(TenantSettings))).all():
            cutoff = utcnow() - timedelta(days=t.retention_days)
            ws = t.workspace_id
            old_convs = select(Conversation.id).where(Conversation.workspace_id == ws, Conversation.created_at < cutoff)
            old_msgs = select(Message.id).where(Message.workspace_id == ws, Message.created_at < cutoff)
            # usage and feedback rows are billing/quality records: keep them, detach from deleted content
            await s.execute(update(Feedback).where(Feedback.message_id.in_(old_msgs)).values(message_id=None))
            await s.execute(delete(Message).where(Message.workspace_id == ws, Message.created_at < cutoff))
            doomed = select(Conversation.id).where(
                Conversation.id.in_(old_convs), ~Conversation.id.in_(select(Message.conversation_id))
            )
            await s.execute(update(UsageEvent).where(UsageEvent.conversation_id.in_(doomed)).values(conversation_id=None))
            await s.execute(delete(Conversation).where(Conversation.id.in_(doomed)))
            for f in (
                await s.scalars(
                    select(File).where(File.workspace_id == ws, File.created_at < cutoff, File.status != "deleted")
                )
            ).all():
                await s.execute(delete(DocumentChunk).where(DocumentChunk.file_id == f.id))
                await storage.delete(f.storage_key)
                f.status = "deleted"
            for a in (await s.scalars(select(Asset).where(Asset.workspace_id == ws, Asset.created_at < cutoff))).all():
                await storage.delete(a.storage_key)
                await s.delete(a)
            for task in (await s.scalars(select(Task).where(Task.workspace_id == ws, Task.created_at < cutoff))).all():
                for art in task.output_json.get("artifacts", []):
                    await storage.delete(art["key"])
                await s.execute(update(Feedback).where(Feedback.task_id == task.id).values(task_id=None))
                await s.delete(task)
            await s.commit()
    log.info("retention sweep complete")


@job("billing.renew")
async def billing_renew(_: dict[str, str] | None = None) -> None:
    async with session_scope() as s:
        n = await renew_due(s)
        await s.commit()
    log.info("renewed %s subscriptions", n)
