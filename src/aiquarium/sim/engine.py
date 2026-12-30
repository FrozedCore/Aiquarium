"""The simulation engine: day/turn loop, budgeted model calls, event emission, run artifacts."""

from __future__ import annotations

import platform
from dataclasses import dataclass, field
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

from aiquarium import __version__
from aiquarium.agents.prompt import PROMPT_VERSION, build_action_request
from aiquarium.config import BudgetConfig, LLMConfig
from aiquarium.llm.base import LLMProvider, ProviderError
from aiquarium.llm.budget import BudgetExceeded, UsageTracker, tracker_for_run
from aiquarium.llm.parsing import choose_action
from aiquarium.presets import Preset, preset_to_dict
from aiquarium.rng import derive_rng
from aiquarium.sim import runlog
from aiquarium.sim.events import Event, new_event
from aiquarium.world.actions import apply_action
from aiquarium.world.model import WorldState
from aiquarium.world.population import create_world
from aiquarium.world.rules import evaluate_outcome, night_resolution


@dataclass
class RunResult:
    run_id: str
    run_dir: Path | None
    reason: str  # completed | collapse | budget | error
    outcome: str  # label from the preset's ending rules (fallback label when not matched)
    days_completed: int
    alive: list[str]
    dead: list[str]
    left: list[str]
    store: dict[str, int]
    tools: int
    usage: dict[str, Any]
    state: WorldState | None = field(default=None, repr=False)
    error: str | None = None


