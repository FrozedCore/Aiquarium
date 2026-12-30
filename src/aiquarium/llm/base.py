"""Provider interface shared by the mock, EVREN and replay providers."""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any, Protocol, runtime_checkable


@dataclass(frozen=True)
class LLMMessage:
    role: str  # "system" | "user" | "assistant"
    content: str


@dataclass
class LLMRequest:
    messages: list[LLMMessage]
    max_tokens: int = 300
    temperature: float = 0.7
    purpose: str = "action"  # "action" | "memory_summary" (M3)
    villager_id: str | None = None
    meta: dict[str, Any] = field(default_factory=dict)  # NOT sent to the API: policy view, logging context


@dataclass
class LLMResponse:
    text: str
    prompt_tokens: int = 0
    completion_tokens: int = 0
    model: str = ""
    finish_reason: str | None = "stop"
    latency_ms: int = 0
    estimated: bool = False  # True when token counts are estimates (mock provider)


class ProviderError(RuntimeError):
    """Raised by a provider when no usable response could be obtained (transport, auth, quota)."""


@runtime_checkable
class LLMProvider(Protocol):
    name: str
    model_name: str

    def complete(self, request: LLMRequest) -> LLMResponse: ...
