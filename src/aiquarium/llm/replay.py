"""ReplayProvider: serve recorded responses from llm.jsonl and verify each request (D-011)."""

from __future__ import annotations

import hashlib
import json
from typing import Any

from aiquarium.llm.base import LLMRequest, LLMResponse


class ReplayMismatch(RuntimeError):
    """Raised when a replayed request differs from the recorded one, or records run out."""


def _hash_parts(messages: list[list[str]], max_tokens: Any, temperature: Any) -> str:
    payload = {"messages": messages, "max_tokens": max_tokens, "temperature": temperature}
    blob = json.dumps(payload, sort_keys=True, ensure_ascii=False, separators=(",", ":"))
    return hashlib.sha256(blob.encode("utf-8")).hexdigest()


def request_hash(request: LLMRequest) -> str:
    """SHA-256 over the parts of a request that reach the model (messages, max_tokens, temperature)."""
    return _hash_parts([[m.role, m.content] for m in request.messages], request.max_tokens, request.temperature)


def record_hash(record: dict[str, Any]) -> str:
    """Recompute the hash from the stored fields of an llm.jsonl record (integrity check)."""
    messages = [[m["role"], m["content"]] for m in record.get("messages", [])]
    return _hash_parts(messages, record.get("max_tokens"), record.get("temperature"))


class ReplayProvider:
    name = "replay"

    def __init__(self, records: list[dict[str, Any]], model_name: str = "replay") -> None:
        self.model_name = model_name
        self._records = list(records)
        self._next = 0
        # Integrity: the stored messages of every record must match its request_hash.
        for i, record in enumerate(self._records):
            stored = record.get("request_hash")
            if not stored:
                raise ReplayMismatch(f"recording is incomplete: record #{i} has no request_hash")
            if "messages" in record and record_hash(record) != stored:
                raise ReplayMismatch(
                    f"recording is inconsistent: stored messages of record #{i} do not match its request_hash"
                )

    @property
    def remaining(self) -> int:
        return len(self._records) - self._next

    def complete(self, request: LLMRequest) -> LLMResponse:
        if self._next >= len(self._records):
            raise ReplayMismatch(
                f"replay ran out of recorded responses after {self._next} calls "
                f"(next: {request.purpose} for {request.villager_id})"
            )
        record = self._records[self._next]
        expected = record.get("request_hash")
        actual = request_hash(request)
        if expected != actual:
            raise ReplayMismatch(
                f"request #{self._next} differs from the recording (day {record.get('day')}, turn {record.get('turn')}, "
                f"villager {record.get('villager')}): recorded hash {str(expected)[:12]} != current {actual[:12]}"
            )
        self._next += 1
        r = record["response"]
        return LLMResponse(
            text=r["text"],
            prompt_tokens=int(r.get("prompt_tokens", 0)),
            completion_tokens=int(r.get("completion_tokens", 0)),
            model=str(r.get("model", "")),
            finish_reason=r.get("finish_reason"),
            latency_ms=int(r.get("latency_ms", 0)),
            estimated=bool(r.get("estimated", False)),
        )
