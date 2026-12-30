# State

**Updated:** 2026-12-30
**Phase:** M0 done — planning documents written; **no simulation code yet** (waiting for user approval, by instruction).

## Current task
User reviews `dev/ARCHITECTURE.md`, `dev/ROADMAP.md`, the proposed decisions in `dev/DECISIONS.md`
(D-002, D-004, D-005, D-007 – D-021) and answers the open questions in `dev/NOTES.md`.

## What works
- Documentation only: `dev/{GOALS,DECISIONS,ARCHITECTURE,ROADMAP,STATE,NOTES}.md`, `CLAUDE.md`, `.gitignore`.
- Git repository initialised; first commit holds the files above. No Python files exist.

## What is broken / gaps
- EVREN API details (base URL, auth header, `/quota` path, model name) are unverified — must be confirmed against the EVREN panel before M2.
- No git identity was configured on this machine; a repo-local default was set (see NOTES).

## Exact next step
On approval: start **M1.1** (scaffold: `pyproject.toml`, `src/aivillage/` package with `__main__` and `--help`,
`config.toml`, `.env.example`), run `python -m aivillage --help`, commit with a STATE/ROADMAP update.
Then M1.2 config + presets.
