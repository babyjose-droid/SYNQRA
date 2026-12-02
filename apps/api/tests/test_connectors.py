"""Document connectors (Google Drive, OneDrive/SharePoint, Notion) against mocked provider APIs."""

import io
import json
from urllib.parse import parse_qs, urlparse

import httpx
import pytest
from docx import Document as Docx

from synqra_api.config import get_settings
from synqra_api.integrations import oauth
from synqra_api.jobs import run_job

from .conftest import parse_sse, signup


def _docx(text: str) -> bytes:
    d = Docx()
    d.add_heading("Leave policy", 1)
    d.add_paragraph(text)
    buf = io.BytesIO()
    d.save(buf)
    return buf.getvalue()


class Remote:
    """A fake Google Drive + Microsoft Graph + Notion."""

    def __init__(self) -> None:
        self.drive_modified = "2026-11-01T10:00:00Z"
        self.drive_text = "Employees get 24 days of paid leave per year."
        self.calls: list[str] = []

    def handler(self, req: httpx.Request) -> httpx.Response:
        url = req.url
        path = url.path
        self.calls.append(f"{req.method} {url.host}{path}")
        if url.host == "oauth2.googleapis.com" and path == "/token":
            return httpx.Response(200, json={"access_token": "g", "refresh_token": "r", "expires_in": 3600})
        if url.host == "openidconnect.googleapis.com":
            return httpx.Response(200, json={"email": "ops@acme.in"})
        if url.host == "login.microsoftonline.com":
            return httpx.Response(200, json={"access_token": "m", "refresh_token": "mr", "expires_in": 3600})
        if url.host == "graph.microsoft.com" and path == "/v1.0/me":
            return httpx.Response(200, json={"mail": "ops@acme.onmicrosoft.com"})
        if url.host == "api.notion.com" and path == "/v1/oauth/token":
            return httpx.Response(200, json={"access_token": "n", "workspace_name": "Acme Wiki"})
        # ---- Google Drive
        if url.host == "www.googleapis.com":
            if path == "/drive/v3/files":
                return httpx.Response(
                    200,
                    json={
                        "files": [
                            {"id": "fold1", "name": "HR", "mimeType": "application/vnd.google-apps.folder"},
                            {
                                "id": "doc1",
                                "name": "Leave policy",
                                "mimeType": "application/vnd.google-apps.document",
                                "modifiedTime": self.drive_modified,
                            },
                            {"id": "img1", "name": "logo.png", "mimeType": "image/png", "size": "100"},
                        ]
                    },
                )
            if path == "/drive/v3/files/doc1":
                return httpx.Response(
                    200,
                    json={
                        "id": "doc1",
                        "name": "Leave policy",
                        "mimeType": "application/vnd.google-apps.document",
                        "modifiedTime": self.drive_modified,
                    },
                )
            if path == "/drive/v3/files/doc1/export":
                return httpx.Response(200, content=_docx(self.drive_text))
            if path == "/drive/v3/files/gone":
                return httpx.Response(404, json={})
        # ---- Microsoft Graph
        if url.host == "graph.microsoft.com":
            if path == "/v1.0/me/drive/root/children":
                return httpx.Response(
                    200,
                    json={
                        "value": [
                            {
                                "id": "it1",
                                "name": "pricing.csv",
                                "size": 40,
                                "file": {},
                                "lastModifiedDateTime": "2026-10-01T00:00:00Z",
                                "parentReference": {"driveId": "d1"},
                            },
                        ]
                    },
                )
            if path == "/v1.0/drives/d1/items/it1":
                return httpx.Response(
                    200,
                    json={"id": "it1", "name": "pricing.csv", "file": {}, "lastModifiedDateTime": "2026-10-01T00:00:00Z"},
                )
            if path == "/v1.0/drives/d1/items/it1/content":
                return httpx.Response(200, content=b"plan,price\nPro,1999\nTeam,4999\n")
        # ---- Notion
        if url.host == "api.notion.com":
            if path == "/v1/search":
                return httpx.Response(
                    200,
                    json={
                        "results": [
                            {
                                "id": "pg1",
                                "last_edited_time": "2026-11-20T00:00:00Z",
                                "properties": {"Name": {"type": "title", "title": [{"plain_text": "Onboarding / runbook"}]}},
                            }
                        ]
                    },
                )
            if path == "/v1/pages/pg1":
                return httpx.Response(
                    200,
                    json={
                        "id": "pg1",
                        "last_edited_time": "2026-11-20T00:00:00Z",
                        "properties": {"Name": {"type": "title", "title": [{"plain_text": "Onboarding / runbook"}]}},
                    },
                )
            if path == "/v1/blocks/pg1/children":
                return httpx.Response(
                    200,
                    json={
                        "has_more": False,
                        "results": [
                            {"id": "b1", "type": "heading_1", "heading_1": {"rich_text": [{"plain_text": "Day one"}]}},
                            {
                                "id": "b2",
                                "type": "to_do",
                                "to_do": {"checked": True, "rich_text": [{"plain_text": "Laptop issued by IT"}]},
                            },
                            {
                                "id": "b3",
                                "type": "paragraph",
                                "has_children": False,
                                "paragraph": {"rich_text": [{"plain_text": "Buddy meets the new joiner at 10am."}]},
                            },
                        ],
                    },
                )
        return httpx.Response(404, json={"error": "unmocked", "url": str(url)})


