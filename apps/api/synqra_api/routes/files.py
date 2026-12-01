"""Files and knowledge bases."""

import hashlib
import uuid
from typing import Annotated

from fastapi import APIRouter, Form, UploadFile
from pydantic import BaseModel, Field
from sqlalchemy import delete, select

from ..config import get_settings
from ..deps import Context, ContextDep, SessionDep, require_role
from ..errors import APIError
from ..files.retrieval import accessible_kbs, search
from ..files.validate import UploadRejected, detect
from ..jobs import enqueue
from ..models import AuditLog, DocumentChunk, File, KnowledgeBase
from ..providers import get_registry
from ..ratelimit import check_rate_limit
from ..schemas import FileOut, KnowledgeBaseOut
from ..storage import get_storage

router = APIRouter(prefix="/v1", tags=["files"])
DEFAULT_KB = "Workspace files"


async def default_kb(session: SessionDep, ctx: Context) -> KnowledgeBase:
    kb = await session.scalar(
        select(KnowledgeBase).where(KnowledgeBase.workspace_id == ctx.workspace.id, KnowledgeBase.name == DEFAULT_KB)
    )
    if kb is None:
        kb = KnowledgeBase(
            workspace_id=ctx.workspace.id,
            name=DEFAULT_KB,
            visibility="workspace",
            created_by=ctx.user.id,
            embedding_model=get_registry().embedding().id,
        )
        session.add(kb)
        await session.flush()
    return kb


async def _kb(session: SessionDep, ctx: Context, kb_id: uuid.UUID) -> KnowledgeBase:
    kbs = await accessible_kbs(session, ctx.workspace.id, ctx.user.id, [kb_id])
    if not kbs:
        raise APIError(404, "not_found", "Knowledge base not found")
    return kbs[0]


class KnowledgeBaseIn(BaseModel):
    name: str = Field(min_length=1, max_length=120)
    visibility: str = Field(default="workspace", pattern="^(workspace|private)$")


@router.post("/knowledge-bases", response_model=KnowledgeBaseOut, status_code=201)
async def create_kb(body: KnowledgeBaseIn, session: SessionDep, ctx: ContextDep) -> KnowledgeBase:
    require_role(ctx, "owner", "admin", "member")
    kb = KnowledgeBase(
        workspace_id=ctx.workspace.id,
        name=body.name.strip(),
        visibility=body.visibility,
        created_by=ctx.user.id,
        embedding_model=get_registry().embedding().id,
    )
    session.add(kb)
    await session.commit()
    return kb


@router.get("/knowledge-bases", response_model=list[KnowledgeBaseOut])
async def list_kbs(session: SessionDep, ctx: ContextDep) -> list[KnowledgeBase]:
    await default_kb(session, ctx)
    await session.commit()
    return await accessible_kbs(session, ctx.workspace.id, ctx.user.id)


class QueryIn(BaseModel):
    query: str = Field(min_length=1, max_length=4000)
    top_k: int = Field(default=6, ge=1, le=20)
    file_ids: list[uuid.UUID] | None = None


@router.post("/knowledge-bases/{kb_id}/query")
async def query_kb(kb_id: uuid.UUID, body: QueryIn, session: SessionDep, ctx: ContextDep) -> list[dict[str, object]]:
    await _kb(session, ctx, kb_id)
    hits = await search(
        session, ctx.workspace.id, ctx.user.id, body.query, kb_ids=[kb_id], file_ids=body.file_ids, top_k=body.top_k
    )
    return [
        {"file_id": h.file_id, "filename": h.filename, "location": h.location, "text": h.text, "score": round(h.score, 4)}
        for h in hits
    ]


