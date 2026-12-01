from synqra_api.evals import grade

from .conftest import parse_sse, signup, upgrade


async def test_compare_two_models_charges_each(client):
    s = await signup(client)
    denied = await client.post(
        "/v1/chat/compare", headers=s["headers"], json={"message": "x", "model_ids": ["mock-fast", "mock-pro"]}
    )
    assert denied.status_code == 403 and denied.json()["error"]["code"] == "plan_upgrade_required"
    await upgrade(client, s["headers"], "pro")
    start = (await client.get("/v1/usage", headers=s["headers"])).json()["balance"]
    r = await client.post(
        "/v1/chat/compare",
        headers=s["headers"],
        json={"message": "Draft a launch email", "model_ids": ["mock-fast", "mock-pro"]},
    )
    assert r.status_code == 200, r.text
    out = r.json()
    assert [o["model_id"] for o in out] == ["mock-fast", "mock-pro"]
    assert all(o["error"] is None and o["credits"] >= 1 for o in out)
    u = (await client.get("/v1/usage", headers=s["headers"])).json()
    assert u["balance"] == start - sum(o["credits"] for o in out)
    bad = await client.post(
        "/v1/chat/compare", headers=s["headers"], json={"message": "x", "model_ids": ["mock-fast", "not-a-model"]}
    )
    assert bad.json()[1]["error"]


async def test_feedback_scoped_to_workspace(client):
    a = await signup(client, "a@example.com")
    b = await signup(client, "b@example.com")
    events = parse_sse((await client.post("/v1/chat/completions", headers=a["headers"], json={"message": "hi"})).text)
    msg_id = next(d for e, d in events if e == "done")["message_id"]
    assert (
        await client.post("/v1/feedback", headers=a["headers"], json={"rating": "up", "message_id": msg_id})
    ).status_code == 201
    assert (
        await client.post("/v1/feedback", headers=b["headers"], json={"rating": "down", "message_id": msg_id})
    ).status_code == 404


async def test_studio_export_and_image(client):
    s = await signup(client)
    await upgrade(client, s["headers"])
    for fmt, magic in [("docx", b"PK"), ("pptx", b"PK"), ("xlsx", b"PK"), ("pdf", b"%PDF"), ("md", b"# ")]:
        r = await client.post(
            "/v1/studio/export",
            headers=s["headers"],
            json={"format": fmt, "title": "Q3 Plan", "content": "# Goals\n- Grow\n- Hire\n\nText."},
        )
        assert r.status_code == 200 and r.content.startswith(magic), fmt
    saved = (
        await client.post(
            "/v1/studio/export",
            headers=s["headers"],
            json={"format": "docx", "title": "Saved", "content": "Body", "save": True},
        )
    ).json()
    assert saved["kind"] == "document"
    img = await client.post("/v1/studio/images", headers=s["headers"], json={"prompt": "Ribbon of light"})
    assert img.status_code == 201
    a = img.json()
    content = await client.get(f"/v1/studio/assets/{a['id']}/content", headers=s["headers"])
    assert content.content.startswith(b"<svg") and "default-src 'none'" in content.headers["content-security-policy"]
    assert len((await client.get("/v1/studio/assets", headers=s["headers"])).json()) == 2
    u = (await client.get("/v1/usage", headers=s["headers"])).json()
    assert any(e["intent"] == "image" and e["credits"] == 50 for e in u["events"])
    other = await signup(client, "o@example.com")
    assert (await client.get(f"/v1/studio/assets/{a['id']}/content", headers=other["headers"])).status_code == 404


def test_eval_grading():
    ok, _ = grade({"must_include": ["Paris"], "max_chars": 50}, "Paris")
    assert ok
    ok, issues = grade({"must_include": ["500"]}, "The difference is 400")
    assert not ok and "missing" in issues[0]
