"""Phase 2 hardening: idempotent task creation, audit CSV export, OCR fallback for scanned PDFs."""

import csv
import io
import uuid

import httpx
from pypdf import PdfWriter

from synqra_api.files import ocr

from .conftest import signup, upgrade


async def test_task_create_is_idempotent(client: httpx.AsyncClient) -> None:
    s = await signup(client)
    key = uuid.uuid4().hex
    body = {"task_type": "research", "input": {"question": "How are SMEs adopting AI?"}}
    h = {**s["headers"], "Idempotency-Key": key}
    first = await client.post("/v1/tasks", headers=h, json=body)
    again = await client.post("/v1/tasks", headers=h, json=body)
    assert first.status_code == 201 and again.status_code == 200
    assert first.json()["id"] == again.json()["id"]
    tasks = (await client.get("/v1/tasks", headers=s["headers"])).json()
    items = tasks["data"] if isinstance(tasks, dict) else tasks
    assert len(items) == 1
    # the same key in another workspace is independent
    other = await signup(client, "b@example.com")
    r = await client.post("/v1/tasks", headers={**other["headers"], "Idempotency-Key": key}, json=body)
    assert r.status_code == 201 and r.json()["id"] != first.json()["id"]


async def test_audit_csv_export(client: httpx.AsyncClient) -> None:
    s = await signup(client)
    await upgrade(client, s["headers"])
    r = await client.get("/v1/admin/workspace/audit.csv", headers=s["headers"])
    assert r.status_code == 200 and r.headers["content-type"].startswith("text/csv")
    rows = list(csv.reader(io.StringIO(r.text)))
    assert rows[0] == ["at", "actor", "action", "resource_type", "resource_id", "metadata"]
    assert len(rows) > 1
    # a viewer-less personal workspace owner can export; another tenant sees only their own rows
    b = await signup(client, "b@example.com")
    rb = await client.get("/v1/admin/workspace/audit.csv", headers=b["headers"])
    assert "a@example.com" not in rb.text


async def test_scanned_pdf_uses_ocr(client: httpx.AsyncClient) -> None:
    calls: list[str] = []

    async def fake_ocr(key: str) -> list[tuple[str, str]]:
        calls.append(key)
        return [("p. 1 (OCR)", "Invoice total is 42,000 rupees payable within 30 days.")]

    w = PdfWriter()
    w.add_blank_page(width=200, height=200)
    buf = io.BytesIO()
    w.write(buf)
    s = await signup(client)
    ocr.set_runner(fake_ocr)
    try:
        r = await client.post("/v1/files", headers=s["headers"], files={"file": ("scan.pdf", buf.getvalue())})
    finally:
        ocr.set_runner(None)
    assert r.status_code == 201, r.text
    f = (await client.get(f"/v1/files/{r.json()['id']}", headers=s["headers"])).json()
    assert f["status"] == "ready" and f["chunk_count"] == 1 and len(calls) == 1
