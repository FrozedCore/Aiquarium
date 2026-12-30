# AI Village — Roadmap

Rules of the road: work in small steps; run the tests before saying something works; commit after each
working step together with the related `dev/` updates. Every milestone has **one command** that shows it
working. Commands exist only once their milestone is built.

## M0 — Planning (this step)
- [x] Create `dev/` docs (GOALS, DECISIONS, ARCHITECTURE, ROADMAP, STATE, NOTES), `CLAUDE.md`, `.gitignore`, first commit.
- [ ] User approves the plan and answers the open questions in `dev/NOTES.md`.
- **Acceptance:** docs exist, repo committed, no simulation code written.

## M1 — World engine, rule-based mock villagers, difficulty presets, tests
Build: config + presets, world model, population, actions, rules, mock provider, engine loop, run log,
replay provider, terminal UI, CLI `run`/`replay`, tests, balance pass.

- [ ] 1.1 Scaffold: `pyproject.toml`, `src/aivillage/` (empty package + `__main__` + `--help`), `config.toml`, `.env.example`, `python -m aivillage --help` works.
- [ ] 1.2 `config.py`: Config dataclasses, `PRESETS` (D-005), TOML load, CLI overrides, validation (population 3–12, known preset, positive limits). Tests.
- [ ] 1.3 `rng.py` + `world/model.py` + `world/population.py`: `derive_rng`, world dataclasses, names, role assignment (D-004), personalities, `create_world()`. Tests for N = 3..12.
- [ ] 1.4 `world/actions.py`: action catalogue, `extract_json`, `validate_action`, safe-default fallback (`rest`, one retry path). Tests for valid and malformed outputs.
- [ ] 1.5 `world/rules.py`: yields, automatic tool use and breakage, injury roll, night resolution (meal, hunger, health, death, migration) per preset. Tests.
- [ ] 1.6 `llm/mock.py`: deterministic priority policy over the policy view. Tests (determinism, sanity on a 30-day run).
- [ ] 1.7 `sim/engine.py`, `sim/events.py`, `sim/runlog.py`, `llm/budget.py`, `llm/replay.py`: loop, seeded order, events, `runs/<id>/` artifacts, usage tracking, replay. Tests: same-seed byte-identical `events.jsonl`; replay reproduces events with no provider calls.
- [ ] 1.8 `ui/terminal.py` + `cli.py` (`run`, `replay`): readable village log, `--quiet`, end-of-run usage report.
- [ ] 1.9 Balance pass: run the scenario suite, tune the §5 numbers, keep tests green. Scenario tests: baseline survives 30 days on normal; smith idle → decline vs baseline; healer idle → higher health loss; gentle + empty store → no deaths; harsh + scarcity → death or departure; core imports no `ui`.
- [ ] 1.10 Record the M1 acceptance run in `dev/STATE.md`.

**Command to see it working:**
`python -m aivillage run --provider mock --days 30`
→ prints the 30-day village log, outcome (`survived`/`prosperous`/`collapse`), store totals and usage report;
then `python -m aivillage replay runs/<run_id>` reproduces the same log; `python -m unittest discover -s tests -v` is green.

**Acceptance criteria**
- Mock run needs no network; two runs with the same seed give identical `events.jsonl`.
- Replay of a recorded run reproduces identical events and makes zero API calls.
- `gentle` never kills or lets anyone leave; `normal` and `harsh` differ in consumption, starvation damage and migration as in D-005.
- A 6-villager `normal` village where everyone works survives 30 days; idling the smith or the healer measurably hurts the village.
- Every invalid model output goes through exactly one retry, then `rest`.

## M2 — EVREN integration, JSON actions from a real model, terminal village log
Build: real prompt builder, EVREN HTTP provider, `.env` loader, quota command, retry/backoff, budget stop, replay verification.

- [ ] 2.1 `agents/prompt.py`: versioned system prompt + user prompt sections (You / The village / recent public events), `PROMPT_VERSION` in `meta.json`. Snapshot tests.
- [ ] 2.2 `llm/parsing.py` hardening for real models: code fences, prose around JSON, schema retry with the error appended. Tests with messy sample outputs.
- [ ] 2.3 `llm/evren.py`: `urllib.request` chat completions, `X-API-Key`, timeout, 429/5xx backoff with `Retry-After`, 401/403 abort, key redaction. Stub-HTTP tests.
- [ ] 2.4 `.env` loader + `python -m aivillage quota` (confirm endpoint with user first, D-006).
- [ ] 2.5 Budget: graceful `budget` ending, full usage report (by purpose, retries, invalid outputs, safe defaults). Tests.
- [ ] 2.6 `ReplayProvider` request-hash verification and clear mismatch report. Tests.
- [ ] 2.7 First real smoke run (2 days, small population) — **ask the user first; costs credits**. Record cost in `dev/NOTES.md`.
- [ ] 2.8 Record the M2 acceptance run in `dev/STATE.md`.

