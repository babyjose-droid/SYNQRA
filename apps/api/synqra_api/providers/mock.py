"""Offline provider for local development and CI. Deterministic output, realistic streaming."""

import asyncio
from collections.abc import AsyncIterator

from .base import GenerateRequest, StreamChunk, Usage, estimate_tokens


class MockProvider:
    name = "mock"

    def __init__(self, delay_seconds: float = 0.0) -> None:
        self.delay = delay_seconds

    async def stream(self, request: GenerateRequest) -> AsyncIterator[StreamChunk]:
        prompt = request.messages[-1].content.strip()
        reply = (
            f'[{request.model_id}] Here is a response to: "{prompt[:120]}".\n\n'
            "This answer comes from SYNQRA's mock provider, so the full flow — routing, streaming, "
            "usage metering and credits — works without API keys. Add a provider key and enable a "
            "model in config/models.yaml to get real answers."
        )
        if request.system and "<documents>" in request.system:
            first = request.system.split('<source id="1"', 1)[1].split(">", 1)[1].split("</source>", 1)[0].strip()
            reply += f'\n\nFrom your documents [1]: "{first[:200]}"'
        words = reply.split(" ")
        for i, word in enumerate(words):
            if self.delay:
                await asyncio.sleep(self.delay)
            yield StreamChunk(text=word if i == 0 else " " + word)
        prompt_text = (request.system or "") + "".join(m.content for m in request.messages)
        yield StreamChunk(usage=Usage(estimate_tokens(prompt_text), estimate_tokens(reply)))