class Engine:
    """Runs one simulation from a preset. Deterministic for a given (preset, seed, provider)."""

    def __init__(
        self,
        preset: Preset,
        llm: LLMConfig,
        budget: BudgetConfig,
        provider: LLMProvider,
        *,
        seed: int | None = None,
        runs_dir: str | Path = "runs",
        ui: Any | None = None,
        write_log: bool = True,
        chronicler: Any | None = None,
    ) -> None:
        self.preset = preset
        self.llm = llm
        self.budget_cfg = budget
        self.provider = provider
        self.seed = preset.run.seed if seed is None else seed
        self.runs_dir = Path(runs_dir)
        self.ui = ui
        self.write_log = write_log
        # Observer only (D-029): the engine hands it every event and gets daily summary text back.
        self.chronicler = chronicler
        self.usage: UsageTracker = tracker_for_run(budget, preset.population.count, len(preset.run.turns), preset.run.days)
        self.model_name = getattr(provider, "model_name", llm.model)
        self._llm_seq = 0
        self._days_completed = 0
        self._run_log: runlog.RunLog | None = None
        self._run_dir: Path | None = None
        self._run_id: str | None = None

    # ------------------------------------------------------------------ public

    def run(self) -> RunResult:
        preset = self.preset
        state = create_world(preset, self.seed)
        now = datetime.now(timezone.utc)

        if self.write_log:
            self._run_id = runlog.make_run_id(self.seed, self.provider.name, self.runs_dir, now=now)
            self._run_dir = self.runs_dir / self._run_id
            meta = {
                "run_id": self._run_id,
                "started_at": now.isoformat(timespec="seconds"),
                "seed": self.seed,
                "code_version": __version__,
                "prompt_version": PROMPT_VERSION,
                "python": platform.python_version(),
                "provider": self.provider.name,
                "model": self.model_name,
                "preset_name": preset.name,
                "preset": preset_to_dict(preset),
                "llm": {
                    "temperature": self.llm.temperature,
                    "max_tokens": self.llm.max_tokens,
                    "schema_retries": self.llm.schema_retries,
                    "awareness": self.llm.awareness,  # D-028: lets same-seed runs be compared
                },
                "budget": {
                    "max_requests": self.usage.max_requests,
                    "max_total_tokens": self.usage.max_total_tokens,
                },
                "chronicler": {
                    "enabled": self.chronicler is not None,
                    "language": getattr(self.chronicler, "language", None),
                },
            }
            self._run_log = runlog.RunLog(self._run_dir, meta)
        else:
            self._run_id = f"in-memory-{self.seed}-{self.provider.name}"

        self._emit(new_event(state, 0, -1, "run_started", seed=self.seed, preset=preset.name))
        self._emit(
            new_event(
                state,
                0,
                -1,
                "world_created",
                villagers=[
                    {"id": v.id, "name": v.name, "professions": list(v.professions), "skills": dict(v.skills)}
                    for v in state.villagers
                ],
                store=dict(state.village.store),
                tools=list(state.village.tools),
            )
        )

        try:
            reason = self._loop(state)
            error: str | None = None
        except BudgetExceeded as exc:
            error = str(exc)
            self.usage.exhausted = True
            reason = "budget"
        except ProviderError as exc:
            error = str(exc)
            reason = "error"
        except Exception:
            # Unexpected failure (including ReplayMismatch): close artifacts, then re-raise.
            self._finish(state, "error", "internal error")
            if self._run_log is not None:
                self._run_log.close()
            raise

        result = self._finish(state, reason, error)
        if self._run_log is not None:
            self._run_log.close()
        return result

    # ------------------------------------------------------------------ loop

    def _loop(self, state: WorldState) -> str:
        preset = self.preset
        turns = preset.run.turns
        for day in range(1, preset.run.days + 1):
            state.day = day
            self._emit(new_event(state, day, -1, "day_started", day=day))
            for turn in range(len(turns)):
                state.turn = turn
                self._emit(new_event(state, day, turn, "turn_started", day=day, name=turns[turn]))
                order = [v.id for v in state.living()]
                derive_rng(self.seed, "turn-order", day, turn).shuffle(order)
                for villager_id in order:
                    for event in self._act(state, villager_id, day, turn):
                        self._emit(event)
                if not state.living():
                    self._finalize_day(day)
                    return "collapse"
            state.turn = -1
            for event in night_resolution(state, preset, day):
                self._emit(event)
            self._emit(
                new_event(
                    state,
                    day,
                    -1,
                    "day_ended",
                    day=day,
                    alive=[v.id for v in state.living()],
                    store=dict(state.village.store),
                    tools=len(state.village.tools),
                )
            )
            self._days_completed = day
            self._finalize_day(day)
            if not state.living():
                return "collapse"
        return "completed"

    def _act(self, state: WorldState, villager_id: str, day: int, turn: int) -> list[Event]:
        preset = self.preset
        villager = state.villager(villager_id)
        request = build_action_request(
            state,
            villager,
            preset,
            day,
            turn,
            max_tokens=self.llm.max_tokens,
            temperature=self.llm.temperature,
            awareness=self.llm.awareness,
        )
        events: list[Event] = []

        def on_call(record: dict[str, Any]) -> None:
            seq = self._llm_seq
            self._llm_seq += 1
            if self._run_log is not None:
                self._run_log.llm({"seq": seq, **record})

        def on_invalid(attempt: int, error: str) -> None:
            events.append(
                new_event(
                    state,
                    day,
                    turn,
                    "action_invalid",
                    actor=villager_id,
                    villager=villager_id,
                    name=villager.name,
                    attempt=attempt,
                    error=error,
                )
            )

        chosen = choose_action(
            self.provider,
            request,
            state,
            preset,
            villager_id,
            self.usage,
            day=day,
            turn=turn,
            schema_retries=self.llm.schema_retries,
            on_call=on_call,
            on_invalid=on_invalid,
        )
        if chosen.safe_default:
            events.append(new_event(state, day, turn, "safe_default", actor=villager_id, villager=villager_id, name=villager.name))
        events.extend(apply_action(state, villager_id, chosen.action, preset, day, turn, self.seed))
        return events

    # ------------------------------------------------------------------ finish

    def _finish(self, state: WorldState, reason: str, error: str | None) -> RunResult:
        outcome = evaluate_outcome(state, self.preset)
        report = self.usage.report(self.provider.name, self.model_name)
        if self._run_log is not None:
            self._run_log.write_usage(report)
        alive = [v.id for v in state.living()]
        dead = [v.id for v in state.villagers if not v.alive]
        left = [v.id for v in state.villagers if v.left]
        self._emit(
            new_event(
                state,
                state.day,
                -1,
                "run_ended",
                reason=reason,
                outcome=outcome,
                days_completed=self._days_completed,
                alive=alive,
                dead=dead,
                left=left,
                store=dict(state.village.store),
                tools=len(state.village.tools),
                error=error,
            )
        )
        state.ended = True
        return RunResult(
            run_id=self._run_id or "",
            run_dir=self._run_dir,
            reason=reason,
            outcome=outcome,
            days_completed=self._days_completed,
            alive=alive,
            dead=dead,
            left=left,
            store=dict(state.village.store),
            tools=len(state.village.tools),
            usage=report,
            state=state,
            error=error,
        )

    def _finalize_day(self, day: int) -> None:
        """Ask the chronicler for the day's summary; save it and show it (observer only)."""
        if self.chronicler is None:
            return
        summary = self.chronicler.end_day(day)
        if not summary:
            return
        if self._run_dir is not None:
            path = self._run_dir / "summaries" / f"day_{day:02d}.md"
            path.parent.mkdir(parents=True, exist_ok=True)
            with open(path, "w", encoding="utf-8", newline="\n") as fh:
                fh.write(summary if summary.endswith("\n") else summary + "\n")
        if self.ui is not None and hasattr(self.ui, "day_summary"):
            self.ui.day_summary(summary)

    def _emit(self, event: Event) -> None:
        if self._run_log is not None:
            self._run_log.event(event)
        if self.chronicler is not None:
            self.chronicler.observe(event.to_dict())
        if self.ui is not None:
            self.ui.handle(event)
