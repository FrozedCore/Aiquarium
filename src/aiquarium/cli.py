"""Command-line interface for Aiquarium: run, replay, presets."""

from __future__ import annotations

import argparse
import sys
from collections.abc import Sequence
from dataclasses import replace

from aiquarium import __version__
from aiquarium.chronicler import Chronicler, compute_day_facts, render_day_summary
from aiquarium.config import ConfigError, load_config
from aiquarium.llm.mock import MockProvider
from aiquarium.presets import (
    MAX_POPULATION,
    MIN_POPULATION,
    PresetError,
    list_presets,
    load_preset,
    validate_preset,
)
from aiquarium.setup_wizard import custom_setup
from aiquarium.sim import runlog
from aiquarium.sim.engine import Engine, RunResult
from aiquarium.sim.replay import replay_run
from aiquarium.ui.terminal import TerminalUI, format_usage_report, print_safe

DESCRIPTION = "Aiquarium - AI Village: an LLM-driven medieval village survival simulation."


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(prog="aiquarium", description=DESCRIPTION)
    parser.add_argument("--version", action="version", version=f"aiquarium {__version__}")
    sub = parser.add_subparsers(dest="command", metavar="command")

    run_p = sub.add_parser("run", help="run a simulation")
    run_p.add_argument("--preset", help="preset name (presets/<name>.toml) or path; default: config.toml [run].preset")
    run_p.add_argument("--provider", choices=("mock", "evren"), help="model provider; default: config.toml [llm].provider")
    run_p.add_argument(
        "--awareness",
        choices=("unaware", "aware"),
        help="prompt framing: in-world (unaware, default) or told it is a simulation (aware); recorded in the run log (D-028)",
    )
    run_p.add_argument("--seed", type=int, help="override the preset seed")
    run_p.add_argument("--days", type=int, help="override the preset run length")
    run_p.add_argument("--population", type=int, help=f"override the preset population ({MIN_POPULATION}-{MAX_POPULATION})")
    run_p.add_argument("--custom", action="store_true", help="interactive custom setup before the run")
    run_p.add_argument("--quiet", action="store_true", help="print only day summaries, deaths, departures and the final report")
    run_p.add_argument("--no-chronicler", action="store_true", help="do not write or show the daily chronicle summary (D-029)")
    run_p.add_argument("--language", choices=("tr", "en"), help="summary language; default: config.toml [chronicler].language (tr)")
    run_p.add_argument("--config", help="path to config.toml (default: ./config.toml if present)")

    replay_p = sub.add_parser("replay", help="replay a recorded run offline and verify it reproduces the events")
    replay_p.add_argument("run", help="run id (looked up in --runs-dir) or path to a run directory")
    replay_p.add_argument("--runs-dir", default="runs", help="where to look up run ids (default: runs)")
    replay_p.add_argument("--quiet", action="store_true", help="print only the verdict")

    sum_p = sub.add_parser("summarize", help="build and print the daily chronicle for a saved run (code-built facts, no API calls)")
    sum_p.add_argument("run", help="run id (looked up in --runs-dir) or path to a run directory")
    sum_p.add_argument("--runs-dir", default="runs", help="where to look up run ids (default: runs)")
    sum_p.add_argument("--language", choices=("tr", "en"), help="summary language; default: config.toml [chronicler].language (tr)")
    sum_p.add_argument("--no-write", action="store_true", help="print only; do not write summaries/day_NN.md into the run directory")

    sub.add_parser("presets", help="list the available presets")
    return parser


# --------------------------------------------------------------------------- commands


def cmd_presets(_args: argparse.Namespace) -> int:
    presets = list_presets()
    if not presets:
        print("No presets found (looked in ./presets and the repository presets/).")
        return 1
    print(f"{'name':12s} {'pop':>3s} {'days':>4s} {'turns':>5s}  {'death':5s} {'crisis':6s}  description")
    for p in presets:
        print(
            f"{p.name:12s} {p.population.count:3d} {p.run.days:4d} {len(p.run.turns):5d}  "
            f"{'on' if p.difficulty.death_enabled else 'off':5s} {p.difficulty.crisis_chance_per_day:6.2f}  {p.description}"
        )
    return 0


def _result_text(result: RunResult, preset) -> str:
    lines = [
        "",
        f"Result: {result.reason} | outcome: {result.outcome} | days completed: {result.days_completed}/{preset.run.days} | "
        f"alive: {len(result.alive)}/{preset.population.count} | dead: {len(result.dead)} | left: {len(result.left)}",
        f"Store: {', '.join(f'{name} {amount}' for name, amount in result.store.items())} | tools: {result.tools}",
    ]
    if result.error:
        lines.append(f"Stopped because: {result.error}")
    return "\n".join(lines)


