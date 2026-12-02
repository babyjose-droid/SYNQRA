import json
from collections.abc import AsyncIterator
from typing import Any

import httpx

from .base import ProviderError

TRANSPORT: httpx.AsyncBaseTransport | None = None  # tests inject a mock transport


async def post_sse(url: str, headers: dict[str, str], body: dict[str, Any], timeout: float) -> AsyncIterator[dict[str, Any]]:
    """POST and yield each JSON `data:` payload of an SSE response."""
    try:
        async with httpx.AsyncClient(timeout=timeout, transport=TRANSPORT) as client:
            async with client.stream("POST", url, headers=headers, json=body) as resp:
                if resp.status_code >= 400:
                    raw = await resp.aread()
                    retryable = resp.status_code in (408, 409, 429) or resp.status_code >= 500
                    detail = _error_type(raw)
                    raise ProviderError(
                        f"Provider returned HTTP {resp.status_code}" + (f" ({detail})" if detail else ""),
                        retryable,
                        resp.status_code,
                    )
                async for line in resp.aiter_lines():
                    if not line.startswith("data:"):
                        continue
                    data = line[5:].strip()
                    if not data or data == "[DONE]":
                        continue
                    try:
                        yield json.loads(data)
                    except json.JSONDecodeError:
                        continue
    except httpx.TimeoutException as exc:
        raise ProviderError("Provider timed out", retryable=True) from exc
    except httpx.HTTPError as exc:
        raise ProviderError("Provider connection failed", retryable=True) from exc


def _error_type(raw: bytes) -> str:
    """The provider's machine-readable error type (e.g. 'not_found_error'), never the full message or request."""
    try:
        err = json.loads(raw).get("error", {})
    except (ValueError, AttributeError):
        return ""
    t = err.get("type") if isinstance(err, dict) else None
    return str(t)[:60] if t else ""
