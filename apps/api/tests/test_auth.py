from .conftest import signup


async def test_health(client):
    r = await client.get("/health")
    assert r.json()["status"] == "ok"


async def test_signup_creates_workspace_and_free_credits(client):
    s = await signup(client)
    me = (await client.get("/v1/me", headers=s["headers"])).json()
    assert me["email"] == "a@example.com"
    assert me["workspaces"][0]["role"] == "owner"
    usage = (await client.get("/v1/usage", headers=s["headers"])).json()
    assert usage["balance"] == 20_000
    assert usage["ledger"][0]["event_type"] == "grant"


async def test_duplicate_email_rejected(client):
    await signup(client)
    r = await client.post(
        "/v1/auth/signup", json={"email": "A@example.com", "password": "correct-horse-1", "display_name": "B"}
    )
    assert r.status_code == 409
    assert r.json()["error"]["code"] == "email_taken"


async def test_login_and_bad_password(client):
    await signup(client)
    ok = await client.post("/v1/auth/login", json={"email": "a@example.com", "password": "correct-horse-1"})
    assert ok.status_code == 200 and ok.json()["access_token"]
    bad = await client.post("/v1/auth/login", json={"email": "a@example.com", "password": "wrong-password"})
    assert bad.status_code == 401 and bad.json()["error"]["code"] == "invalid_credentials"


async def test_requires_token(client):
    r = await client.get("/v1/me")
    assert r.status_code == 401
    r = await client.get("/v1/me", headers={"Authorization": "Bearer not-a-token"})
    assert r.status_code == 401