def cmd_run(args: argparse.Namespace) -> int:
    cfg = load_config(args.config)
    if args.awareness is not None:
        cfg = replace(cfg, llm=replace(cfg.llm, awareness=args.awareness))
    provider_name = args.provider or cfg.llm.provider
    if provider_name == "evren":
        print("error: the EVREN provider arrives in M2. Use --provider mock for now.", file=sys.stderr)
        return 2
    if args.days is not None and args.days < 1:
        print("error: --days must be >= 1", file=sys.stderr)
        return 2
    if args.population is not None and not (MIN_POPULATION <= args.population <= MAX_POPULATION):
        print(f"error: --population must be within {MIN_POPULATION}..{MAX_POPULATION}", file=sys.stderr)
        return 2

    preset = load_preset(args.preset or cfg.preset)
    if args.custom:
        try:
            preset, saved = custom_setup(preset)
        except EOFError:
            print("\nCustom setup cancelled (input ended).", file=sys.stderr)
            return 2
        if saved is not None:
            print(f"Saved preset: {saved}")
    if args.seed is not None:
        preset = replace(preset, run=replace(preset.run, seed=args.seed))
    if args.days is not None:
        preset = replace(preset, run=replace(preset.run, days=args.days))
    if args.population is not None:
        preset = replace(preset, population=replace(preset.population, count=args.population))
    preset = validate_preset(preset)

    language = args.language or cfg.chronicler.language
    chronicler_on = cfg.chronicler.enabled and not args.no_chronicler
    chronicler = Chronicler(language=language) if chronicler_on else None

    provider = MockProvider()
    print(
        f"Aiquarium run | preset {preset.name} | seed {preset.run.seed} | provider mock ({provider.model_name}) | "
        f"{preset.population.count} villagers, {preset.run.days} days, {len(preset.run.turns)} turns/day | "
        f"awareness {cfg.llm.awareness} | chronicler {language if chronicler_on else 'off'}"
    )
    ui = TerminalUI(quiet=args.quiet)
    engine = Engine(
        preset, cfg.llm, cfg.budget, provider, seed=preset.run.seed, runs_dir=cfg.runs_dir, ui=ui, chronicler=chronicler
    )
    result = engine.run()
    print(_result_text(result, preset))
    print(format_usage_report(result.usage))
    if result.run_dir is not None:
        print(f"Run log: {result.run_dir}")
        print(f"Replay:  python -m aiquarium replay {result.run_id}")
    return 0 if result.reason in ("completed", "collapse") else 1


def cmd_summarize(args: argparse.Namespace) -> int:
    run_dir = runlog.resolve_run_dir(args.run, args.runs_dir)
    language = args.language or load_config(None).chronicler.language
    events = runlog.read_jsonl(run_dir / "events.jsonl")
    days = compute_day_facts(events)
    if not days:
        print("no day events found in this run")
        return 1
    print_safe(sys.stdout, f"Chronicle for {run_dir.name}: {len(days)} day(s), language {language}")
    for facts in days:
        text = render_day_summary(facts, language)
        if not args.no_write:
            path = run_dir / "summaries" / f"day_{facts.day:02d}.md"
            path.parent.mkdir(parents=True, exist_ok=True)
            with open(path, "w", encoding="utf-8", newline="\n") as fh:
                fh.write(text)
        print_safe(sys.stdout, "")
        print_safe(sys.stdout, text.rstrip("\n"))
    return 0


def cmd_replay(args: argparse.Namespace) -> int:
    run_dir = runlog.resolve_run_dir(args.run, args.runs_dir)
    ui = None if args.quiet else TerminalUI(quiet=False)
    rr = replay_run(run_dir, ui=ui)
    print(rr.message)
    if rr.ok and rr.result is not None:
        print(f"Replayed result: {rr.result.reason} | outcome: {rr.result.outcome} | days completed: {rr.result.days_completed}")
    return 0 if rr.ok else 1


def main(argv: Sequence[str] | None = None) -> int:
    parser = build_parser()
    args = parser.parse_args(argv)
    if not args.command:
        parser.print_help()
        return 0
    try:
        if args.command == "run":
            return cmd_run(args)
        if args.command == "replay":
            return cmd_replay(args)
        if args.command == "summarize":
            return cmd_summarize(args)
        if args.command == "presets":
            return cmd_presets(args)
    except (ConfigError, PresetError, FileNotFoundError) as exc:
        print(f"error: {exc}", file=sys.stderr)
        return 2
    parser.error(f"unknown command: {args.command}")
    return 2
