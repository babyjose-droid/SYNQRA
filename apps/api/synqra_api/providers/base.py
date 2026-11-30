"""Provider-neutral interface (ADR 0002). Public API types never leak provider formats."""

from collections.abc import AsyncIterator
from dataclasses import dataclass, field
from typing import Literal, Protocol


@dataclass(frozen=True)
class ChatMessage:
    role: Literal["user", "assistant"]
    content: str


@dataclass(frozen=True)
class GenerateRequest:
    model_id: str
    messages: list[ChatMessage]
    system: str | None = None
    max_tokens: int = 1024


@dataclass(frozen=True)
class Usage:
    input_tokens: int
    output_tokens: int


@dataclass(frozen=True)
class StreamChunk:
    """Either a text delta or the final usage report."""

    text: str = ""
    usage: Usage | None = None


@dataclass
class ProviderError(Exception):
    message: str
    retryable: bool = True
    status: int | None = None
    extra: dict[str, str] = field(default_factory=dict)

    def __str__(self) -> str:
        return self.message


class ModelProvider(Protocol):
    name: str

    def stream(self, request: GenerateRequest) -> AsyncIterator[StreamChunk]: ...


def estimate_tokens(text: str) -> int:
    """Rough token estimate (≈4 chars/token) used for pre-flight cost estimates only."""
    return max(1, (len(text) + 3) // 4)
