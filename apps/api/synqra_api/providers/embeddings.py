"""Embedding adapters. The mock embedder is a deterministic hashed bag-of-words so retrieval works offline."""

import hashlib
import math
import re
from dataclasses import dataclass
from typing import Protocol

import httpx

from .base import ProviderError


@dataclass(frozen=True)
class EmbeddingSpec:
    id: str
    provider: str
    dims: int
    price: int
    enabled: bool


class Embedder(Protocol):
    async def embed(self, model_id: str, texts: list[str]) -> list[list[float]]: ...


_WORD = re.compile(r"[a-z0-9]+")


def _normalise(v: list[float]) -> list[float]:
    n = math.sqrt(sum(x * x for x in v)) or 1.0
    return [x / n for x in v]


class MockEmbedder:
    def __init__(self, dims: int = 256) -> None:
        self.dims = dims

    async def embed(self, model_id: str, texts: list[str]) -> list[list[float]]:
        out = []
        for text in texts:
            v = [0.0] * self.dims
            for word in _WORD.findall(text.lower()):
                h = int.from_bytes(hashlib.blake2b(word.encode(), digest_size=8).digest(), "big")
                v[h % self.dims] += 1.0 if (h >> 32) & 1 else -1.0
            out.append(_normalise(v))
        return out


class OpenAIEmbedder:
    def __init__(self, api_key: str, timeout: float) -> None:
        self.api_key, self.timeout = api_key, timeout

    async def embed(self, model_id: str, texts: list[str]) -> list[list[float]]:
        try:
            async with httpx.AsyncClient(timeout=self.timeout) as c:
                r = await c.post(
                    "https://api.openai.com/v1/embeddings",
                    headers={"authorization": f"Bearer {self.api_key}"},
                    json={"model": model_id, "input": texts},
                )
        except httpx.HTTPError as exc:
            raise ProviderError("Embedding provider unreachable") from exc
        if r.status_code >= 400:
            raise ProviderError(f"Embedding provider returned HTTP {r.status_code}", r.status_code >= 429)
        data = sorted(r.json()["data"], key=lambda d: d["index"])
        return [[float(x) for x in d["embedding"]] for d in data]


class GeminiEmbedder:
    def __init__(self, api_key: str, timeout: float) -> None:
        self.api_key, self.timeout = api_key, timeout

    async def embed(self, model_id: str, texts: list[str]) -> list[list[float]]:
        url = f"https://generativelanguage.googleapis.com/v1beta/models/{model_id}:batchEmbedContents"
        body = {"requests": [{"model": f"models/{model_id}", "content": {"parts": [{"text": t}]}} for t in texts]}
        try:
            async with httpx.AsyncClient(timeout=self.timeout) as c:
                r = await c.post(url, headers={"x-goog-api-key": self.api_key}, json=body)
        except httpx.HTTPError as exc:
            raise ProviderError("Embedding provider unreachable") from exc
        if r.status_code >= 400:
            raise ProviderError(f"Embedding provider returned HTTP {r.status_code}", r.status_code >= 429)
        return [[float(x) for x in e["values"]] for e in r.json()["embeddings"]]
