"""Document connectors: browse a connected app and import items into a knowledge base; list, re-sync, remove."""

import uuid
from typing import Any, Literal

from fastapi import APIRouter
from pydantic import BaseModel, Field
from sqlalchemy import delete, func, select

from ..config import get_settings
from ..connectors.base import ConnectorError
from ..connectors.registry import CONNECTORS
from ..connectors.service import token_for
from ..deps import ContextDep, SessionDep, require_role
from ..errors import APIError
from ..jobs import enqueue
from ..models import AuditLog, ConnectorSource, DocumentChunk, File
from ..ratelimit import check_rate_limit
from ..storage import get_storage
from .files import _kb, default_kb

router = APIRouter(prefix="/v1/connectors", tags=["connectors"])
DocProvider = Literal["gdrive", "microsoft", "notion"]


def _source(s: ConnectorSource) -> dict[str, Any]:
    return {
        "id": s.id,
        "provider": s.provider,
        "name": s.name,
        "status": s.status,
        "error": s.error,
        "file_id": s.file_id,
        "knowledge_base_id": s.knowledge_base_id,
        "last_synced_at": s.last_synced_at,
        "remote_modified": s.remote_modified,
    }


@router.get("/{provider}/browse")
async def browse(
    provider: DocProvider, session: SessionDep, ctx: ContextDep, folder: str | None = None, q: str | None = None
) -> dict[str, Any]:
    require_role(ctx, "owner", "admin", "member")
    await check_rate_limit(f"browse:{ctx.user.id}", limit=60)
    try:
        token = await token_for(session, ctx.workspace.id, provider)
        items = await CONNECTORS[provider].browse(token, folder, q)
    except ConnectorError as exc:
        await session.commit()  # persist a refreshed token or an integration marked as errored
        raise APIError(409, "connector_error", str(exc)) from exc
    await session.commit()
    return {"items": [i.__dict__ for i in items]}


class ImportItem(BaseModel):
    id: str = Field(min_length=1, max_length=300)
    name: str = Field(min_length=1, max_length=255)


class ImportIn(BaseModel):
    items: list[ImportItem] = Field(min_length=1, max_length=50)
    knowledge_base_id: uuid.UUID | None = None


@router.post("/{provider}/import", status_code=202)
async def import_items(provider: DocProvider, body: ImportIn, session: SessionDep, ctx: ContextDep) -> dict[str, Any]:
    require_role(ctx, "owner", "admin", "member")
    kb = await _kb(session, ctx, body.knowledge_base_id) if body.knowledge_base_id else await default_kb(session, ctx)
    total = await session.scalar(
        select(func.count()).select_from(ConnectorSource).where(ConnectorSource.workspace_id == ctx.workspace.id)
    )
    if (total or 0) + len(body.items) > get_settings().connector_sync_max_items:
        raise APIError(409, "limit_reached", "This workspace has reached its limit of synced documents")
    queued: list[ConnectorSource] = []
    for it in body.items:
        src = await session.scalar(
            select(ConnectorSource).where(
                ConnectorSource.workspace_id == ctx.workspace.id,
                ConnectorSource.provider == provider,
                ConnectorSource.external_id == it.id,
            )
        )
        if src is None:
            src = ConnectorSource(
                workspace_id=ctx.workspace.id,
                provider=provider,
                external_id=it.id,
                name=it.name,
                knowledge_base_id=kb.id,
                created_by=ctx.user.id,
            )
            session.add(src)
        src.status, src.error = "queued", None
        queued.append(src)
    session.add(
        AuditLog(
            workspace_id=ctx.workspace.id,
            actor_id=ctx.user.id,
            action="connector.import",
            resource_type="connector",
            resource_id=provider,
            metadata_json={"items": len(queued)},
        )
    )
    await session.commit()
    for src in queued:
        await enqueue("connector.import", {"source_id": str(src.id)})
    return {"queued": len(queued), "sources": [str(s.id) for s in queued]}


@router.get("/sources")
async def sources(session: SessionDep, ctx: ContextDep) -> list[dict[str, Any]]:
    rows = await session.scalars(
        select(ConnectorSource)
        .where(ConnectorSource.workspace_id == ctx.workspace.id)
        .order_by(ConnectorSource.created_at.desc())
        .limit(500)
    )
    return [_source(s) for s in rows.all()]


async def _get(session: SessionDep, ctx: ContextDep, source_id: uuid.UUID) -> ConnectorSource:
    src = await session.scalar(
        select(ConnectorSource).where(ConnectorSource.id == source_id, ConnectorSource.workspace_id == ctx.workspace.id)
    )
    if src is None:
        raise APIError(404, "not_found", "Source not found")
    return src


@router.post("/sources/{source_id}/sync", status_code=202)
async def resync(source_id: uuid.UUID, session: SessionDep, ctx: ContextDep) -> dict[str, Any]:
    require_role(ctx, "owner", "admin", "member")
    src = await _get(session, ctx, source_id)
    src.status, src.error = "queued", None
    await session.commit()
    await enqueue("connector.import", {"source_id": str(src.id)})
    return _source(src)


@router.delete("/sources/{source_id}", status_code=204)
async def remove(source_id: uuid.UUID, session: SessionDep, ctx: ContextDep, delete_file: bool = True) -> None:
    """Stop syncing. By default also deletes the imported copy and its search index."""
    src = await _get(session, ctx, source_id)
    if src.created_by != ctx.user.id:
        require_role(ctx, "owner", "admin")
    if delete_file and src.file_id:
        f = await session.get(File, src.file_id)
        if f is not None and f.status != "deleted":
            await session.execute(delete(DocumentChunk).where(DocumentChunk.file_id == f.id))
            await get_storage().delete(f.storage_key)
            f.status = "deleted"
    await session.delete(src)
    session.add(
        AuditLog(
            workspace_id=ctx.workspace.id,
            actor_id=ctx.user.id,
            action="connector.remove",
            resource_type="connector_source",
            resource_id=str(source_id),
            metadata_json={"deleted_file": delete_file},
        )
    )
    await session.commit()