@router.post("/files", response_model=FileOut, status_code=201)
async def upload_file(
    session: SessionDep,
    ctx: ContextDep,
    file: UploadFile,
    knowledge_base_id: Annotated[uuid.UUID | None, Form()] = None,
) -> File:
    require_role(ctx, "owner", "admin", "member")
    await check_rate_limit(f"upload:{ctx.user.id}", limit=30)
    settings = get_settings()
    data = await file.read(settings.max_upload_bytes + 1)
    if len(data) > settings.max_upload_bytes:
        raise APIError(413, "file_too_large", f"Files must be under {settings.max_upload_bytes // (1024 * 1024)} MB")
    kb = await _kb(session, ctx, knowledge_base_id) if knowledge_base_id else None
    return await store_upload(session, ctx, file.filename or "upload", data, kb)


async def store_upload(
    session: SessionDep, ctx: Context, filename: str, data: bytes, kb: KnowledgeBase | None = None
) -> File:
    """Validate, store and queue a file for scanning and indexing. Shared by uploads and the onboarding sample."""
    filename = filename.replace("/", "_").replace("\\", "_")[:200]
    try:
        _, mime = detect(filename, data)
    except UploadRejected as exc:
        raise APIError(415, "unsupported_file", str(exc)) from exc
    kb = kb or await default_kb(session, ctx)

    f = File(
        workspace_id=ctx.workspace.id,
        knowledge_base_id=kb.id,
        uploaded_by=ctx.user.id,
        filename=filename,
        mime_type=mime,
        size_bytes=len(data),
        checksum=hashlib.sha256(data).hexdigest(),
        storage_key="",
    )
    session.add(f)
    await session.flush()
    f.storage_key = f"ws/{ctx.workspace.id}/{f.id}/{filename}"
    await get_storage().put(f.storage_key, data, mime)
    session.add(
        AuditLog(
            workspace_id=ctx.workspace.id,
            actor_id=ctx.user.id,
            action="file.upload",
            resource_type="file",
            resource_id=str(f.id),
            metadata_json={"size": len(data)},
        )
    )
    await session.commit()
    await enqueue("file.process", {"file_id": str(f.id)})
    await session.refresh(f)
    return f


async def _file(session: SessionDep, ctx: Context, file_id: uuid.UUID) -> File:
    kbs = {kb.id for kb in await accessible_kbs(session, ctx.workspace.id, ctx.user.id)}
    f = await session.scalar(select(File).where(File.id == file_id, File.workspace_id == ctx.workspace.id))
    if f is None or f.knowledge_base_id not in kbs:
        raise APIError(404, "not_found", "File not found")
    return f


@router.get("/files", response_model=list[FileOut])
async def list_files(session: SessionDep, ctx: ContextDep, knowledge_base_id: uuid.UUID | None = None) -> list[File]:
    kbs = [kb.id for kb in await accessible_kbs(session, ctx.workspace.id, ctx.user.id)]
    q = select(File).where(File.workspace_id == ctx.workspace.id, File.knowledge_base_id.in_(kbs), File.status != "deleted")
    if knowledge_base_id:
        q = q.where(File.knowledge_base_id == knowledge_base_id)
    return list((await session.scalars(q.order_by(File.created_at.desc()).limit(200))).all())


@router.get("/files/{file_id}", response_model=FileOut)
async def get_file(file_id: uuid.UUID, session: SessionDep, ctx: ContextDep) -> File:
    return await _file(session, ctx, file_id)


@router.delete("/files/{file_id}", status_code=204)
async def delete_file(file_id: uuid.UUID, session: SessionDep, ctx: ContextDep) -> None:
    f = await _file(session, ctx, file_id)
    if f.uploaded_by != ctx.user.id:
        require_role(ctx, "owner", "admin")
    await session.execute(delete(DocumentChunk).where(DocumentChunk.file_id == f.id))
    await get_storage().delete(f.storage_key)
    f.status = "deleted"
    session.add(
        AuditLog(
            workspace_id=ctx.workspace.id,
            actor_id=ctx.user.id,
            action="file.delete",
            resource_type="file",
            resource_id=str(f.id),
            metadata_json={},
        )
    )
    await session.commit()
