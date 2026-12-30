# State

**Updated:** 2026-12-30
**Phase:** M1 in progress — building the M1 code step by step.

## Current task
M1: world engine with rule-based mock villagers, data-driven presets + custom setup wizard, run log + replay,
terminal UI, CLI, tests, balance pass.

## What works
- Docs recorded for D-023 – D-027. GitHub: `FrozedCore/Aiquarium` (public), git author `FrozedCore <246857649+FrozedCore@users.noreply.github.com>`, repo-local config.
- M1.1 scaffold: `pyproject.toml` (editable install done: `pip install -e . --no-build-isolation`), `src/aiquarium/{__init__,__main__,cli}.py`, `config.toml`, `.env.example`, `tests/support.py`, `tests/test_scaffold.py`. `python -m aiquarium --help` works; 3 tests pass.
- Console output is ASCII-only (Windows console encoding).

## What is broken / gaps
- `gh` is not installed; identity came from Git Credential Manager (`FrozedCore`), verified via the public GitHub API. Repo was created public via the GitHub API.

## Exact next step
M1.2: `config.py` (`LLMConfig`, `BudgetConfig`, `Config`, `load_config`, `resolve_budget`) + `rng.py` + tests.
