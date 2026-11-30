import uuid
from collections.abc import AsyncIterator

from synqra_api.providers import ProviderError, StreamChunk, Usage
from synqra_api.providers.registry import get_registry

from .conftest import parse_sse, signup


async def chat(client, headers, **body):
    r = await client.post("/v1/chat/completions", headers=headers, json={"message": "hello", **body})
    return r


async def test_chat_streams_and_charges_credits(client):
    s = await signup(client)
    r = await chat(client, s["headers"], message="Draft a launch email")
    assert r.status_code == 200
    events = parse_sse(r.text)
    kinds = [e for e, _ in events]
    assert kinds[0] == "route" and kinds[-1] == "done" and "token" in kinds and "usage" in kinds
    route = events[0][1]
    assert route["model_id"] == "mock-pro" and route["intent"] == "writing"
    usage = next(d for e, d in events if e == "usage")
    assert usage["credits"] > 0
    assert usage["balance_after"] == 20_000 - usage["credits"]

    u = (await client.get("/v1/usage", headers=s["headers"])).json()
    assert u["balance"] == usage["balance_after"]
    assert u["events"][0]["credits"] == usage["credits"]
    # ledger reconciles with usage events
    assert sum(x["credits_delta"] for x in u["ledger"]) == 20_000 - sum(e["credits"] for e in u["events"])

    conv_id = route["conversation_id"]
    msgs = (await client.get(f"/v1/conversations/{conv_id}/messages", headers=s["headers"])).json()
    assert [m["role"] for m in msgs] == ["user", "assistant"]
    assert msgs[1]["model_id"] == "mock-pro"


async def test_continue_conversation(client):
    s = await signup(client)
    first = parse_sse((await chat(client, s["headers"])).text)
    conv_id = first[0][1]["conversation_id"]
    await chat(client, s["headers"], conversation_id=conv_id, message="and more")
    msgs = (await client.get(f"/v1/conversations/{conv_id}/messages", headers=s["headers"])).json()
    assert len(msgs) == 4


async def test_cross_tenant_isolation(client):
    a = await signup(client, "a@example.com")
    b = await signup(client, "b@example.com")
    conv_id = parse_sse((await chat(client, a["headers"])).text)[0][1]["conversation_id"]
    # B cannot read A's conversation
    r = await client.get(f"/v1/conversations/{conv_id}/messages", headers=b["headers"])
    assert r.status_code == 404
    # B cannot post into A's conversation
    r = await chat(client, b["headers"], conversation_id=conv_id)
    assert r.status_code == 404
    # B cannot act in A's workspace by sending its ID
    r = await client.get("/v1/usage", headers={**b["headers"], "X-Workspace-Id": a["workspace_id"]})
    assert r.status_code == 403 and r.json()["error"]["code"] == "forbidden_workspace"
    r = await client.get("/v1/usage", headers={**b["headers"], "X-Workspace-Id": str(uuid.uuid4())})
    assert r.status_code == 403
    assert (await client.get("/v1/conversations", headers=b["headers"])).json() == []


async def test_insufficient_credits_refused_before_provider_call(client):
    s = await signup(client)
    from synqra_api import db
    from synqra_api.billing import post_ledger

    async with db.session_scope() as session:
        await post_ledger(session, uuid.UUID(s["workspace_id"]), "debit", -19_990)
        await session.commit()
    r = await chat(client, s["headers"], message="Draft a long report email")
    assert r.status_code == 402 and r.json()["error"]["code"] == "insufficient_credits"
    u = (await client.get("/v1/usage", headers=s["headers"])).json()
    assert u["events"] == [] and u["balance"] == 10


async def test_expert_mode_model_preference(client):
    s = await signup(client)
    events = parse_sse(
        (await chat(client, s["headers"], mode="expert", model_preference="mock-fast", message="Draft a launch email")).text
    )
    assert events[0][1]["model_id"] == "mock-fast" and events[0][1]["reason"] == "chosen by you"


class FailingProvider:
    name = "mock"

    async def stream(self, request) -> AsyncIterator[StreamChunk]:
        if request.model_id == "mock-fast":
            raise ProviderError("down", retryable=True)
        yield StreamChunk(text="fallback answer")
        yield StreamChunk(usage=Usage(10, 2))


async def test_fallback_before_first_token(client, monkeypatch):
    s = await signup(client)
    reg = get_registry()
    monkeypatch.setitem(reg.providers, "mock", FailingProvider())
    events = parse_sse((await chat(client, s["headers"], message="hello there")).text)
    routes = [d for e, d in events if e == "route"]
    assert [r["model_id"] for r in routes] == ["mock-fast", "mock-pro"]
    assert routes[1]["reason"] == "fallback after provider error"
    assert events[-1][0] == "done"
    u = (await client.get("/v1/usage", headers=s["headers"])).json()
    assert u["events"][0]["model_id"] == "mock-pro"


async def test_no_fallback_to_model_below_quality_bar(client, monkeypatch):
    s = await signup(client)

    class Down:
        name = "mock"

        async def stream(self, request):
            raise ProviderError("down", retryable=True)
            yield  # pragma: no cover

    monkeypatch.setitem(get_registry().providers, "mock", Down())
    events = parse_sse((await chat(client, s["headers"], message="Draft a launch email")).text)
    assert [d["model_id"] for e, d in events if e == "route"] == ["mock-pro"]
    assert events[-1][0] == "error" and events[-1][1]["code"] == "provider_error"
    u = (await client.get("/v1/usage", headers=s["headers"])).json()
    assert u["balance"] == 20_000 and u["events"][0]["outcome"] == "error"
