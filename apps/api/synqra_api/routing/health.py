"""Per-provider circuit breaker. After repeated retryable failures a provider is skipped by the router for a
cool-down, so users don't wait on a provider that is down. State is per process (each API/worker task learns
on its own); that is enough to stop hammering an outage and needs no shared store."""

import time
from dataclasses import dataclass

from ..observability import metric

FAILURE_THRESHOLD = 5  # consecutive retryable failures
WINDOW_SECONDS = 60.0
COOL_DOWN_SECONDS = 30.0


@dataclass
class _State:
    failures: int = 0
    first_failure: float = 0.0
    open_until: float = 0.0


_states: dict[str, _State] = {}


def is_open(provider: str, now: float | None = None) -> bool:
    st = _states.get(provider)
    return st is not None and (now or time.monotonic()) < st.open_until


def record_success(provider: str, model_id: str, latency_ms: float) -> None:
    _states.pop(provider, None)
    metric("ProviderLatency", round(latency_ms, 1), "Milliseconds", Provider=provider, Model=model_id)


def record_failure(provider: str, model_id: str, retryable: bool, now: float | None = None) -> None:
    metric("ProviderErrors", 1, Provider=provider, Model=model_id)
    if not retryable:
        return
    t = now or time.monotonic()
    st = _states.setdefault(provider, _State())
    if st.failures == 0 or t - st.first_failure > WINDOW_SECONDS:
        st.failures, st.first_failure = 0, t
    st.failures += 1
    if st.failures >= FAILURE_THRESHOLD:
        st.open_until = t + COOL_DOWN_SECONDS
        st.failures = 0
        metric("CircuitOpened", 1, Provider=provider)


def reset() -> None:
    _states.clear()


def status() -> dict[str, dict[str, float]]:
    now = time.monotonic()
    return {p: {"open_for_seconds": max(0.0, s.open_until - now), "recent_failures": s.failures} for p, s in _states.items()}
