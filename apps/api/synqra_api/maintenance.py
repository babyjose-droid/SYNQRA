"""Scheduled maintenance: retention sweeps and monthly renewals. Triggered daily by EventBridge → SQS."""

import logging
from datetime import timedelta

from sqlalchemy import delete, select

from .billing.fulfil import renew_due
from .db import session_scope
from .jobs import job
from .models import Asset, Conversation, DocumentChunk, File, Message, Task, TenantSettings, utcnow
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
            await s.execute(delete(Message).where(Message.workspace_id == ws, Message.created_at < cutoff))
            await s.execute(
                delete(Conversation).where(
                    Conversation.id.in_(old_convs), ~Conversation.id.in_(select(Message.conversation_id))
                )
            )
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
                await s.delete(task)
            await s.commit()
    log.info("retention sweep complete")


@job("billing.renew")
async def billing_renew(_: dict[str, str] | None = None) -> None:
    async with session_scope() as s:
        n = await renew_due(s)
        await s.commit()
    log.info("renewed %s subscriptions", n)
