from collections.abc import AsyncIterator
from typing import Any

from ._sse import post_sse
from .base import GenerateRequest, StreamChunk, Usage


class GeminiProvider:
    """Google Gemini API (official HTTP API, streamGenerateContent over SSE)."""

    name = "gemini"
    base = "https://generativelanguage.googleapis.com/v1beta/models"

    def __init__(self, api_key: str, timeout: float) -> None:
        self.api_key, self.timeout = api_key, timeout

    async def stream(self, request: GenerateRequest) -> AsyncIterator[StreamChunk]:
        body: dict[str, Any] = {
            "contents": [
                {"role": "model" if m.role == "assistant" else "user", "parts": [{"text": m.content}]}
                for m in request.messages
            ],
            "generationConfig": {"maxOutputTokens": request.max_tokens},
        }
        if request.system:
            body["systemInstruction"] = {"parts": [{"text": request.system}]}
        url = f"{self.base}/{request.model_id}:streamGenerateContent?alt=sse"
        headers = {"x-goog-api-key": self.api_key, "content-type": "application/json"}
        usage = Usage(0, 0)
        async for event in post_sse(url, headers, body, self.timeout):
            for cand in event.get("candidates") or []:
                for part in (cand.get("content") or {}).get("parts") or []:
                    if part.get("text"):
                        yield StreamChunk(text=part["text"])
            meta = event.get("usageMetadata")
            if meta:
                usage = Usage(int(meta.get("promptTokenCount", 0)), int(meta.get("candidatesTokenCount", 0)))
        yield StreamChunk(usage=usage)
