# AI Village — working rules

LLM-driven medieval village survival sim. Python 3.13, runtime stdlib only. Core never imports UI.

## Every session
1. Read `dev/STATE.md`, `dev/ROADMAP.md` and `dev/DECISIONS.md` before doing anything.
2. Update `dev/STATE.md` after every completed task (present tense, short, no history).
3. Record every decision in `dev/DECISIONS.md` when it is made. Never edit an old decision silently — add a new entry that supersedes it.
4. Commit after each working step, together with the related `dev/` updates.

## Rules that never bend
- Code owns the world (resources, hunger, health, death); the model only chooses actions and words.
- Model output is JSON validated against a schema: one retry, then the safe default (`rest`).
- No prompt text that nudges villagers toward cooperation or conflict.
- A villager's prompt contains only what they saw or heard.
- Seeded RNG only (`aivillage.rng.derive_rng`); no global `random`, no `time`/`datetime` in rules.
- Log every turn and model response; every run must replay without API calls.
- Never print, log or commit `EVREN_API_KEY` or `.env`.
- Mock provider is the default; tests never call the real API.
- Ask the user before: adding a large dependency, changing a locked decision, spending significant credits.

## Commands (each exists once its ROADMAP milestone is built)
- Tests: `python -m unittest discover -s tests -v`
- Mock run: `python -m aivillage run --provider mock --days 30`
- Replay: `python -m aivillage replay runs/<run_id>`
- Quota: `python -m aivillage quota`

## Layout
`src/aivillage/{world,agents,llm,sim,ui}`, `tests/`, `config.toml`, `runs/` (gitignored).
Schemas and rules: `dev/ARCHITECTURE.md`. Open questions: `dev/NOTES.md`.
