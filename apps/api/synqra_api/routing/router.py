"""Deterministic model router (ADR 0003): hard filters first, then a weighted score."""

import re
from dataclasses import dataclass
from typing import Literal

from ..providers.registry import ModelSpec, Registry
from . import health as provider_health

Intent = Literal["chat", "writing", "coding", "reasoning", "summarise", "research"]

_RULES: list[tuple[Intent, re.Pattern[str]]] = [
    ("coding", re.compile(r"\b(code|python|javascript|typescript|sql|bug|function|script|regex|api|stack ?trace)\b")),
    ("research", re.compile(r"\b(research|market|trends?|landscape|competitors?|sources?|citations?|latest)\b")),
    ("summarise", re.compile(r"\b(summari[sz]e|summary|tl;?dr|extract|key points)\b")),
    ("reasoning", re.compile(r"\b(plan|strategy|analy[sz]e|analysis|why|decide|pros|cons|evaluate|compare)\b")),
    ("writing", re.compile(r"\b(write|draft|email|blog|post|caption|letter|rewrite|proofread)\b")),
]

WHY: dict[str, str] = {
    "chat": "quick general answer at the lowest eligible cost",
    "writing": "long-form writing quality within budget",
    "coding": "strong code-task fit at its cost",
    "reasoning": "multi-step reasoning quality outweighs cost",
    "summarise": "long-context extraction at good cost",
    "research": "synthesis quality for research tasks",
}


def classify_intent(text: str) -> Intent:
    lowered = text.lower()
    for intent, pattern in _RULES:
        if pattern.search(lowered):
            return intent
    return "chat"


@dataclass(frozen=True)
class Candidate:
    model: ModelSpec
    score: float
    eligible: bool
    reason: str | None  # why it was filtered out


@dataclass(frozen=True)
class RouteDecision:
    intent: Intent
    primary: ModelSpec | None
    fallbacks: list[ModelSpec]
    candidates: list[Candidate]
    reason: str


def score(model: ModelSpec, intent: Intent, weights: dict[str, float]) -> float:
    q = model.quality.get(intent, 0.0)
    return (
        weights["quality"] * q
        + weights["fit"] * model.fit
        + weights["reliability"] * model.reliability
        - weights["cost"] * model.cost_index
        - weights["latency"] * model.latency_index
    )


def route(
    registry: Registry,
    text: str,
    *,
    context_tokens: int,
    allowed_providers: list[str] | None = None,
    preferred_model: str | None = None,
) -> RouteDecision:
    intent = classify_intent(text)
    min_q = registry.routing.min_quality.get(intent, 0.0)
    candidates: list[Candidate] = []
    for m in registry.available():
        reason = None
        if allowed_providers is not None and m.provider not in allowed_providers:
            reason = "provider not allowed by workspace policy"
        elif provider_health.is_open(m.provider):
            reason = "provider temporarily unavailable (recent errors)"
        elif m.context_tokens < context_tokens:
            reason = "context window too small"
        elif m.quality.get(intent, 0.0) < min_q and m.id != preferred_model:
            reason = f"below {min_q:.2f} quality bar for {intent}"
        candidates.append(Candidate(m, score(m, intent, registry.routing.weights), reason is None, reason))

    eligible = sorted((c for c in candidates if c.eligible), key=lambda c: c.score, reverse=True)
    if preferred_model:
        chosen = next((c for c in eligible if c.model.id == preferred_model), None)
        if chosen:
            rest = [c.model for c in eligible if c is not chosen]
            return RouteDecision(intent, chosen.model, rest, candidates, "chosen by you")
    if not eligible:
        return RouteDecision(intent, None, [], candidates, "no eligible model")
    return RouteDecision(intent, eligible[0].model, [c.model for c in eligible[1:]], candidates, WHY[intent])
