"""OCR for scanned PDFs (pages with no text layer). AWS Textract reads the object straight from the private
S3 bucket, so the document never leaves the account. Disabled unless OCR_BACKEND=textract."""

import asyncio
import logging
from collections.abc import Awaitable, Callable

from ..config import get_settings
from .extract import Section

log = logging.getLogger("synqra.ocr")
MAX_POLL_SECONDS = 600
MIN_TEXT_CHARS_PER_PAGE = 20

# Tests (or future backends) can replace the runner: (storage_key) -> sections
OcrRunner = Callable[[str], Awaitable[list[Section]]]
_runner: OcrRunner | None = None


def set_runner(runner: OcrRunner | None) -> None:
    global _runner
    _runner = runner


def needs_ocr(ext: str, sections: list[Section]) -> bool:
    if ext != ".pdf" or not sections:
        return False
    text = sum(len(t.strip()) for _, t in sections)
    return text < MIN_TEXT_CHARS_PER_PAGE * len(sections)


def enabled() -> bool:
    return _runner is not None or get_settings().ocr_backend == "textract"


async def run_ocr(storage_key: str) -> list[Section]:
    if _runner is not None:
        return await _runner(storage_key)
    return await _textract(storage_key)


async def _textract(storage_key: str) -> list[Section]:
    import boto3

    s = get_settings()
    if s.storage_backend != "s3" or not s.s3_bucket:
        raise RuntimeError("Textract OCR needs STORAGE_BACKEND=s3")
    client = boto3.client("textract", region_name=s.aws_region)
    job = await asyncio.to_thread(
        client.start_document_text_detection,
        DocumentLocation={"S3Object": {"Bucket": s.s3_bucket, "Name": storage_key}},
    )
    job_id = job["JobId"]
    pages: dict[int, list[str]] = {}
    waited, delay = 0.0, 2.0
    token: str | None = None
    while True:
        kwargs = {"JobId": job_id, "MaxResults": 1000, **({"NextToken": token} if token else {})}
        r = await asyncio.to_thread(client.get_document_text_detection, **kwargs)
        status = r["JobStatus"]
        if status == "IN_PROGRESS":
            if waited > MAX_POLL_SECONDS:
                raise TimeoutError("OCR took too long")
            await asyncio.sleep(delay)
            waited += delay
            delay = min(delay * 1.5, 15)
            continue
        if status == "FAILED":
            raise RuntimeError(r.get("StatusMessage", "OCR failed"))
        for b in r.get("Blocks", []):
            if b["BlockType"] == "LINE":
                pages.setdefault(int(b.get("Page", 1)), []).append(b["Text"])
        token = r.get("NextToken")
        if not token:
            break
    log.info("ocr done for %s: %d pages", storage_key, len(pages))
    return [(f"p. {n} (OCR)", "\n".join(lines)) for n, lines in sorted(pages.items())]