@pytest.fixture
def remote(monkeypatch: pytest.MonkeyPatch) -> Remote:
    fake = Remote()
    monkeypatch.setattr(oauth, "HTTP_TRANSPORT", httpx.MockTransport(fake.handler))
    s = get_settings()
    for k in ("google", "microsoft", "notion"):
        monkeypatch.setattr(s, f"{k}_client_id", f"id-{k}")
        monkeypatch.setattr(s, f"{k}_client_secret", f"secret-{k}")
    return fake


async def _connect(client: httpx.AsyncClient, headers: dict[str, str], provider: str) -> None:
    r = await client.post(f"/v1/integrations/{provider}/connect", headers=headers)
    assert r.status_code == 200, r.text
    state = parse_qs(urlparse(r.json()["authorize_url"]).query)["state"][0]
    cb = await client.get(f"/v1/integrations/{provider}/callback", params={"state": state, "code": "c"})
    assert "result=connected" in cb.headers["location"], cb.headers["location"]


async def _ask(client: httpx.AsyncClient, headers: dict[str, str], q: str, file_id: str) -> str:
    r = await client.post("/v1/chat/completions", headers=headers, json={"message": q, "file_ids": [file_id]})
    return "".join(d["text"] for e, d in parse_sse(r.text) if e == "token")


async def test_google_drive_import_and_sync(client: httpx.AsyncClient, remote: Remote) -> None:
    s = await signup(client)
    h = s["headers"]
    assert (await client.get("/v1/connectors/gdrive/browse", headers=h)).status_code == 409  # not connected
    await _connect(client, h, "gdrive")
    items = (await client.get("/v1/connectors/gdrive/browse", headers=h)).json()["items"]
    kinds = {i["name"]: (i["kind"], i["importable"]) for i in items}
    assert kinds == {"HR": ("folder", True), "Leave policy": ("file", True), "logo.png": ("file", False)}

    r = await client.post(
        "/v1/connectors/gdrive/import", headers=h, json={"items": [{"id": "doc1", "name": "Leave policy"}]}
    )
    assert r.status_code == 202 and r.json()["queued"] == 1
    src = (await client.get("/v1/connectors/sources", headers=h)).json()[0]
    assert src["status"] == "synced" and src["name"] == "Leave policy.docx"
    f = (await client.get(f"/v1/files/{src['file_id']}", headers=h)).json()
    assert f["status"] == "ready"
    assert "24 days" in await _ask(client, h, "How many days of paid leave do employees get?", src["file_id"])

    # unchanged → nightly sync does nothing; changed → re-imported into the SAME file id
    exports = sum(1 for c in remote.calls if c.endswith("/doc1/export"))
    await run_job("connectors.sync", {})
    assert sum(1 for c in remote.calls if c.endswith("/doc1/export")) == exports
    remote.drive_modified, remote.drive_text = "2026-12-01T09:00:00Z", "Employees get 30 days of paid leave per year."
    await run_job("connectors.sync", {})
    src2 = (await client.get("/v1/connectors/sources", headers=h)).json()[0]
    assert src2["file_id"] == src["file_id"] and src2["remote_modified"] == "2026-12-01T09:00:00Z"
    assert "30 days" in await _ask(client, h, "How many days of paid leave do employees get?", src["file_id"])


