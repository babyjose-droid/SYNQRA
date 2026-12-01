"""Store a document's bytes as a workspace file and prepare it for scanning/indexing. Used by direct uploads,
the onboarding sample and connector imports (which run in workers, with no request context)."""

import hashlib
import uuid

from sqlalchemy.ext.asyncio import AsyncSession

from ..models import AuditLog, File, KnowledgeBase
from ..storage import get_storage
from .validate import detect


async def save_file(
    session: AsyncSession,
    *,
    workspace_id: uuid.UUID,
    user_id: uuid.UUID,
    filename: str,
    data: bytes,
    kb: KnowledgeBase,
    existing: File | None = None,
    source: str = "upload",
) -> File:
    """Validate (raises UploadRejected) and store. With `existing`, replaces that file's content in place so
    citations and attachments keep working after a connector re-sync. Caller commits and enqueues file.process."""
    filename = filename.replace("/", "_").replace("\\", "_").strip()[:200] or "document"
    _, mime = detect(filename, data)
    storage = get_storage()
    if existing is None:
        f = File(
            workspace_id=workspace_id,
            knowledge_base_id=kb.id,
            uploaded_by=user_id,
            filename=filename,
            mime_type=mime,
            size_bytes=len(data),
            checksum=hashlib.sha256(data).hexdigest(),
            storage_key="",
        )
        session.add(f)
        await session.flush()
    else:
        f = existing
        if f.storage_key:
            await storage.delete(f.storage_key)
        f.filename, f.mime_type, f.size_bytes = filename, mime, len(data)
        f.checksum = hashlib.sha256(data).hexdigest()
        f.status, f.scan_status, f.error = "uploaded", "pending", None
    f.storage_key = f"ws/{workspace_id}/{f.id}/{filename}"
    await storage.put(f.storage_key, data, mime)
    session.add(
        AuditLog(
            workspace_id=workspace_id,
            actor_id=user_id,
            action="file.upload" if existing is None else "file.resync",
            resource_type="file",
            resource_id=str(f.id),
            metadata_json={"size": len(data), "source": source},
        )
    )
    return f
