"""Logs, request IDs and metrics.

- Logs are JSON lines in deployed environments (CloudWatch Logs Insights can query any field) and plain text locally.
- Every request gets an ID (incoming X-Request-Id is honoured if it looks safe), returned in the response and
  attached to every log line written while handling it.
- Metrics use CloudWatch Embedded Metric Format: one JSON log line per data point, which CloudWatch turns into
  metrics with no agent or API calls. Locally they are kept in memory for tests and /metrics debugging.
"""

import contextvars
import json
import logging
import re
import sys
import time
import uuid
from collections import defaultdict
from typing import Any

from starlette.types import ASGIApp, Message, Receive, Scope, Send

from .config import get_settings

request_id_var: contextvars.ContextVar[str | None] = contextvars.ContextVar("request_id", default=None)
workspace_var: contextvars.ContextVar[str | None] = contextvars.ContextVar("workspace_id", default=None)
_SAFE_ID = re.compile(r"^[A-Za-z0-9._-]{8,64}$")
NAMESPACE = "SYNQRA"
log = logging.getLogger("synqra.access")
metrics_log = logging.getLogger("synqra.metrics")


class JsonFormatter(logging.Formatter):
    converter = time.gmtime  # type: ignore[assignment]

    def format(self, record: logging.LogRecord) -> str:
        out: dict[str, Any] = {
            "ts": self.formatTime(record, "%Y-%m-%dT%H:%M:%S") + f".{int(record.msecs):03d}Z",
            "level": record.levelname,
            "logger": record.name,
            "msg": record.getMessage(),
        }
        if rid := request_id_var.get():
            out["request_id"] = rid
        if ws := workspace_var.get():
            out["workspace_id"] = ws
        for k, v in getattr(record, "fields", {}).items():
            out[k] = v
        if record.exc_info:
            out["exc"] = self.formatException(record.exc_info)
        return json.dumps(out, default=str)


class _EmfFormatter(logging.Formatter):
    def format(self, record: logging.LogRecord) -> str:
        return record.getMessage()


def configure_logging(service: str) -> None:
    s = get_settings()
    root = logging.getLogger()
    for h in list(root.handlers):
        root.removeHandler(h)
    handler = logging.StreamHandler(sys.stdout)
    handler.setFormatter(
        JsonFormatter() if s.log_format == "json" else logging.Formatter("%(asctime)s %(levelname)s %(name)s %(message)s")
    )
    root.addHandler(handler)
    root.setLevel(s.log_level.upper())
    # metrics lines must be raw EMF JSON, never wrapped
    metrics_log.propagate = False
    metrics_log.handlers = []
    if s.log_format == "json":
        mh = logging.StreamHandler(sys.stdout)
        mh.setFormatter(_EmfFormatter())
        metrics_log.addHandler(mh)
    metrics_log.setLevel(logging.INFO)
    global _service
    _service = service


_service = "api"
_counters: dict[str, float] = defaultdict(float)


def metric(name: str, value: float, unit: str = "Count", **dims: str) -> None:
    """Record one data point. Dimensions should be low-cardinality (provider, model, route), never user IDs."""
    key = name + "".join(f"|{k}={v}" for k, v in sorted(dims.items()))
    _counters[key] += value
    if not metrics_log.handlers:
        return
    dims = {"Service": _service, **dims}
    metrics_log.info(
        json.dumps(
            {
                "_aws": {
                    "Timestamp": int(time.time() * 1000),
                    "CloudWatchMetrics": [
                        {
                            "Namespace": NAMESPACE,
                            "Dimensions": [list(dims), ["Service"]],
                            "Metrics": [{"Name": name, "Unit": unit}],
                        }
                    ],
                },
                **dims,
                name: value,
            }
        )
    )


def snapshot() -> dict[str, float]:
    return dict(_counters)


def reset_metrics() -> None:
    _counters.clear()


def _route_label(scope: Scope) -> str:
    route = scope.get("route")
    path = getattr(route, "path", None)
    return str(path) if path else "unmatched"


class RequestContextMiddleware:
    """Pure ASGI (streaming-safe): request ID, access log and latency metric for every HTTP request."""

    def __init__(self, app: ASGIApp) -> None:
        self.app = app

    async def __call__(self, scope: Scope, receive: Receive, send: Send) -> None:
        if scope["type"] != "http":
            await self.app(scope, receive, send)
            return
        incoming = dict(scope.get("headers") or []).get(b"x-request-id", b"").decode("latin-1")
        rid = incoming if _SAFE_ID.match(incoming) else uuid.uuid4().hex
        token = request_id_var.set(rid)
        ws_token = workspace_var.set(None)
        started = time.monotonic()
        status = 500

        async def send_wrapper(message: Message) -> None:
            nonlocal status
            if message["type"] == "http.response.start":
                status = message["status"]
                message.setdefault("headers", [])
                message["headers"] = [*message["headers"], (b"x-request-id", rid.encode())]
            await send(message)

        try:
            await self.app(scope, receive, send_wrapper)
        finally:
            ms = (time.monotonic() - started) * 1000
            route = _route_label(scope)
            if route != "/health":
                log.info(
                    "%s %s %s %.0fms",
                    scope["method"],
                    route,
                    status,
                    ms,
                    extra={
                        "fields": {"method": scope["method"], "route": route, "status": status, "duration_ms": round(ms)}
                    },
                )
                metric("RequestLatency", round(ms, 1), "Milliseconds", Route=route)
                if status >= 500:
                    metric("ServerErrors", 1, Route=route)
            request_id_var.reset(token)
            workspace_var.reset(ws_token)
