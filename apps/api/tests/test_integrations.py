"""Email outbox, OAuth integrations (Slack, Gmail) and approved-action delivery, with a mocked provider."""

import base64
import json
from email import message_from_bytes
from typing import Any
from urllib.parse import parse_qs, urlparse

import httpx
import pytest

from synqra_api.config import get_settings
from synqra_api.integrations import oauth

from .conftest import signup, upgrade


class FakeProviders:
    def __init__(self) -> None:
        self.calls: list[tuple[str, dict[str, Any]]] = []
        self.slack_ok = True

    def handler(self, request: httpx.Request) -> httpx.Response:
        url = str(request.url)
        body: dict[str, Any] = {}
        if request.content:
            ctype = request.headers.get("content-type", "")
            if "json" in ctype:
                body = json.loads(request.content)
            else:
                body = {k: v[0] for k, v in parse_qs(request.content.decode()).items()}
        self.calls.append((url, body))
        if url.endswith("/oauth.v2.access"):
            return httpx.Response(
                200, json={"ok": True, "access_token": "xoxb-1", "team": {"name": "Acme"}, "scope": "chat:write"}
            )
        if url.endswith("/chat.postMessage"):
            if not self.slack_ok:
                return httpx.Response(200, json={"ok": False, "error": "channel_not_found"})
            return httpx.Response(200, json={"ok": True, "ts": "123.45"})
        if url.endswith("/auth.revoke") or url.endswith("/revoke"):
            return httpx.Response(200, json={"ok": True})
        if url == "https://oauth2.googleapis.com/token":
            if body.get("grant_type") == "refresh_token":
                return httpx.Response(200, json={"access_token": "ya29.new", "expires_in": 3600})
            return httpx.Response(
                200, json={"access_token": "ya29.a", "refresh_token": "1//r", "expires_in": 0, "scope": "gmail.send"}
            )
        if url.endswith("/userinfo"):
            return httpx.Response(200, json={"email": "sales@acme.in"})
        if url.endswith("/messages/send"):
            return httpx.Response(200, json={"id": "gm-1"})
        return httpx.Response(404)


@pytest.fixture
def providers(monkeypatch: pytest.MonkeyPatch) -> FakeProviders:
    fake = FakeProviders()
    monkeypatch.setattr(oauth, "HTTP_TRANSPORT", httpx.MockTransport(fake.handler))
    s = get_settings()
    for k in ("slack_client_id", "slack_client_secret", "google_client_id", "google_client_secret"):
        monkeypatch.setattr(s, k, "test-" + k)
    return fake


async def _connect(client: httpx.AsyncClient, headers: dict[str, str], provider: str) -> httpx.Response:
    r = await client.post(f"/v1/integrations/{provider}/connect", headers=headers)
    assert r.status_code == 200, r.text
    state = parse_qs(urlparse(r.json()["authorize_url"]).query)["state"][0]
    return await client.get(f"/v1/integrations/{provider}/callback", params={"state": state, "code": "c0de"})


async def test_invite_email_goes_to_outbox(client: httpx.AsyncClient) -> None:
    owner = await signup(client)
    ws = (await client.post("/v1/workspaces", headers=owner["headers"], json={"name": "Acme"})).json()
    h = {**owner["headers"], "X-Workspace-Id": ws["id"]}
    await upgrade(client, h, "team")
    inv = await client.post("/v1/workspace/invites", headers=h, json={"email": "new@acme.in", "role": "member"})
    assert inv.status_code == 201, inv.text
    assert inv.json()["email_status"] == "stored" and "accept_url" in inv.json()


async def test_integrations_unavailable_without_config(client: httpx.AsyncClient) -> None:
    s = await signup(client)
    lst = (await client.get("/v1/integrations", headers=s["headers"])).json()["data"]
    assert {i["provider"] for i in lst} == {"slack", "google", "gdrive", "microsoft", "notion"}
    assert all(i["status"] == "not_connected" and not i["available"] for i in lst)
    r = await client.post("/v1/integrations/slack/connect", headers=s["headers"])
    assert r.status_code == 409


async def test_slack_connect_and_approved_post(client: httpx.AsyncClient, providers: FakeProviders) -> None:
    s = await signup(client)
    await upgrade(client, s["headers"])
    cb = await _connect(client, s["headers"], "slack")
    assert cb.status_code == 302 and "result=connected" in cb.headers["location"]
    lst = {i["provider"]: i for i in (await client.get("/v1/integrations", headers=s["headers"])).json()["data"]}
    assert lst["slack"]["status"] == "connected" and lst["slack"]["account"] == "Acme"
    assert "token" not in json.dumps(lst)

    r = await client.post(
        "/v1/tasks",
        headers=s["headers"],
        json={
            "task_type": "agent",
            "input": {"template": "market_brief", "objective": "Brief on SME AI", "params": {"channel": "#strategy"}},
        },
    )
    tid = r.json()["id"]
    t = (await client.get(f"/v1/tasks/{tid}", headers=s["headers"])).json()
    assert not any(u.endswith("/chat.postMessage") for u, _ in providers.calls)  # nothing before approval
    await client.post(
        f"/v1/tasks/{tid}/approve", headers=s["headers"], json={"approval_id": t["approvals"][0]["id"], "approved": True}
    )
    t = (await client.get(f"/v1/tasks/{tid}", headers=s["headers"])).json()
    assert t["output"]["actions"][0]["status"] == "sent"
    posted = [b for u, b in providers.calls if u.endswith("/chat.postMessage")]
    assert posted and posted[0]["channel"] == "#strategy"


