import hashlib
import hmac
import json
import uuid

from synqra_api.config import get_settings

from .conftest import signup, upgrade


async def test_checkout_idempotent_and_plan_activation(client):
    s = await signup(client)
    key = {"Idempotency-Key": uuid.uuid4().hex}
    r1 = await client.post("/v1/billing/checkout", headers={**s["headers"], **key}, json={"kind": "plan", "item_id": "pro"})
    r2 = await client.post("/v1/billing/checkout", headers={**s["headers"], **key}, json={"kind": "plan", "item_id": "pro"})
    assert r1.json()["order_id"] == r2.json()["order_id"] and r1.json()["amount"] == 79900
    oid = r1.json()["order_id"]
    assert (await client.post(f"/v1/billing/mock/complete/{oid}", headers=s["headers"])).json()["fulfilled"]
    assert (await client.post(f"/v1/billing/mock/complete/{oid}", headers=s["headers"])).json()["fulfilled"] is False
    sub = (await client.get("/v1/billing/subscription", headers=s["headers"])).json()
    assert sub["plan_id"] == "pro" and sub["subscription"]["status"] == "active"
    assert (await client.get("/v1/usage", headers=s["headers"])).json()["balance"] == 520_000
    bad = await client.post(
        "/v1/billing/checkout",
        headers={**s["headers"], "Idempotency-Key": uuid.uuid4().hex},
        json={"kind": "plan", "item_id": "enterprise"},
    )
    assert bad.status_code == 422
    assert (
        await client.post("/v1/billing/checkout", headers=s["headers"], json={"kind": "topup", "item_id": "small"})
    ).status_code == 422  # missing key


async def test_razorpay_webhook_signature(client, monkeypatch):
    s = await signup(client)
    order = (
        await client.post(
            "/v1/billing/checkout",
            headers={**s["headers"], "Idempotency-Key": "k" * 10},
            json={"kind": "topup", "item_id": "small"},
        )
    ).json()["order_id"]
    monkeypatch.setattr(get_settings(), "razorpay_webhook_secret", "whsec-test")
    body = json.dumps(
        {"event": "payment.captured", "payload": {"payment": {"entity": {"id": "pay_1", "order_id": order}}}}
    ).encode()
    bad = await client.post("/v1/billing/webhooks/razorpay", content=body, headers={"X-Razorpay-Signature": "nope"})
    assert bad.status_code == 400
    sig = hmac.new(b"whsec-test", body, hashlib.sha256).hexdigest()
    for _ in range(2):  # replay is idempotent
        ok = await client.post("/v1/billing/webhooks/razorpay", content=body, headers={"X-Razorpay-Signature": sig})
        assert ok.status_code == 200
    assert (await client.get("/v1/usage", headers=s["headers"])).json()["balance"] == 70_000


async def test_team_invites_roles_and_caps(client):
    owner = await signup(client, "owner@example.com")
    member = await signup(client, "member@example.com")
    ws = (await client.post("/v1/workspaces", headers=owner["headers"], json={"name": "Alpha Team"})).json()
    oh = {**owner["headers"], "X-Workspace-Id": str(ws["id"])}
    await upgrade(client, oh, "team")
    inv = await client.post("/v1/workspace/invites", headers=oh, json={"email": "member@example.com", "role": "member"})
    assert inv.status_code == 201
    token = inv.json()["accept_url"].split("token=")[1]
    wrong = await signup(client, "other@example.com")
    assert (await client.post("/v1/invites/accept", headers=wrong["headers"], json={"token": token})).status_code == 403
    assert (await client.post("/v1/invites/accept", headers=member["headers"], json={"token": token})).status_code == 200
    mh = {**member["headers"], "X-Workspace-Id": str(ws["id"])}
    assert len((await client.get("/v1/workspace/members", headers=mh)).json()) == 2
    # members cannot administer
    assert (
        await client.patch(f"/v1/workspace/members/{owner['workspace_id']}", headers=mh, json={"role": "admin"})
    ).status_code == 403
    assert (await client.get("/v1/admin/workspace/usage", headers=mh)).status_code == 403
    # cap the member, then chat is refused once usage reaches it
    me = (await client.get("/v1/me", headers=member["headers"])).json()
    await client.patch(f"/v1/workspace/members/{me['id']}", headers=oh, json={"monthly_credit_cap": 1})
    assert (await client.post("/v1/chat/completions", headers=mh, json={"message": "hi"})).status_code == 200
    r = await client.post("/v1/chat/completions", headers=mh, json={"message": "hi again"})
    assert r.status_code == 402 and r.json()["error"]["code"] == "member_cap_reached"
    # last owner protection
    owner_me = (await client.get("/v1/me", headers=owner["headers"])).json()
    r = await client.patch(f"/v1/workspace/members/{owner_me['id']}", headers=oh, json={"role": "member"})
    assert r.status_code == 409


