from collections.abc import AsyncIterator
from typing import Any

from ._sse import post_sse
from .base import GenerateRequest, ProviderError, StreamChunk, Usage


class AnthropicProvider:
    """Anthropic Messages API (official HTTP API, streaming)."""

    name = "anthropic"
    url = "https://api.anthropic.com/v1/messages"

    def __init__(self, api_key: str, timeout: float) -> None:
        self.api_key, self.timeout = api_key, timeout

    async def stream(self, request: GenerateRequest) -> AsyncIterator[StreamChunk]:
        body: dict[str, Any] = {
            "model": request.model_id,
            "max_tokens": request.max_tokens,
            "stream": True,
            "messages": [{"role": m.role, "content": m.content} for m in request.messages],
        }
        if request.system:
            body["system"] = request.system
        headers = {"x-api-key": self.api_key, "anthropic-version": "2023-06-01", "content-type": "application/json"}
        input_tokens = output_tokens = 0
        async for event in post_sse(self.url, headers, body, self.timeout):
            kind = event.get("type")
            if kind == "message_start":
                input_tokens = int(event.get("message", {}).get("usage", {}).get("input_tokens", 0))
            elif kind == "content_block_delta":
                text = event.get("delta", {}).get("text")
                if text:
                    yield StreamChunk(text=text)
            elif kind == "message_delta":
                output_tokens = int(event.get("usage", {}).get("output_tokens", output_tokens))
            elif kind == "error":
                # e.g. overloaded_error mid-stream: retryable, the router falls back if no text was sent yet
                err = str(event.get("error", {}).get("type", "error"))
                raise ProviderError(f"Anthropic stream error ({err})", retryable=err != "invalid_request_error")
        yield StreamChunk(usage=Usage(input_tokens, output_tokens))
