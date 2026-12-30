"""Turn one provider call into a validated Action: one schema retry, then the safe default.

Every provider call (first attempt, schema retry, transport retry inside a provider) goes
through ``UsageTracker.check()`` first, so the budget caps hold everywhere.
"""

from __future__ import annotations

from collections.abc import Callable
from dataclasses import dataclass, replace
from typing import Any

from aiquarium.llm.base import LLMMessage, LLMRequest, LLMResponse
from aiquarium.llm.budget import UsageTracker
from aiquarium.llm.replay import request_hash
from aiquarium.presets import Preset
from aiquarium.world.actions import Action, ActionError, extract_json, validate_action
from aiquarium.world.model import WorldState

SAFE_DEFAULT_ACTION = "rest"  # the preset is required to define a 'rest' action of kind 'rest'


@dataclass
class ChosenAction:
    action: Action
    safe_default: bool
    attempts: int  # number of provider calls made (1, or 1 + schema_retries)


def with_retry_feedback(request: LLMRequest, bad_text: str, error: str) -> LLMRequest:
    """Copy of the request with the rejected reply and the validation error appended."""
    messages = list(request.messages)
    messages.append(LLMMessage("assistant", bad_text))
    messages.append(
        LLMMessage("user", f"Your reply was invalid: {error}. Reply again with a single JSON object and nothing else.")
    )
    return replace(request, messages=messages, meta=dict(request.meta))


def make_call_record(
    request: LLMRequest,
    response: LLMResponse,
    *,
    day: int,
    turn: int,
    villager_id: str | None,
    attempt: int,
    valid: bool,
    error: str | None,
) -> dict[str, Any]:
    """One ``llm.jsonl`` record for a single provider call."""
    return {
        "day": day,
        "turn": turn,
        "villager": villager_id,
        "purpose": request.purpose,
        "attempt": attempt,
        "request_hash": request_hash(request),
        "messages": [{"role": m.role, "content": m.content} for m in request.messages],
        "temperature": request.temperature,
        "max_tokens": request.max_tokens,
        "response": {
            "text": response.text,
            "prompt_tokens": response.prompt_tokens,
            "completion_tokens": response.completion_tokens,
            "model": response.model,
            "finish_reason": response.finish_reason,
            "latency_ms": response.latency_ms,
            "estimated": response.estimated,
        },
        "valid": valid,
        "error": error,
    }


def choose_action(
    provider: Any,
    request: LLMRequest,
    state: WorldState,
    preset: Preset,
    actor_id: str,
    usage: UsageTracker,
    *,
    day: int,
    turn: int,
    schema_retries: int = 1,
    on_call: Callable[[dict[str, Any]], None] | None = None,
    on_invalid: Callable[[int, str], None] | None = None,
) -> ChosenAction:
    """Ask the provider for an action; validate it; retry once on bad output; else ``rest``.

    ``on_call(record)`` receives every ``llm.jsonl`` record (valid or not).
    ``on_invalid(attempt, error)`` is called for every rejected reply.
    Raises ``BudgetExceeded`` (from ``usage.check()``) before a call that would exceed the caps.
    """
    current = request
    for attempt in range(0, schema_retries + 1):
        usage.check()
        response: LLMResponse = provider.complete(current)
        usage.add(response, purpose=current.purpose, attempt=attempt)
        try:
            obj = extract_json(response.text)
            action = validate_action(obj, state, preset, actor_id)
        except (ActionError, ValueError) as exc:
            error = str(exc)
            record = make_call_record(
                current, response, day=day, turn=turn, villager_id=actor_id, attempt=attempt, valid=False, error=error
            )
            if on_call is not None:
                on_call(record)
            if on_invalid is not None:
                on_invalid(attempt, error)
            if attempt < schema_retries:
                usage.retries_schema += 1
                current = with_retry_feedback(current, response.text, error)
                continue
            usage.safe_defaults += 1
            return ChosenAction(Action(SAFE_DEFAULT_ACTION, {}, None), True, attempt + 1)
        record = make_call_record(
            current, response, day=day, turn=turn, villager_id=actor_id, attempt=attempt, valid=True, error=None
        )
        if on_call is not None:
            on_call(record)
        return ChosenAction(action, False, attempt + 1)
    raise AssertionError("unreachable")  # pragma: no cover
