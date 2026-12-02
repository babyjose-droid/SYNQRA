"""Request IDs, metrics, readiness and the provider circuit breaker."""

import httpx
import pytest

from synqra_api import observability
from synqra_api.providers import ProviderError, get_registry
from synqra_api.routing import health as provider_health
from synqra_api.routing.router import route

from .conftest import parse_sse, signup


@pytest.fixture(autouse=True)
def _clean() -> None:
    provider_health.reset()
    observability.reset_metrics()


async def test_request_id_is_returned_and_honoured(client: httpx.AsyncClient) -> None:
    r = await client.get("/health")
    assert len(r.headers["x-request-id"]) == 32
    r = await client.get("/health", headers={"X-Request-Id": "trace-abc-123"})
    assert r.headers["x-request-id"] == "trace-abc-123"
    r = await client.get("/health", headers={"X-Request-Id": "bad id\nwith newline"})
    assert r.headers["x-request-id"] != "bad id\nwith newline"


async def test_latency_metrics_use_route_templates(client: httpx.AsyncClient) -> None:
    s = await signup(client)
    await client.get("/v1/tasks/00000000-0000-0000-0000-000000000000", headers=s["headers"])
    keys = observability.snapshot()
    assert any("Route=/v1/tasks/{task_id}" in k for k in keys), keys
    assert not any("00000000" in k for k in keys)  # no high-cardinality IDs in metric dimensions


async def test_readiness_checks_database(client: httpx.AsyncClient) -> None:
    r = await client.get("/health/ready")
    assert r.status_code == 200 and r.json()["checks"]["database"] == "ok"


def test_circuit_breaker_opens_and_router_skips_provider() -> None:
    reg = get_registry()
    first = route(reg, "Write a short poem", context_tokens=100).primary
    assert first is not None
    for _ in range(provider_health.FAILURE_THRESHOLD):
        provider_health.record_failure(first.provider, first.id, retryable=True)
    assert provider_health.is_open(first.provider)
    decision = route(reg, "Write a short poem", context_tokens=100)
    assert decision.primary is None or decision.primary.provider != first.provider
    skipped = [c for c in decision.candidates if c.model.provider == first.provider]
    assert skipped and all("temporarily unavailable" in (c.reason or "") for c in skipped)
    # non-retryable errors (bad request) never trip the breaker
    provider_health.reset()
    for _ in range(10):
        provider_health.record_failure(first.provider, first.id, retryable=False)
    assert not provider_health.is_open(first.provider)


def test_breaker_window_resets() -> None:
    for i in range(provider_health.FAILURE_THRESHOLD - 1):
        provider_health.record_failure("p", "m", retryable=True, now=float(i))
    provider_health.record_failure("p", "m", retryable=True, now=1000.0)  # outside the window
    assert not provider_health.is_open("p", now=1000.0)


async def test_chat_records_provider_latency(client: httpx.AsyncClient) -> None:
    s = await signup(client)
    r = await client.post("/v1/chat/completions", headers=s["headers"], json={"message": "Hello there"})
    assert any(e == "done" for e, _ in parse_sse(r.text))
    assert any(k.startswith("ProviderLatency|") for k in observability.snapshot())


def test_provider_error_type_is_retryable_by_default() -> None:
    assert ProviderError("x").retryable
