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
- Console output is ASCII-only (Windows console encoding).

## What is broken / gaps
- `gh` is not installed; identity came from Git Credential Manager (`FrozedCore`), verified via the public GitHub API. Repo was created public via the GitHub API.

## Exact next step
M1.4: `world/model.py` + `world/population.py` (world dataclasses, names, personalities, profession assignment, `create_world`) + tests for N = 3..12.
