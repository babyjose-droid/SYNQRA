"""Claude (Anthropic Messages API) as the model provider.

The first tests use a fake Anthropic endpoint, so they run in CI for free. `test_live_claude_end_to_end` calls the
REAL API and only runs when LIVE_ANTHROPIC_API_KEY is set (the "Live provider smoke test" workflow, or locally).
"""

import json
import os
from collections.abc import Iterator

import httpx
import pytest

from synqra_api.config import get_settings
from synqra_api.providers import _sse
from synqra_api.providers.registry import get_registry, load_registry

from .conftest import parse_sse, signup

LIVE_KEY = os.environ.get("LIVE_ANTHROPIC_API_KEY")


def _sse_body(text: str, *, error_first: bool = False) -> bytes:
    events = []
    if error_first:
        events.append({"type": "error", "error": {"type": "overloaded_error", "message": "Overloaded"}})
    else:
        events += [
            {"type": "message_start", "message": {"usage": {"input_tokens": 42}}},
            *[{"type": "content_block_delta", "delta": {"type": "text_delta", "text": w}} for w in text.split(" ")],
            {"type": "message_delta", "usage": {"output_tokens": 7}},
            {"type": "message_stop"},
        ]
    return "".join(f"event: {e['type']}\ndata: {json.dumps(e)}\n\n" for e in events).encode()


class FakeAnthropic:
    def __init__(self) -> None:
        self.requests: list[dict[str, object]] = []
        self.overloaded: set[str] = set()  # model IDs that fail with overloaded_error

    def handler(self, req: httpx.Request) -> httpx.Response:
        assert req.url == httpx.URL("https://api.anthropic.com/v1/messages")
        body = json.loads(req.content)
        self.requests.append({"headers": dict(req.headers), "body": body})
        if req.headers.get("x-api-key") != "test-anthropic-key":
            return httpx.Response(401, json={"type": "error", "error": {"type": "authentication_error"}})
        if body["model"] in self.overloaded:
            return httpx.Response(
                200, content=_sse_body("", error_first=True), headers={"content-type": "text/event-stream"}
            )
        return httpx.Response(200, content=_sse_body("Hello from Claude"), headers={"content-type": "text/event-stream"})


@pytest.fixture
def claude_only(monkeypatch: pytest.MonkeyPatch) -> Iterator[FakeAnthropic]:
    fake = FakeAnthropic()
    s = get_settings()
    monkeypatch.setattr(s, "anthropic_api_key", "test-anthropic-key")
    monkeypatch.setattr(s, "model_providers", "anthropic")
    monkeypatch.setattr(_sse, "TRANSPORT", httpx.MockTransport(fake.handler))
    get_registry.cache_clear()
    yield fake
    get_registry.cache_clear()


async def test_chat_routes_to_claude_only(client: httpx.AsyncClient, claude_only: FakeAnthropic) -> None:
    s = await signup(client)
    models = (await client.get("/v1/models", headers=s["headers"])).json()
    items = models["data"] if isinstance(models, dict) else models
    assert items and all(m["provider"] == "anthropic" for m in items)  # mock models hidden

    r = await client.post("/v1/chat/completions", headers=s["headers"], json={"message": "Say hello"})
    events = parse_sse(r.text)
    route = next(d for e, d in events if e == "route")
    assert route["provider"] == "anthropic" and route["model_id"].startswith("claude-")
    assert "".join(d["text"] for e, d in events if e == "token").replace(" ", "") == "HellofromClaude"
    usage = next(d for e, d in events if e == "usage")
    assert usage["input_tokens"] == 42 and usage["output_tokens"] == 7 and usage["credits"] > 0
    sent = claude_only.requests[0]
    assert sent["headers"]["anthropic-version"] == "2023-06-01"  # type: ignore[index]
    assert sent["body"]["max_tokens"] == get_settings().max_output_tokens  # type: ignore[index]


async def test_overloaded_model_falls_back_to_another_claude(client: httpx.AsyncClient, claude_only: FakeAnthropic) -> None:
    s = await signup(client)
    first = parse_sse((await client.post("/v1/chat/completions", headers=s["headers"], json={"message": "Hi"})).text)
    primary = next(d for e, d in first if e == "route")["model_id"]
    claude_only.overloaded.add(primary)
    events = parse_sse((await client.post("/v1/chat/completions", headers=s["headers"], json={"message": "Hi"})).text)
    routes = [d for e, d in events if e == "route"]
    assert routes[0]["model_id"] == primary and len(routes) == 2
    assert routes[1]["model_id"] != primary and routes[1]["provider"] == "anthropic"
    assert any(e == "done" for e, _ in events)


def test_claude_only_requires_a_key() -> None:
    s = get_settings().model_copy(update={"model_providers": "anthropic", "anthropic_api_key": None})
    with pytest.raises(RuntimeError, match="none of them has an API key"):
        load_registry(s.model_registry_path, s)


@pytest.mark.skipif(not LIVE_KEY, reason="set LIVE_ANTHROPIC_API_KEY to test against the real Claude API")
async def test_live_claude_end_to_end(client: httpx.AsyncClient, monkeypatch: pytest.MonkeyPatch) -> None:
    """Real API: sign up, ask a question, get a streamed, metered answer. Spend: a few hundred tokens."""
    s = get_settings()
    monkeypatch.setattr(s, "anthropic_api_key", LIVE_KEY)
    monkeypatch.setattr(s, "model_providers", "anthropic")
    monkeypatch.setattr(s, "max_output_tokens", 64)
    get_registry.cache_clear()
    try:
        u = await signup(client)
        r = await client.post(
            "/v1/chat/completions",
            headers=u["headers"],
            json={"message": "In one short sentence: what is the capital of India?"},
        )
        events = parse_sse(r.text)
        errors = [d for e, d in events if e == "error"]
        assert not errors, errors
        route = next(d for e, d in events if e == "route")
        answer = "".join(d["text"] for e, d in events if e == "token")
        usage = next(d for e, d in events if e == "usage")
        print(f"\nlive: {route['model_id']} → {answer!r} ({usage['input_tokens']} in / {usage['output_tokens']} out)")
        assert route["provider"] == "anthropic" and "delhi" in answer.lower()
        assert usage["output_tokens"] > 0 and usage["credits"] > 0
    finally:
        get_registry.cache_clear()
