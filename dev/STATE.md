# State

**Updated:** 2026-12-30
**Phase:** M1 in progress — building the M1 code step by step.

## Current task
M1: world engine with rule-based mock villagers, data-driven presets + custom setup wizard, run log + replay,
terminal UI, CLI, tests, balance pass.

## What works
- Docs recorded for D-023 – D-027. GitHub: `FrozedCore/Aiquarium` (public), git author `FrozedCore <246857649+FrozedCore@users.noreply.github.com>`, repo-local config.
- M1.1 scaffold: `pyproject.toml` (editable install done: `pip install -e . --no-build-isolation`), `src/aiquarium/{__init__,__main__,cli}.py`, `config.toml`, `.env.example`, `tests/support.py`, `tests/test_scaffold.py`. `python -m aiquarium --help` works; 3 tests pass.
- M1.2: `config.py` (LLMConfig/BudgetConfig/Config, strict TOML load, validation, `resolve_budget` auto caps) and `rng.py` (`derive_rng`). 19 tests pass.
- M1.3: `presets.py` (strict TOML load, validation, TOML dump round trip, list/load/save, to/from dict) + `presets/{default,gentle,harsh,famine,small_band,crowded}.toml`. 38 tests pass.
- M1.4: `world/model.py` (dataclasses, round_half_up) + `world/population.py` (profession assignment, names, personalities, create_world). 51 tests pass.
- M1.5: `sim/events.py`, `world/rules.py` (daily need, damage, night resolution, outcome rules), `world/actions.py` (extract_json, validate_action, apply_action for produce/craft_tool/heal/rest/talk/idle, tool wear, injury). 111 tests pass.
- M1.6: `llm/base.py` (protocol, LLMRequest/Response), `llm/budget.py` (UsageTracker, BudgetExceeded, tracker_for_run), `llm/mock.py` (deterministic policy, `inactive_professions` hook), `agents/prompt.py` (policy view + placeholder request). 136 tests pass.
- M1.7: `llm/parsing.py` (choose_action: 1 schema retry then `rest`), `llm/replay.py` (request hashes, integrity check), `sim/runlog.py`, `sim/engine.py`, `sim/replay.py`. Fixed partial-meal rule (full shares only). Famine preset reworked as blighted harvest (farm per_skill 0.25). 177 tests pass.
- M1.8: `ui/terminal.py` (village log, quiet mode, usage report), `setup_wizard.py` (31 prompts, validation, save/overwrite), `cli.py` (`run`, `replay`, `presets`, `--custom`, overrides). 218 tests pass.
- M1.9: `tests/test_scenarios.py` (baseline prosperous; smith idle -> food/tools 0, survived; healer idle -> 0 heals; gentle + total scarcity -> no deaths, floor held; famine -> collapsed) + `tests/test_core_independence.py`. 228 tests pass.
- D-028 awareness option: `[llm] awareness = "unaware" | "aware"` (config.toml, CLI `--awareness`), `system_prompt(name, awareness)` in `agents/prompt.py` (PROMPT_VERSION m1-prompt-2), stored in `meta.json` under `llm.awareness`, read back by replay; `tests/test_prompt.py` + config/engine/replay/CLI tests. 243 tests pass.
- D-029 chronicler, M1 slice (code-built facts): `chronicler.py` (`compute_day_facts`, `render_day_summary`, `Chronicler`), `[chronicler] enabled/language/model` (default `tr`), `runs/<id>/summaries/day_NN.md`, terminal `day_summary` via `print_safe` (ASCII fold on non-UTF-8 pipes), CLI `--no-chronicler`, `--language`, `summarize <run>`; observer-only invariant tested (same seed with/without chronicler -> identical events and llm.jsonl; core never imports it). 278 tests pass.
- Event log lines are ASCII-only; the Turkish chronicler summary is folded to ASCII on non-UTF-8 pipes (`print_safe`) and stays UTF-8 in `summaries/*.md`.

## What is broken / gaps
- `gh` is not installed; identity came from Git Credential Manager (`FrozedCore`), verified via the public GitHub API. Repo was created public via the GitHub API.

## Exact next step
M1.11: run the M1 acceptance commands (`python -m aiquarium run --provider mock --days 30`, replay, presets, summarize), record results, tick ROADMAP M1, final commit and summary.
