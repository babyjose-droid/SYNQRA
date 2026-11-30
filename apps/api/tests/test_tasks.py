from synqra_api.agents.tools import calculate

from .conftest import signup, upgrade


async def create(client, headers, **body):
    return await client.post("/v1/tasks", headers=headers, json=body)


async def detail(client, headers, tid):
    return (await client.get(f"/v1/tasks/{tid}", headers=headers)).json()


async def test_research_runs_with_sources_and_citations(client):
    s = await signup(client)
    r = await create(client, s["headers"], task_type="research", input={"question": "How are SMEs adopting AI?"})
    assert r.status_code == 201, r.text
    t = await detail(client, s["headers"], r.json()["id"])
    assert t["status"] == "completed", t
    assert [st["status"] for st in t["steps"]] == ["done", "done", "done", "done"]
    assert len(t["sources"]) >= 3 and t["sources"][0]["url"].startswith("https://example.com/")
    assert t["output"]["report"] and t["output"]["citation_check"]["invalid"] == []
    assert t["credits_used"] > 0
    for fmt, magic in [("md", b"# "), ("docx", b"PK"), ("pdf", b"%PDF")]:
        e = await client.get(f"/v1/tasks/{t['id']}/export?format={fmt}", headers=s["headers"])
        assert e.status_code == 200 and e.content.startswith(magic)
    usage = (await client.get("/v1/usage", headers=s["headers"])).json()
    assert any(ev["intent"] == "search" for ev in usage["events"])


async def test_research_budget_cap_fails_cleanly(client):
    s = await signup(client)
    r = await create(client, s["headers"], task_type="research", input={"question": "Tiny budget question"}, budget_cap=100)
    t = await detail(client, s["headers"], r.json()["id"])
    assert t["status"] in ("failed", "completed")
    assert t["credits_used"] <= 100


async def test_agent_pauses_for_approval_then_executes(client):
    s = await signup(client)
    await upgrade(client, s["headers"])
    r = await create(
        client,
        s["headers"],
        task_type="agent",
        input={
            "template": "market_brief",
            "objective": "Brief on Indian SME AI adoption",
            "params": {"channel": "#strategy"},
        },
    )
    tid = r.json()["id"]
    t = await detail(client, s["headers"], tid)
    assert t["status"] == "awaiting_approval"
    assert t["steps"][-1]["status"] == "awaiting_approval"
    assert all(st["status"] == "done" for st in t["steps"][:-1])
    art = t["output"]["artifacts"][0]
    assert art["format"] == "pptx"
    dl = await client.get(f"/v1/tasks/{tid}/artifacts/{art['name']}", headers=s["headers"])
    assert dl.status_code == 200 and dl.content.startswith(b"PK")
    appr = t["approvals"][0]
    assert appr["action_type"] == "post_message" and appr["payload"]["params"]["channel"] == "#strategy"
    # nothing was executed before approval
    assert "actions" not in t["output"]

    r = await client.post(
        f"/v1/tasks/{tid}/approve", headers=s["headers"], json={"approval_id": appr["id"], "approved": True}
    )
    assert r.status_code == 200
    t = await detail(client, s["headers"], tid)
    assert t["status"] == "completed"
    assert t["output"]["actions"][0]["status"] == "stored_in_outbox"
    # cannot decide twice
    r = await client.post(
        f"/v1/tasks/{tid}/approve", headers=s["headers"], json={"approval_id": appr["id"], "approved": True}
    )
    assert r.status_code == 409


async def test_agent_rejection_and_invalid_edit(client):
    s = await signup(client)
    await upgrade(client, s["headers"])
    tid = (
        await create(
            client,
            s["headers"],
            task_type="agent",
            input={
                "template": "proposal_from_files",
                "objective": "Proposal for Acme",
                "params": {"email_to": "client@example.com"},
            },
        )
    ).json()["id"]
    t = await detail(client, s["headers"], tid)
    appr = t["approvals"][0]
    bad = await client.post(
        f"/v1/tasks/{tid}/approve",
        headers=s["headers"],
        json={"approval_id": appr["id"], "approved": True, "edited_parameters": {"to": "nope"}},
    )
    assert bad.status_code == 422
    await client.post(f"/v1/tasks/{tid}/approve", headers=s["headers"], json={"approval_id": appr["id"], "approved": False})
    t = await detail(client, s["headers"], tid)
    assert t["status"] == "completed" and t["steps"][-1]["status"] == "skipped"
    assert "actions" not in t["output"]


async def test_task_isolation_and_controls(client):
    a = await signup(client, "a@example.com")
    b = await signup(client, "b@example.com")
    await upgrade(client, a["headers"])
    tid = (
        await create(
            client,
            a["headers"],
            task_type="agent",
            input={"template": "market_brief", "objective": "Secret plan", "params": {}},
        )
    ).json()["id"]
    assert (await client.get(f"/v1/tasks/{tid}", headers=b["headers"])).status_code == 404
    t = await detail(client, a["headers"], tid)
    r = await client.post(
        f"/v1/tasks/{tid}/approve", headers=b["headers"], json={"approval_id": t["approvals"][0]["id"], "approved": True}
    )
    assert r.status_code == 404
    assert (await client.post(f"/v1/tasks/{tid}/cancel", headers=b["headers"])).status_code == 404
    assert (await client.post(f"/v1/tasks/{tid}/cancel", headers=a["headers"])).json()["status"] == "cancelled"
    assert (await client.post(f"/v1/tasks/{tid}/resume", headers=a["headers"])).status_code == 409


async def test_unknown_template_and_bad_input(client):
    s = await signup(client)
    await upgrade(client, s["headers"])
    assert (
        await create(client, s["headers"], task_type="agent", input={"template": "hack", "objective": "x" * 10})
    ).status_code == 422
    assert (await create(client, s["headers"], task_type="research", input={"question": ""})).status_code == 422


def test_calculator_is_safe():
    assert calculate("(120000 - 100000) / 100000 * 100") == 20.0
    assert calculate("sum([1, 2, 3])") == 6.0
    assert calculate("1,200 + 300") == 1500.0
    for bad in ["__import__('os')", "open('x')", "2 ** 1000", "[x for x in (1,)]"]:
        try:
            calculate(bad)
        except (ValueError, SyntaxError):
            continue
        raise AssertionError(bad)
