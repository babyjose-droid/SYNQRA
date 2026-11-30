from collections.abc import AsyncIterator
from typing import Any

from ._sse import post_sse
from .base import GenerateRequest, StreamChunk, Usage


class OpenAIProvider:
    """OpenAI Chat Completions API (official HTTP API, streaming with usage)."""

    name = "openai"
    url = "https://api.openai.com/v1/chat/completions"

    def __init__(self, api_key: str, timeout: float) -> None:
        self.api_key, self.timeout = api_key, timeout

    async def stream(self, request: GenerateRequest) -> AsyncIterator[StreamChunk]:
        messages: list[dict[str, str]] = []
        if request.system:
            messages.append({"role": "system", "content": request.system})
        messages += [{"role": m.role, "content": m.content} for m in request.messages]
        body: dict[str, Any] = {
            "model": request.model_id,
            "messages": messages,
            "max_completion_tokens": request.max_tokens,
            "stream": True,
            "stream_options": {"include_usage": True},
        }
        headers = {"authorization": f"Bearer {self.api_key}", "content-type": "application/json"}
        usage = Usage(0, 0)
        async for event in post_sse(self.url, headers, body, self.timeout):
            for choice in event.get("choices") or []:
                text = (choice.get("delta") or {}).get("content")
                if text:
                    yield StreamChunk(text=text)
            if event.get("usage"):
                u = event["usage"]
                usage = Usage(int(u.get("prompt_tokens", 0)), int(u.get("completion_tokens", 0)))
        yield StreamChunk(usage=usage)