**Command to see it working:**
`python -m aivillage quota` and `python -m aivillage run --provider evren --days 2`
→ real villagers act in the terminal log, followed by the usage report; `python -m aivillage replay runs/<run_id>` replays it offline.

**Acceptance criteria**
- With a valid key, a short EVREN run produces validated actions for every villager; invalid outputs are retried once and otherwise become `rest`.
- No log file, event, exception or report ever contains the API key.
- `--max-requests` below the needed count ends the run gracefully as `budget` with a usage report.
- Replay of the recorded EVREN run reproduces identical events without network access.
- Stub tests prove backoff on 429 and abort on 401.

## M3 — Memory, relationships, conversations, rumors
Build: locations and perception, memory log with recall budget and summarization, trust/resentment, speech effects, satchel + `take`/`give`, `inspect` command.

- [ ] 3.1 Locations and perception rules (who sees and hears what). Tests.
- [ ] 3.2 `agents/memory.py`: append, recall within token budget, summary entries at day end with deterministic fallback.
- [ ] 3.3 Relationship scores with rule-based updates. Tests.
- [ ] 3.4 `talk` and public `say`: listener memory entries marked as hearsay with source. Tests.
- [ ] 3.5 Personal satchel + `take`/`give` (D-021) + witness rules. Tests.
- [ ] 3.6 Prompt v2: memories, relationships, beliefs; token-count check.
- [ ] 3.7 `python -m aivillage inspect runs/<id> --villager <name>`: memories, relationship table, what they were told.
- [ ] 3.8 Mock conversation policy for offline demos.
- [ ] 3.9 Rumors and lies with a scripted stub provider: a told claim stays hearsay, can travel A→B→C, and is never stored as fact.
- [ ] 3.10 Record the M3 acceptance run in `dev/STATE.md`.

**Command to see it working:**
`python -m aivillage run --provider mock --days 10` then `python -m aivillage inspect runs/<run_id> --villager <name>`
→ prints that villager's memory log with sources, their trust/resentment toward everyone, and the day summaries.

**Acceptance criteria**
- A villager's prompt contains no fact they could not have seen or heard (prompt-snapshot tests with an omniscient-state leak check).
- Memory stays within the recall budget on a 30-day run; summaries appear and older entries are dropped.
- Trust and resentment change only through the documented rules; a healed villager trusts the healer more.
- A lie told by A to B is stored by B as hearsay with source A and can reach C only by being repeated.
- `take` witnessed by X raises X's resentment toward the taker; `take` with no witness is not in anyone else's memory.

## M4 — Crises: drought, fire, epidemic, winter
Build: seeded crisis scheduler, the four crises, sickness, crisis-aware perception text, `--crisis` flag.

- [ ] 4.1 `world/crises.py` scheduler: `--crisis auto|drought|fire|epidemic|winter`, preset frequency, one active crisis, not before day 4. Tests.
- [ ] 4.2 Drought. 4.3 Winter (heating wood cost, farm disabled). 4.4 Fire (store and tool losses). 4.5 Epidemic (sickness, spread, `heal` cures, natural recovery).
- [ ] 4.6 Crisis-aware mock policy and observable-signs text in prompts (no hidden numbers).
- [ ] 4.7 Deterministic tests for each crisis and for preset frequencies over seeds.
- [ ] 4.8 Record the M4 acceptance run in `dev/STATE.md`.

**Command to see it working:**
`python -m aivillage run --provider mock --preset harsh --days 20 --crisis auto`
→ the log shows crises starting and ending, their effects; `--crisis drought` (etc.) forces one for inspection.

**Acceptance criteria**
- Each crisis can be forced and produces its documented effect deterministically from the seed.
- Winter: farm attempts fail with a clear outcome, wood is burned each night, a wood shortfall costs health.
- Epidemic: the healer's `heal` cures a sick villager; with no healer the sickness spreads or runs its course.
- Prompts mention only observable signs.
- `gentle` never triggers a crisis (`crisis_chance_per_day = 0`).

## M5 — 2D view
Build: a read-only viewer over `events.jsonl`; technology chosen at M5 start (D-022, ask the user).

- [ ] 5.1 Choose technology with the user (tkinter / pygame / browser).
- [ ] 5.2 Map of sites with villager tokens, store HUD, log panel.
- [ ] 5.3 Playback controls: play/pause/step/speed.
- [ ] 5.4 Optional live tail of a running simulation.
- [ ] 5.5 Core-independence test still green (no `ui` import in core).
- [ ] 5.6 Record the M5 acceptance run in `dev/STATE.md`.

**Command to see it working:**
`python -m aivillage view runs/<run_id>` → a window plays back the recorded run.

**Acceptance criteria**
- The view renders any M1+ run directory without re-running the simulation or calling an API.
- Removing `src/aivillage/ui/view2d.py` leaves all tests and `run`/`replay` working.

## Backlog / ideas (not scheduled)
- Longer-term seasons cycle with a year length (winter as a season rather than a crisis).
- Multi-round conversations within one turn.
- Personal tool ownership and simple barter.
- `--export summary` run digest (markdown) for sharing stories.