async def test_workspace_admin_settings_usage_audit(client):
    s = await signup(client)
    await client.post("/v1/chat/completions", headers=s["headers"], json={"message": "hello"})
    usage = (await client.get("/v1/admin/workspace/usage", headers=s["headers"])).json()
    assert usage["by_model"][0]["requests"] == 1
    r = await client.patch(
        "/v1/admin/workspace/settings", headers=s["headers"], json={"allowed_providers": ["anthropic"], "retention_days": 30}
    )
    assert r.json()["allowed_providers"] == ["anthropic"]
    # with only anthropic allowed (no key in tests) chat has no eligible model
    r = await client.post("/v1/chat/completions", headers=s["headers"], json={"message": "hello"})
    assert r.status_code == 422 and r.json()["error"]["code"] == "no_eligible_model"
    assert (
        await client.patch("/v1/admin/workspace/settings", headers=s["headers"], json={"allow_training": True})
    ).status_code == 422
    audit = (await client.get("/v1/admin/workspace/audit?action=policy", headers=s["headers"])).json()
    assert audit[0]["action"] == "policy.update"
    assert (await client.get("/v1/admin/platform/tenants", headers=s["headers"])).status_code == 403


async def test_platform_admin(client):
    s = await signup(client)
    from synqra_api.cli import make_admin

    await make_admin("a@example.com")
    providers = (await client.get("/v1/admin/platform/providers", headers=s["headers"])).json()
    assert {p["model_id"] for p in providers} >= {"mock-fast", "mock-pro"}
    tenants = (await client.get("/v1/admin/platform/tenants", headers=s["headers"])).json()
    assert tenants[0]["members"] == 1


async def test_export_and_delete_account(client):
    s = await signup(client)
    await client.post("/v1/chat/completions", headers=s["headers"], json={"message": "remember this"})
    await client.post("/v1/files", headers=s["headers"], files={"file": ("n.txt", b"private notes here")})
    data = (await client.get("/v1/me/export", headers=s["headers"])).json()
    assert data["conversations"][0]["messages"][0]["content"] == "remember this"
    bad = await client.post(
        "/v1/me/delete",
        headers=s["headers"],
        json={"email": "a@example.com", "password": "correct-horse-1", "confirm": "yes"},
    )
    assert bad.status_code == 400
    ok = await client.post(
        "/v1/me/delete",
        headers=s["headers"],
        json={"email": "a@example.com", "password": "correct-horse-1", "confirm": "DELETE"},
    )
    assert ok.status_code == 200
    assert (await client.get("/v1/me", headers=s["headers"])).status_code == 401
    login = await client.post("/v1/auth/login", json={"email": "a@example.com", "password": "correct-horse-1"})
    assert login.status_code == 401
    # the email can be used again for a fresh account
    await signup(client, "a@example.com")


async def test_retention_sweep(client):
    from datetime import timedelta

    from synqra_api import db
    from synqra_api.jobs import run_job
    from synqra_api.models import Conversation, Message, utcnow

    s = await signup(client)
    await client.post("/v1/chat/completions", headers=s["headers"], json={"message": "old message"})
    async with db.session_scope() as session:
        from sqlalchemy import update

        await session.execute(update(Message).values(created_at=utcnow() - timedelta(days=400)))
        await session.execute(update(Conversation).values(created_at=utcnow() - timedelta(days=400)))
        await session.commit()
    await run_job("retention.sweep", {})
    assert (await client.get("/v1/conversations", headers=s["headers"])).json() == []
