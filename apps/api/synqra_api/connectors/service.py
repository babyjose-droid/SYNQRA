"""Background import and sync of connector sources."""

import logging
import uuid

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from ..db import bind_workspace, session_scope
from ..files.ingest import save_file
from ..files.validate import UploadRejected
from ..integrations import oauth
from ..integrations.secrets import seal, unseal
from ..jobs import enqueue, job
from ..models import ConnectorSource, File, Integration, KnowledgeBase, utcnow
from .base import ConnectorError
from .registry import CONNECTORS

log = logging.getLogger("synqra.connectors")


async def token_for(session: AsyncSession, workspace_id: uuid.UUID, provider: str) -> str:
    integ = await session.scalar(
        select(Integration).where(
            Integration.workspace_id == workspace_id, Integration.provider == provider, Integration.status == "connected"
        )
    )
    if integ is None:
        raise ConnectorError("This app is not connected. Connect it in Admin → Integrations.")
    try:
        token, updated = await oauth.access_token(provider, unseal(integ.token_encrypted))
    except oauth.OAuthError as exc:
        integ.status = "error"
        raise ConnectorError(str(exc)) from exc
    if updated:
        integ.token_encrypted = seal(updated)
    return token


@job("connector.import")
async def import_source(payload: dict[str, str]) -> None:
    source_id = uuid.UUID(payload["source_id"])
    async with session_scope() as s:
        src = await s.get(ConnectorSource, source_id)
        if src is None:
            return
        await bind_workspace(s, src.workspace_id)
        kb = await s.get(KnowledgeBase, src.knowledge_base_id)
        existing = await s.get(File, src.file_id) if src.file_id else None
        if existing is not None and existing.status == "deleted":
            existing = None
        try:
            if kb is None:
                raise ConnectorError("The knowledge base was deleted")
            token = await token_for(s, src.workspace_id, src.provider)
            doc = await CONNECTORS[src.provider].fetch(token, src.external_id)
            f = await save_file(
                s,
                workspace_id=src.workspace_id,
                user_id=src.created_by,
                filename=doc.filename,
                data=doc.data,
                kb=kb,
                existing=existing,
                source=src.provider,
            )
        except (ConnectorError, UploadRejected) as exc:
            src.status, src.error = "error", str(exc)[:300]
            await s.commit()
            return
        src.file_id, src.name = f.id, doc.filename[:255]
        src.status, src.error, src.remote_modified, src.last_synced_at = "synced", None, doc.modified, utcnow()
        await s.commit()
        await enqueue("file.process", {"file_id": str(f.id)})


@job("connectors.sync")
async def sync_all(_: dict[str, str] | None = None) -> None:
    """Nightly: re-import sources whose remote copy changed. One metadata call per source."""
    async with session_scope() as s:
        sources = (await s.scalars(select(ConnectorSource).where(ConnectorSource.status.in_(("synced", "error"))))).all()
        ids = [(x.id, x.workspace_id) for x in sources]
    changed = 0
    for sid, ws in ids:
        async with session_scope() as s:
            await bind_workspace(s, ws)
            src = await s.get(ConnectorSource, sid)
            if src is None:
                continue
            try:
                token = await token_for(s, ws, src.provider)
                remote = await CONNECTORS[src.provider].modified(token, src.external_id)
            except ConnectorError as exc:
                src.status, src.error = "error", str(exc)[:300]
                await s.commit()
                continue
            await s.commit()
            if src.status == "error" or remote != src.remote_modified:
                changed += 1
                await enqueue("connector.import", {"source_id": str(sid)})
    log.info("connector sync: %d of %d sources changed", changed, len(ids))
