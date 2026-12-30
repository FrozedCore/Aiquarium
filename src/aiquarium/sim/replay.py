"""Replay a recorded run offline and verify it reproduces the recorded events (D-011)."""

from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path
from typing import Any

from aiquarium.config import BudgetConfig, LLMConfig
from aiquarium.llm.replay import ReplayMismatch, ReplayProvider
from aiquarium.presets import preset_from_dict
from aiquarium.sim import runlog
from aiquarium.sim.engine import Engine, RunResult


@dataclass
class ReplayResult:
    ok: bool
    events_checked: int
    message: str
    result: RunResult | None = None


class _Fanout:
    """Sends every event to several handlers (a collector, plus an optional UI)."""

    def __init__(self, *handlers: Any) -> None:
        self.handlers = handlers

    def handle(self, event: Any) -> None:
        for handler in self.handlers:
            handler.handle(event)


class _Collector:
    def __init__(self) -> None:
        self.events: list[dict[str, Any]] = []

    def handle(self, event: Any) -> None:
        self.events.append(event.to_dict())


def replay_run(run_dir: str | Path, ui: Any | None = None) -> ReplayResult:
    """Re-run the recorded simulation with ReplayProvider and compare every event.

    Uses the preset, seed and LLM settings stored in ``meta.json``; the current preset files
    are not consulted. No network access, no API calls, no new run directory.
    """
    loaded = runlog.load_run(run_dir)
    meta = loaded.meta
    try:
        preset = preset_from_dict(meta["preset"])
    except Exception as exc:  # noqa: BLE001 - report any recorded-preset problem as a failed replay
        return ReplayResult(False, 0, f"recorded preset is invalid: {exc}")

    llm_meta = meta.get("llm", {})
    llm = LLMConfig(
        provider="replay",
        model=str(meta.get("model", "")),
        temperature=float(llm_meta.get("temperature", 0.7)),
        max_tokens=int(llm_meta.get("max_tokens", 300)),
        schema_retries=int(llm_meta.get("schema_retries", 1)),
        awareness=str(llm_meta.get("awareness", "unaware")),  # D-028: replay with the recorded framing
    )
    try:
        provider = ReplayProvider(loaded.llm_records, model_name=str(meta.get("model", "")))
    except ReplayMismatch as exc:
        return ReplayResult(False, 0, f"REPLAY MISMATCH: {exc}")
    collector = _Collector()
    sink = _Fanout(collector, ui) if ui is not None else collector

    # Enforce the recorded budget caps so a run that stopped on its budget stops at the same point.
    budget_meta = meta.get("budget") or {}
    budget = BudgetConfig(
        max_requests=budget_meta.get("max_requests"),
        max_total_tokens=budget_meta.get("max_total_tokens"),
    )
    engine = Engine(preset, llm, budget, provider, seed=int(meta["seed"]), ui=sink, write_log=False)

    try:
        result = engine.run()
    except ReplayMismatch as exc:
        return ReplayResult(False, len(collector.events), f"REPLAY MISMATCH: {exc}")

    replayed = collector.events
    recorded = loaded.events
    common = min(len(replayed), len(recorded))
    for i in range(common):
        if replayed[i] != recorded[i]:
            return ReplayResult(
                False,
                i,
                f"REPLAY MISMATCH at event #{i}:\n  recorded: {recorded[i]}\n  replayed: {replayed[i]}",
                result,
            )
    if len(replayed) != len(recorded):
        return ReplayResult(
            False, common, f"REPLAY MISMATCH: recorded {len(recorded)} events, replay produced {len(replayed)}", result
        )
    if provider.remaining != 0:
        return ReplayResult(
            False, common, f"REPLAY MISMATCH: {provider.remaining} recorded response(s) were never requested", result
        )
    return ReplayResult(
        True,
        common,
        f"REPLAY OK ({common} events, {len(loaded.llm_records)} recorded calls, no API calls)",
        result,
    )
