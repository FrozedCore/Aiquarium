#!/usr/bin/env python
"""Balance report for Aiquarium presets (mock villager only: no API calls, no run logs written).

Runs the mock villager across many seeds with everyone working and with each profession idle
in turn, and prints a table of outcomes and of how fast the village suffers.

    python scripts/balance_report.py
    python scripts/balance_report.py --preset default --seeds 20 --first-seed 42
    python scripts/balance_report.py --preset path/to/preset.toml --details

"Harm day": the first day a village visibly suffers - someone goes unfed at night, firewood
is short (cold), hunger or starvation damage is taken, a villager dies or leaves, tools or
food run out at day's end (with people alive), or the end-of-day health deficit
(sum of 100 - health over the living) reaches HEALTH_DEFICIT_HARM.
"""

from __future__ import annotations

import argparse
import sys
from collections import Counter
from dataclasses import replace
from pathlib import Path
from statistics import mean, median

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT / "src") not in sys.path:
    sys.path.insert(0, str(ROOT / "src"))

from aiquarium.chronicler import DayFacts, compute_day_facts  # noqa: E402
from aiquarium.config import BudgetConfig, LLMConfig  # noqa: E402
from aiquarium.llm.mock import MockProvider  # noqa: E402
from aiquarium.presets import Preset, load_preset  # noqa: E402
from aiquarium.sim.engine import Engine  # noqa: E402
from aiquarium.sim.engine import RunResult  # noqa: E402

HEALTH_DEFICIT_HARM = 30


class _Collector:
    def __init__(self) -> None:
        self.events: list[dict] = []

    def handle(self, event) -> None:
        self.events.append(event.to_dict())


def run_once(preset: Preset, seed: int, inactive: tuple[str, ...] = ()) -> tuple[RunResult, list[DayFacts]]:
    collector = _Collector()
    provider = MockProvider(inactive_professions=inactive)
    result = Engine(preset, LLMConfig(), BudgetConfig(), provider, seed=seed, write_log=False, ui=collector).run()
    return result, compute_day_facts(collector.events)


def harm_day(facts: list[DayFacts]) -> tuple[int | None, str | None]:
    """First day of visible suffering and what happened; (None, None) if the village never suffered."""
    for f in facts:
        if f.night and f.night["unfed"]:
            return f.day, "unfed"
        if f.night and (f.night.get("firewood") or {}).get("shortfall"):
            return f.day, "cold (firewood short)"
        if f.cold:
            return f.day, "cold"
        if f.starvation:
            return f.day, "hunger"
        if f.deaths:
            return f.day, "death"
        if f.departures:
            return f.day, "departure"
        if f.tools_end == 0:
            return f.day, "no tools"
        if f.alive_end and f.store_end.get("food", 0) == 0 and f.day >= 2:
            return f.day, "food empty"
        if sum(100 - h for h in f.health_end.values()) >= HEALTH_DEFICIT_HARM:
            return f.day, "health deficit"
    return None, None


def conditions(preset: Preset) -> list[tuple[str, tuple[str, ...]]]:
    return [("all working", ())] + [(f"{p} idle", (p,)) for p in preset.population.professions]


def build_report(preset: Preset, seeds: list[int]) -> list[dict]:
    rows = []
    for label, inactive in conditions(preset):
        runs = []
        for seed in seeds:
            result, facts = run_once(preset, seed, inactive)
            day, why = harm_day(facts)
            runs.append(
                {
                    "seed": seed,
                    "outcome": result.outcome,
                    "reason": result.reason,
                    "days": result.days_completed,
                    "alive": len(result.alive),
                    "dead": len(result.dead),
                    "left": len(result.left),
                    "food": result.store.get("food", 0),
                    "wood": result.store.get("wood", 0),
                    "tools": result.tools,
                    "harm_day": day,
                    "harm_why": why,
                }
            )
        rows.append({"label": label, "inactive": inactive, "runs": runs})
    return rows


def format_report(preset: Preset, rows: list[dict], seeds: list[int], details: bool) -> str:
    n = len(seeds)
    lines = [
        f"Preset: {preset.name} ({preset.population.count} villagers, {preset.run.days} days, "
        f"turns {len(preset.run.turns)}, sharing {preset.world.night.sharing}) | "
        f"seeds {seeds[0]}..{seeds[-1]} ({n}) | mock provider",
        f"Harm day = first day of visible suffering: unfed, cold (firewood short), hunger/starvation damage, "
        f"death, departure, no tools, food empty, or health deficit >= {HEALTH_DEFICIT_HARM}.",
        "",
        f"{'condition':17s} {'prosperous':>10s} {'survived':>8s} {'collapsed':>9s} {'alive':>6s} {'food':>5s} {'wood':>5s} "
        f"{'tools':>5s} {'harmed<=10d':>12s} {'median harm':>11s} {'max harm':>8s}",
    ]
    for row in rows:
        runs = row["runs"]
        outcomes = Counter(r["outcome"] for r in runs)
        harmed = [r["harm_day"] for r in runs if r["harm_day"] is not None]
        by10 = [h for h in harmed if h <= 10]
        med = f"{median(harmed):g}" if harmed else "-"
        mx = f"{max(harmed)}" if harmed else "-"
        lines.append(
            f"{row['label']:17s} {outcomes.get('prosperous', 0):>7d}/{n:<2d} {outcomes.get('survived', 0):>5d}/{n:<2d} "
            f"{outcomes.get('collapsed', 0):>6d}/{n:<2d} {mean(r['alive'] for r in runs):>6.1f} "
            f"{mean(r['food'] for r in runs):>5.0f} {mean(r['wood'] for r in runs):>5.0f} {mean(r['tools'] for r in runs):>5.1f} "
            f"{len(by10):>7d}/{n:<2d} {med:>11s} {mx:>8s}"
        )
        if details:
            lines.append("    " + " ".join(f"{r['seed']}:{r['harm_day'] if r['harm_day'] is not None else '-'}({r['harm_why'] or '-'})" for r in runs))
    return "\n".join(lines)


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Balance report: many seeds x (all working + each profession idle).")
    parser.add_argument("--preset", default="default", help="preset name or path (default: default)")
    parser.add_argument("--seeds", type=int, default=20, help="number of consecutive seeds (default 20)")
    parser.add_argument("--first-seed", type=int, default=42, help="first seed (default 42)")
    parser.add_argument("--days", type=int, default=None, help="override the preset run length")
    parser.add_argument("--details", action="store_true", help="also list every seed's harm day and reason")
    args = parser.parse_args(argv)

    preset = load_preset(args.preset)
    if args.days is not None:
        preset = replace(preset, run=replace(preset.run, days=args.days))
    seeds = list(range(args.first_seed, args.first_seed + args.seeds))
    rows = build_report(preset, seeds)
    print(format_report(preset, rows, seeds, args.details))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
