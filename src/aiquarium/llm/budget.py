"""Per-run budget safety caps and the usage report (D-023).

The caps are generous by default (``"auto"`` in config.toml scales with the run shape), so a
normal run never stops early; they exist only so that a runaway loop cannot burn credits forever.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any

from aiquarium.config import BudgetConfig, resolve_budget
from aiquarium.llm.base import LLMResponse


class BudgetExceeded(RuntimeError):
    """Raised before a request that would exceed the per-run request or token cap."""


@dataclass
class UsageTracker:
    max_requests: int
    max_total_tokens: int
    enforce: bool = True
    requests: int = 0
    retries_transport: int = 0
    retries_schema: int = 0
    safe_defaults: int = 0
    prompt_tokens: int = 0
    completion_tokens: int = 0
    by_purpose: dict[str, dict[str, int]] = field(default_factory=dict)
    exhausted: bool = False
    estimated: bool = False  # True if any response's token counts were estimates (mock provider)

    @property
    def total_tokens(self) -> int:
        return self.prompt_tokens + self.completion_tokens

    def check(self) -> None:
        """Call before every request (including retries). Raises BudgetExceeded at the cap."""
        if not self.enforce:
            return
        if self.requests + 1 > self.max_requests:
            self.exhausted = True
            raise BudgetExceeded(f"request cap reached ({self.max_requests} requests)")
        if self.total_tokens >= self.max_total_tokens:
            self.exhausted = True
            raise BudgetExceeded(f"token cap reached ({self.max_total_tokens} tokens)")

    def add(self, response: LLMResponse, purpose: str, attempt: int = 0) -> None:
        """Record one completed request (``attempt`` is the 0-based schema attempt)."""
        self.requests += 1
        self.prompt_tokens += response.prompt_tokens
        self.completion_tokens += response.completion_tokens
        self.estimated = self.estimated or bool(response.estimated)
        bucket = self.by_purpose.setdefault(purpose, {"requests": 0, "prompt_tokens": 0, "completion_tokens": 0})
        bucket["requests"] += 1
        bucket["prompt_tokens"] += response.prompt_tokens
        bucket["completion_tokens"] += response.completion_tokens

    def report(self, provider: str, model: str) -> dict[str, Any]:
        return {
            "provider": provider,
            "model": model,
            "requests": self.requests,
            "retries_transport": self.retries_transport,
            "retries_schema": self.retries_schema,
            "safe_defaults": self.safe_defaults,
            "prompt_tokens": self.prompt_tokens,
            "completion_tokens": self.completion_tokens,
            "total_tokens": self.total_tokens,
            "estimated": self.estimated,
            "by_purpose": {k: dict(v) for k, v in sorted(self.by_purpose.items())},
            "budget": {
                "max_requests": self.max_requests,
                "max_total_tokens": self.max_total_tokens,
                "exhausted": self.exhausted,
            },
        }


def tracker_for_run(budget: BudgetConfig, population: int, turns_per_day: int, days: int) -> UsageTracker:
    """Create a UsageTracker with the resolved caps for a run of this shape."""
    max_requests, max_tokens = resolve_budget(budget, population, turns_per_day, days)
    return UsageTracker(max_requests=max_requests, max_total_tokens=max_tokens)
