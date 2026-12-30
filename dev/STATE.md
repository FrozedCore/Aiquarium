# State

**Updated:** 2026-12-30
**Phase:** M1 in progress — decisions D-023 – D-027 recorded; building the M1 code now.

## Current task
M1: world engine with rule-based mock villagers, data-driven presets + custom setup wizard, run log + replay,
terminal UI, CLI, tests, balance pass.

## What works
- Docs updated for D-023 – D-027 (budget caps, data-driven presets + wizard, `aiquarium` name, GitHub workflow, EVREN details).
- GitHub: repo `FrozedCore/Aiquarium` (public) created; git author = FrozedCore (GitHub noreply); first commit re-authored.
- (code progress is appended below as steps complete)

## What is broken / gaps
- `gh` is not installed on this machine; identity was read from Git Credential Manager (`git credential-manager github list` → FrozedCore) and verified via the public GitHub API.

## Exact next step
M1.1 scaffold: `pyproject.toml`, `src/aiquarium/` package, `config.toml`, `.env.example`, `python -m aiquarium --help`.
