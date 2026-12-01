"""File processing pipeline: scan → extract → chunk → embed → index. Runs as a background job."""

import logging
import uuid

from sqlalchemy import delete

from ..analytics import track
from ..billing import post_ledger
from ..db import bind_workspace, session_scope
from ..jobs import job
from ..models import DocumentChunk, File, KnowledgeBase, UsageEvent
from ..providers import get_registry
from ..providers.base import estimate_tokens
from ..storage import get_storage
from . import ocr
from .extract import chunk, extract
from .scan import scan

log = logging.getLogger("synqra.files")
EMBED_BATCH = 64


@job("file.process")
async def process_file(payload: dict[str, str]) -> None:
    file_id = uuid.UUID(payload["file_id"])
    async with session_scope() as s:
        f = await s.get(File, file_id)
        if f is None:
            return
        await bind_workspace(s, f.workspace_id)
        kb = await s.get(KnowledgeBase, f.knowledge_base_id)
        assert kb is not None
        try:
            data = await get_storage().get(f.storage_key)
            clean, detail = await scan(data)
            if not clean:
                f.scan_status, f.status, f.error = "infected", "rejected", "Blocked by malware scan"
                await get_storage().delete(f.storage_key)
                log.warning("file %s blocked by scan: %s", f.id, detail)
                await s.commit()
                return
            f.scan_status, f.status = "clean", "processing"
            await s.commit()

            ext = f.filename[f.filename.rfind(".") :].lower()
            sections = extract(ext, data)
            if ocr.needs_ocr(ext, sections) and ocr.enabled():
                sections = await ocr.run_ocr(f.storage_key)
            pieces = chunk(sections)
            if not pieces:
                f.status, f.error = "failed", "No readable text found in this file"
                await s.commit()
                return

            registry = get_registry()
            spec = registry.embedding(kb.embedding_model)
            embedder = registry.embedder_for(spec)
            vectors: list[list[float]] = []
            for i in range(0, len(pieces), EMBED_BATCH):
                vectors += await embedder.embed(spec.id, [t for _, t in pieces[i : i + EMBED_BATCH]])

            await s.execute(delete(DocumentChunk).where(DocumentChunk.file_id == f.id))
            s.add_all(
                DocumentChunk(
                    workspace_id=f.workspace_id,
                    knowledge_base_id=kb.id,
                    file_id=f.id,
                    seq=i,
                    location=loc[:80],
                    chunk_text=text,
                    embedding=vec,
                )
                for i, ((loc, text), vec) in enumerate(zip(pieces, vectors, strict=True))
            )
            tokens = sum(estimate_tokens(t) for _, t in pieces)
            credits = -(-tokens * spec.price // 1000)
            event = UsageEvent(
                workspace_id=f.workspace_id,
                user_id=f.uploaded_by,
                conversation_id=None,
                provider=spec.provider,
                model_id=spec.id,
                intent="embedding",
                input_tokens=tokens,
                output_tokens=0,
                credits=credits,
                latency_ms=0,
                outcome="ok",
            )
            s.add(event)
            await s.flush()
            if credits:
                await post_ledger(s, f.workspace_id, "debit", -credits, reference_id=f"usage:{event.id}")
            f.page_count = len(sections)
            f.chunk_count = len(pieces)
            f.status = "ready"
            track(s, "file_ready", f.workspace_id, f.uploaded_by)
            await s.commit()
        except Exception as exc:
            await s.rollback()
            f = await s.get(File, file_id)
            if f is not None:
                f.status, f.error = "failed", "Could not read this file"
                await s.commit()
            log.exception("processing file %s failed: %s", file_id, type(exc).__name__)