async def test_onedrive_and_notion_import(client: httpx.AsyncClient, remote: Remote) -> None:
    s = await signup(client)
    h = s["headers"]
    await _connect(client, h, "microsoft")
    await _connect(client, h, "notion")
    ms = (await client.get("/v1/connectors/microsoft/browse", headers=h)).json()["items"]
    assert ms[0]["id"] == "shared" and ms[1]["id"] == "d1!it1"
    await client.post(
        "/v1/connectors/microsoft/import", headers=h, json={"items": [{"id": "d1!it1", "name": "pricing.csv"}]}
    )
    pages = (await client.get("/v1/connectors/notion/browse", headers=h, params={"q": "onboarding"})).json()["items"]
    assert pages == [
        {
            "id": "pg1",
            "name": "Onboarding / runbook",
            "kind": "page",
            "modified": "2026-11-20T00:00:00Z",
            "size": None,
            "importable": True,
            "note": None,
        }
    ]
    await client.post("/v1/connectors/notion/import", headers=h, json={"items": [{"id": "pg1", "name": "Onboarding"}]})
    srcs = {x["provider"]: x for x in (await client.get("/v1/connectors/sources", headers=h)).json()}
    assert srcs["microsoft"]["status"] == "synced" and srcs["notion"]["status"] == "synced"
    assert srcs["notion"]["name"] == "Onboarding runbook.md"  # unsafe characters removed
    assert "10am" in await _ask(client, h, "When does the buddy meet the new joiner?", srcs["notion"]["file_id"])
    # a malformed Graph id is rejected without calling Graph with attacker-controlled paths
    bad = await client.get("/v1/connectors/microsoft/browse", headers=h, params={"folder": "../../me"})
    assert bad.status_code == 409


async def test_errors_isolation_and_removal(client: httpx.AsyncClient, remote: Remote) -> None:
    a = await signup(client, "a@example.com")
    b = await signup(client, "b@example.com")
    await _connect(client, a["headers"], "gdrive")
    # B has no Drive connection: B's import fails cleanly at the job, and B can't use A's connection
    r = await client.post(
        "/v1/connectors/gdrive/import", headers=b["headers"], json={"items": [{"id": "doc1", "name": "x"}]}
    )
    assert r.status_code == 202
    bsrc = (await client.get("/v1/connectors/sources", headers=b["headers"])).json()[0]
    assert bsrc["status"] == "error" and "not connected" in bsrc["error"]
    assert not any(c.endswith("/doc1/export") for c in remote.calls)
    # A: a deleted remote file surfaces as an error on the source
    await client.post("/v1/connectors/gdrive/import", headers=a["headers"], json={"items": [{"id": "gone", "name": "x"}]})
    asrc = (await client.get("/v1/connectors/sources", headers=a["headers"])).json()
    assert asrc[0]["status"] == "error" and "no longer exists" in asrc[0]["error"]
    # B can't see or delete A's sources
    assert all(x["id"] != asrc[0]["id"] for x in (await client.get("/v1/connectors/sources", headers=b["headers"])).json())
    assert (await client.delete(f"/v1/connectors/sources/{asrc[0]['id']}", headers=b["headers"])).status_code == 404
    # import + remove deletes the imported copy too
    await client.post("/v1/connectors/gdrive/import", headers=a["headers"], json={"items": [{"id": "doc1", "name": "x"}]})
    ok = next(
        x for x in (await client.get("/v1/connectors/sources", headers=a["headers"])).json() if x["status"] == "synced"
    )
    assert (await client.delete(f"/v1/connectors/sources/{ok['id']}", headers=a["headers"])).status_code == 204
    assert (await client.get(f"/v1/files/{ok['file_id']}", headers=a["headers"])).json()["status"] == "deleted"


def test_notion_renders_markdown() -> None:
    from synqra_api.connectors.notion import render

    assert render({"type": "to_do", "to_do": {"checked": False, "rich_text": [{"plain_text": "x"}]}}, 1) == "  - [ ] x"
    assert render({"type": "heading_2", "heading_2": {"rich_text": [{"plain_text": "H"}]}}, 0) == "\n### H"
    assert render({"type": "image", "image": {}}, 0) is None
    assert json.dumps(render({"type": "divider", "divider": {}}, 0)) == '"---"'
