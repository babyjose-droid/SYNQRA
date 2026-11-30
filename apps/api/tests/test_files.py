import io

from docx import Document
from openpyxl import Workbook

from synqra_api.files.scan import EICAR

from .conftest import parse_sse, signup

POLICY = (
    "SYNQRA refund policy.\n\nCustomers on the Pro plan can request a refund within 14 days of purchase. "
    "Credits already consumed are deducted. Enterprise contracts follow their own terms.\n"
)


async def upload(client, headers, name, data, **form):
    return await client.post("/v1/files", headers=headers, files={"file": (name, data)}, data=form)


async def test_upload_txt_processes_and_answers_with_citation(client):
    s = await signup(client)
    r = await upload(client, s["headers"], "refunds.txt", POLICY.encode())
    assert r.status_code == 201, r.text
    f = (await client.get(f"/v1/files/{r.json()['id']}", headers=s["headers"])).json()
    assert f["status"] == "ready" and f["scan_status"] == "clean" and f["chunk_count"] >= 1

    events = parse_sse(
        (
            await client.post(
                "/v1/chat/completions",
                headers=s["headers"],
                json={
                    "message": "How many days do Pro customers have to request a refund?",
                    "file_ids": [f["id"]],
                },
            )
        ).text
    )
    cites = next(d for e, d in events if e == "citations")["sources"]
    assert cites[0]["filename"] == "refunds.txt" and cites[0]["n"] == 1
    text = "".join(d["text"] for e, d in events if e == "token")
    assert "[1]" in text and "14 days" in text


async def test_docx_and_xlsx_extraction(client):
    s = await signup(client)
    doc = Document()
    doc.add_heading("Pricing", 1)
    doc.add_paragraph("The Team plan costs 4999 rupees per month.")
    buf = io.BytesIO()
    doc.save(buf)
    r = await upload(client, s["headers"], "plans.docx", buf.getvalue())
    assert (await client.get(f"/v1/files/{r.json()['id']}", headers=s["headers"])).json()["status"] == "ready"

    wb = Workbook()
    wb.active.append(["month", "revenue"])
    wb.active.append(["Nov", 120000])
    buf = io.BytesIO()
    wb.save(buf)
    r = await upload(client, s["headers"], "revenue.xlsx", buf.getvalue())
    assert (await client.get(f"/v1/files/{r.json()['id']}", headers=s["headers"])).json()["status"] == "ready"

    kbs = (await client.get("/v1/knowledge-bases", headers=s["headers"])).json()
    hits = (
        await client.post(
            f"/v1/knowledge-bases/{kbs[0]['id']}/query", headers=s["headers"], json={"query": "Team plan price per month"}
        )
    ).json()
    assert hits[0]["filename"] == "plans.docx"


async def test_rejects_bad_types_and_spoofed_content(client):
    s = await signup(client)
    assert (await upload(client, s["headers"], "x.exe", b"MZ...")).status_code == 415
    assert (await upload(client, s["headers"], "fake.pdf", b"not a pdf")).status_code == 415
    assert (await upload(client, s["headers"], "fake.docx", b"PK\x03\x04junk")).status_code == 415
    assert (await upload(client, s["headers"], "empty.txt", b"")).status_code == 415


async def test_malware_is_blocked_and_deleted(client):
    s = await signup(client)
    r = await upload(client, s["headers"], "eicar.txt", EICAR)
    f = (await client.get(f"/v1/files/{r.json()['id']}", headers=s["headers"])).json()
    assert f["status"] == "rejected" and f["scan_status"] == "infected"


async def test_files_are_tenant_isolated(client):
    a = await signup(client, "a@example.com")
    b = await signup(client, "b@example.com")
    fid = (await upload(client, a["headers"], "secret.txt", b"Project Falcon launch date is 3 March.")).json()["id"]
    assert (await client.get(f"/v1/files/{fid}", headers=b["headers"])).status_code == 404
    assert (await client.get("/v1/files", headers=b["headers"])).json() == []
    assert (await client.delete(f"/v1/files/{fid}", headers=b["headers"])).status_code == 404
    # B's chat cannot pull A's file into context
    events = parse_sse(
        (
            await client.post(
                "/v1/chat/completions",
                headers=b["headers"],
                json={"message": "When is Project Falcon launching?", "file_ids": [fid]},
            )
        ).text
    )
    assert not any(e == "citations" for e, _ in events)
    # A private knowledge base is invisible to other members' queries (B's own KB list excludes A's)
    kb_a = (await client.get("/v1/knowledge-bases", headers=a["headers"])).json()[0]["id"]
    r = await client.post(f"/v1/knowledge-bases/{kb_a}/query", headers=b["headers"], json={"query": "Falcon"})
    assert r.status_code == 404


async def test_delete_file_removes_chunks(client):
    s = await signup(client)
    fid = (await upload(client, s["headers"], "a.txt", b"alpha beta gamma")).json()["id"]
    assert (await client.delete(f"/v1/files/{fid}", headers=s["headers"])).status_code == 204
    kb = (await client.get("/v1/knowledge-bases", headers=s["headers"])).json()[0]["id"]
    hits = (await client.post(f"/v1/knowledge-bases/{kb}/query", headers=s["headers"], json={"query": "alpha"})).json()
    assert hits == []
    assert (await client.get("/v1/files", headers=s["headers"])).json() == []


async def test_rate_limit(client, monkeypatch):
    from synqra_api.config import get_settings

    monkeypatch.setattr(get_settings(), "rate_limit_per_minute", 2)
    s = await signup(client)
    codes = [
        (await client.post("/v1/chat/completions", headers=s["headers"], json={"message": "hi"})).status_code
        for _ in range(3)
    ]
    assert codes == [200, 200, 429]