async def test_gmail_sends_with_attachment_after_refresh(client: httpx.AsyncClient, providers: FakeProviders) -> None:
    s = await signup(client)
    await upgrade(client, s["headers"])
    assert "result=connected" in (await _connect(client, s["headers"], "google")).headers["location"]
    r = await client.post(
        "/v1/tasks",
        headers=s["headers"],
        json={
            "task_type": "agent",
            "input": {
                "template": "proposal_from_files",
                "objective": "Proposal for Acme",
                "params": {"email_to": "client@example.com"},
            },
        },
    )
    tid = r.json()["id"]
    t = (await client.get(f"/v1/tasks/{tid}", headers=s["headers"])).json()
    await client.post(
        f"/v1/tasks/{tid}/approve", headers=s["headers"], json={"approval_id": t["approvals"][0]["id"], "approved": True}
    )
    t = (await client.get(f"/v1/tasks/{tid}", headers=s["headers"])).json()
    assert t["output"]["actions"][0]["status"] == "sent", t["output"]["actions"]
    # the stored token had expires_in=0, so a refresh happened first
    assert any(b.get("grant_type") == "refresh_token" for _, b in providers.calls)
    raw = [b["raw"] for u, b in providers.calls if u.endswith("/messages/send")][0]
    msg = message_from_bytes(base64.urlsafe_b64decode(raw))
    assert msg["To"] == "client@example.com"
    assert any(p.get_filename() for p in msg.walk())


async def test_slack_failure_reported_and_isolation(client: httpx.AsyncClient, providers: FakeProviders) -> None:
    a = await signup(client, "a@example.com")
    b = await signup(client, "b@example.com")
    await upgrade(client, a["headers"])
    await upgrade(client, b["headers"])
    await _connect(client, a["headers"], "slack")
    # B's workspace has no Slack: B's approved post stays in the outbox
    r = await client.post(
        "/v1/tasks",
        headers=b["headers"],
        json={
            "task_type": "agent",
            "input": {"template": "market_brief", "objective": "B brief", "params": {"channel": "#b"}},
        },
    )
    tid = r.json()["id"]
    t = (await client.get(f"/v1/tasks/{tid}", headers=b["headers"])).json()
    await client.post(
        f"/v1/tasks/{tid}/approve", headers=b["headers"], json={"approval_id": t["approvals"][0]["id"], "approved": True}
    )
    t = (await client.get(f"/v1/tasks/{tid}", headers=b["headers"])).json()
    assert t["output"]["actions"][0]["status"] == "stored_in_outbox"
    # B cannot disconnect A's integration; a state token for A can't be replayed by B for a different provider
    assert (await client.delete("/v1/integrations/slack", headers=b["headers"])).status_code == 404
    providers.slack_ok = False
    r = await client.post(
        "/v1/tasks",
        headers=a["headers"],
        json={
            "task_type": "agent",
            "input": {"template": "market_brief", "objective": "A brief", "params": {"channel": "#x"}},
        },
    )
    tid = r.json()["id"]
    t = (await client.get(f"/v1/tasks/{tid}", headers=a["headers"])).json()
    await client.post(
        f"/v1/tasks/{tid}/approve", headers=a["headers"], json={"approval_id": t["approvals"][0]["id"], "approved": True}
    )
    t = (await client.get(f"/v1/tasks/{tid}", headers=a["headers"])).json()
    assert t["output"]["actions"][0]["status"] == "failed"
    assert (await client.delete("/v1/integrations/slack", headers=a["headers"])).status_code == 200


async def test_bad_state_is_rejected(client: httpx.AsyncClient, providers: FakeProviders) -> None:
    s = await signup(client)
    r = await client.post("/v1/integrations/slack/connect", headers=s["headers"])
    state = parse_qs(urlparse(r.json()["authorize_url"]).query)["state"][0]
    bad = await client.get("/v1/integrations/google/callback", params={"state": state, "code": "x"})
    assert "result=invalid_state" in bad.headers["location"]
    forged = await client.get("/v1/integrations/slack/callback", params={"state": "abc", "code": "x"})
    assert "result=invalid_state" in forged.headers["location"]
