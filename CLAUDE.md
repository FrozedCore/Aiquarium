# Aiquarium — working rules

AI Village: LLM-driven medieval village survival sim. Python 3.13, runtime stdlib only. Core never imports UI.

## Every session
1. Read `dev/STATE.md`, `dev/ROADMAP.md` and `dev/DECISIONS.md` before doing anything.
2. Update `dev/STATE.md` after every completed task (present tense, short, no history).
3. Record every decision in `dev/DECISIONS.md` when it is made. Never edit an old decision silently — add a new entry that supersedes it.
4. Commit after each working step with the related `dev/` updates, and push to `origin` (D-026). If pushing fails on auth, tell the user what to run.

## Rules that never bend
- Code owns the world (resources, hunger, health, death); the model only chooses actions and words.
- Model output is JSON validated against a schema: one retry, then the safe default (`rest`).
- No prompt text that nudges villagers toward cooperation or conflict.
- A villager's prompt contains only what they saw or heard.
- Seeded RNG only (`aiquarium.rng.derive_rng`); no global `random`, no `time`/`datetime` in rules.
- Game numbers live in `presets/*.toml`, runtime settings in `config.toml` — never hardcode them in the engine.
- Log every turn and model response; every run must replay without API calls.
- Never print, log or commit `EVREN_API_KEY` or `.env`.
- Mock provider is the default; tests never call the real API.
- Ask the user before: adding a large dependency, changing a locked decision, spending significant credits.

## Commands (each exists once its ROADMAP milestone is built)
- Tests: `python -m unittest discover -s tests -v`
- Mock run: `python -m aiquarium run --provider mock --days 30`
- Custom setup: `python -m aiquarium run --custom`
- Presets: `python -m aiquarium presets`
- Replay: `python -m aiquarium replay runs/<run_id>`
- Quota (M2): `python -m aiquarium quota`

## Layout
`src/aiquarium/{world,agents,llm,sim,ui}`, `presets/`, `tests/`, `config.toml`, `runs/` (gitignored).
Schemas and rules: `dev/ARCHITECTURE.md`. Open questions: `dev/NOTES.md`.
