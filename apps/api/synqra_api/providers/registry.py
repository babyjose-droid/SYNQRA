"""Model registry loaded from config/models.yaml (ADR 0002)."""

from dataclasses import dataclass
from functools import lru_cache
from pathlib import Path
from typing import Any

import yaml

from ..config import Settings, get_settings
from .anthropic import AnthropicProvider
from .base import ModelProvider
from .embeddings import Embedder, EmbeddingSpec, GeminiEmbedder, MockEmbedder, OpenAIEmbedder
from .gemini import GeminiProvider
from .mock import MockProvider
from .openai import OpenAIProvider


@dataclass(frozen=True)
class ModelSpec:
    id: str
    provider: str
    display_name: str
    enabled: bool
    context_tokens: int
    price_input: int  # credits per 1K input tokens
    price_output: int  # credits per 1K output tokens
    cost_index: float
    latency_index: float
    reliability: float
    fit: float
    quality: dict[str, float]


@dataclass(frozen=True)
class RoutingConfig:
    weights: dict[str, float]
    min_quality: dict[str, float]


class Registry:
    def __init__(
        self,
        models: list[ModelSpec],
        routing: RoutingConfig,
        providers: dict[str, ModelProvider],
        embedding_models: list[EmbeddingSpec] | None = None,
        embedders: dict[str, Embedder] | None = None,
        default_embedding: str = "mock-embed",
        only_providers: set[str] | None = None,
    ):
        self.models = models
        self.routing = routing
        self.providers = providers
        self.embedding_models = embedding_models or []
        self.embedders = embedders or {"mock": MockEmbedder()}
        self.default_embedding = default_embedding
        self.only_providers = only_providers

    def embedding(self, model_id: str | None = None) -> EmbeddingSpec:
        """The requested (or default) embedding model, if enabled and its provider is configured."""
        wanted = model_id or self.default_embedding
        for e in self.embedding_models:
            if e.id == wanted and e.enabled and e.provider in self.embedders:
                return e
        raise LookupError(f"embedding model {wanted!r} is not available")

    def embedder_for(self, spec: EmbeddingSpec) -> Embedder:
        return self.embedders[spec.provider]

    def available(self) -> list[ModelSpec]:
        """Enabled models whose provider is configured (has a key, or is the mock), limited to MODEL_PROVIDERS."""
        return [
            m
            for m in self.models
            if m.enabled
            and m.provider in self.providers
            and (self.only_providers is None or m.provider in self.only_providers)
        ]

    def get(self, model_id: str) -> ModelSpec | None:
        return next((m for m in self.available() if m.id == model_id), None)

    def provider_for(self, spec: ModelSpec) -> ModelProvider:
        return self.providers[spec.provider]


def load_registry(path: Path, settings: Settings, providers: dict[str, ModelProvider] | None = None) -> Registry:
    raw: dict[str, Any] = yaml.safe_load(path.read_text())
    models = [
        ModelSpec(
            id=str(m["id"]),
            provider=str(m["provider"]),
            display_name=str(m["display_name"]),
            enabled=bool(m.get("enabled", False)),
            context_tokens=int(m["context_tokens"]),
            price_input=int(m["price"]["input"]),
            price_output=int(m["price"]["output"]),
            cost_index=float(m["cost_index"]),
            latency_index=float(m["latency_index"]),
            reliability=float(m["reliability"]),
            fit=float(m["fit"]),
            quality={k: float(v) for k, v in m["quality"].items()},
        )
        for m in raw["models"]
    ]
    routing = RoutingConfig(
        weights={k: float(v) for k, v in raw["routing"]["weights"].items()},
        min_quality={k: float(v) for k, v in raw["routing"]["min_quality"].items()},
    )
    if providers is None:
        providers = {"mock": MockProvider(delay_seconds=0.0 if settings.environment == "test" else 0.02)}
        t = settings.provider_timeout_seconds
        if settings.anthropic_api_key:
            providers["anthropic"] = AnthropicProvider(settings.anthropic_api_key, t)
        if settings.openai_api_key:
            providers["openai"] = OpenAIProvider(settings.openai_api_key, t)
        if settings.gemini_api_key:
            providers["gemini"] = GeminiProvider(settings.gemini_api_key, t)
    emb_raw = raw.get("embeddings", {"default": "mock-embed", "models": []})
    embedding_models = [
        EmbeddingSpec(
            id=str(e["id"]),
            provider=str(e["provider"]),
            dims=int(e["dims"]),
            price=int(e["price"]),
            enabled=bool(e.get("enabled", False)),
        )
        for e in emb_raw["models"]
    ]
    embedders: dict[str, Embedder] = {"mock": MockEmbedder()}
    if settings.openai_api_key:
        embedders["openai"] = OpenAIEmbedder(settings.openai_api_key, settings.provider_timeout_seconds)
    if settings.gemini_api_key:
        embedders["gemini"] = GeminiEmbedder(settings.gemini_api_key, settings.provider_timeout_seconds)
    only = {p.strip() for p in settings.model_providers.split(",") if p.strip()} or None
    if only and not any(p in providers for p in only):
        raise RuntimeError(f"MODEL_PROVIDERS={settings.model_providers!r} but none of them has an API key configured")
    return Registry(models, routing, providers, embedding_models, embedders, str(emb_raw["default"]), only)


@lru_cache
def get_registry() -> Registry:
    s = get_settings()
    return load_registry(s.model_registry_path, s)
