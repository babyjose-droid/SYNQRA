"""Model registry loaded from config/models.yaml (ADR 0002)."""

from dataclasses import dataclass
from functools import lru_cache
from pathlib import Path
from typing import Any

import yaml

from ..config import Settings, get_settings
from .anthropic import AnthropicProvider
from .base import ModelProvider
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
    def __init__(self, models: list[ModelSpec], routing: RoutingConfig, providers: dict[str, ModelProvider]):
        self.models = models
        self.routing = routing
        self.providers = providers

    def available(self) -> list[ModelSpec]:
        """Enabled models whose provider is configured (has a key, or is the mock)."""
        return [m for m in self.models if m.enabled and m.provider in self.providers]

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
    return Registry(models, routing, providers)


@lru_cache
def get_registry() -> Registry:
    s = get_settings()
    return load_registry(s.model_registry_path, s)
