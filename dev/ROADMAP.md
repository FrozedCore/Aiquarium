# Aiquarium — Roadmap

Rules of the road: work in small steps; run the tests before saying something works; commit **and push**
after each working step together with the related `dev/` updates (D-026). Every milestone has **one command**
that shows it working. Commands exist only once their milestone is built.

## M0 — Planning
- [x] Create `dev/` docs (GOALS, DECISIONS, ARCHITECTURE, ROADMAP, STATE, NOTES), `CLAUDE.md`, `.gitignore`, first commit.
- [x] User review: approved with changes recorded in D-023 – D-027.
- **Acceptance:** docs exist, repo committed, no simulation code written.

## M1 — World engine, rule-based mock villagers, data-driven presets, tests
Build: config + presets (+ preset files) + custom setup wizard, world model, population, actions, rules,
mock provider, engine loop, run log, replay provider, terminal UI, CLI `run`/`replay`/`presets`, tests, balance pass.

- [x] 1.1 Scaffold: `pyproject.toml`, `src/aiquarium/` (package + `__main__` + `--help`), `config.toml`, `.env.example`, `python -m aiquarium --help` works.
- [x] 1.2 `config.py` + `rng.py`: runtime config (LLM, pacing, budget caps, preset name, runs dir), `resolve_budget` "auto" defaults (D-023), `derive_rng`. Tests.
- [x] 1.3 `presets.py` + `presets/*.toml`: Preset dataclasses, strict TOML load, validation (population 3–12, action kinds, costs vs starting store, ending rules), TOML dump with round trip, `list_presets`, `load_preset(name|path)`, `save_preset`. Six shipped presets: `default`, `gentle`, `harsh`, `famine`, `small_band`, `crowded`. Tests.
- [x] 1.4 `world/model.py` + `world/population.py`: world dataclasses, names, personalities, profession assignment from preset data (D-004/D-024), `create_world()`. Tests for N = 3..12.
- [x] 1.5 `world/actions.py` + `world/rules.py`: `extract_json`, `validate_action`, `apply_action` for the data-driven kinds (produce, craft_tool, heal, rest, talk, idle), automatic tool use and breakage, injury roll, `apply_damage`, night resolution (meal, hunger, health, death, migration), `evaluate_outcome`. Tests.
- [x] 1.6 `llm/mock.py` + `llm/budget.py` + `llm/base.py`: deterministic priority policy over the policy view (with `inactive_professions` hook for scenarios); usage tracker with generous caps and report. Tests.
- [x] 1.7 `sim/engine.py`, `sim/events.py`, `sim/runlog.py`, `llm/parsing.py`, `llm/replay.py`: loop over preset turns, seeded order, events, `runs/<id>/` artifacts (meta with the full preset), one schema retry then `rest`, replay with request-hash verification. Tests: same-seed byte-identical `events.jsonl`; replay reproduces events with zero provider calls; tampered log → mismatch.
- [x] 1.8 `ui/terminal.py` + `cli.py` (`run`, `replay`, `presets`) + `setup_wizard.py`: readable village log, `--quiet`, final usage report; `run --custom` interactive wizard with "save as preset"; `--preset`, `--seed`, `--days`, `--population` overrides. Tests (CLI + scripted wizard).
- [x] 1.9 Balance pass: run the scenario suite, tune `presets/*.toml`, keep tests green. Scenario tests: `default` 30 days → prosperous; smith idle → no tools crafted, tools and food fall to 0, outcome drops to survived; healer idle → 0 heals, injuries recover only by nightly rest; `gentle` + total scarcity → nobody dies or leaves, health never below the floor; `famine` → collapsed with departures; core imports no `ui`.
- [x] 1.10 Chronicler, code-built facts (D-029): `aiquarium/chronicler.py` — observer-only `Chronicler`, `compute_day_facts` / `render_day_summary` (Turkish default, English), `runs/<id>/summaries/day_NN.md`, terminal `day_summary`, `[chronicler] enabled/language/model` config, `run --no-chronicler` / `--language`, `summarize` command for saved logs; theft/gift/trade categories reserved for M3 events. Tests.
- [x] 1.11 M1 acceptance run recorded in `dev/STATE.md`; all checkboxes ticked (run 20261230-165404-42-mock: prosperous, 6/6 alive, 540 requests, replay OK, 278 tests).
- [x] 1.12 Rebalance (D-030): food/herb spoilage, nightly firewood burn with cold damage on a shortfall, accumulating hunger (missed meal +50 vs meal −25) with harm from hunger 50 and hunger-scaled work output, wounds (healers mend wounds only; food and rest mend hunger and cold), `forage` action + mock shortage reaction, `sharing` policies (`roll_order` default; `equal`, `hungriest_first`, `random`), default preset retuned and the other presets re-derived; `scripts/balance_report.py` (many seeds x each profession idle); scenario tests incl. sustained 40 % shortage → departure/death before day 30; wizard asks the new night fields.

**Command to see it working:**
`python -m aiquarium run --provider mock --days 30`
→ prints the 30-day village log, the outcome (`prosperous` / `survived` / `collapsed`), store totals and the usage report;
`python -m aiquarium replay runs/<run_id>` reproduces the same log; `python -m aiquarium presets` lists the presets;
`python -m aiquarium run --custom` walks through a custom setup; `python -m aiquarium summarize runs/<run_id>` rebuilds the daily chronicle from a saved log;
`python -m unittest discover -s tests -v` is green. Each day also prints its chronicle summary (Turkish by default) and saves it to `runs/<id>/summaries/day_NN.md`.
`python scripts/balance_report.py --seeds 20` runs many seeds with all villagers working and with each profession idle in turn and prints the balance table (harm day, outcomes, end stores).

**Acceptance criteria**
- Mock run needs no network; two runs with the same seed give identical `events.jsonl`; replay reproduces them without API calls.
- Every game value comes from the preset (no game numbers in the engine); all six presets load and validate; a custom setup can be built interactively and saved as a new preset that loads and runs.
- Budget caps are generous enough that a normal 30-day run never stops early; the usage report is printed and written.
- `gentle` never kills or lets anyone leave; `famine` collapses; idling the smith or the healer measurably hurts the village versus the baseline.
- Every invalid model output goes through exactly one retry, then `rest`.

## M2 — EVREN integration, JSON actions from a real model, terminal village log
Build: real prompt builder, EVREN HTTP provider per D-027, `.env` loader, quota command, pacing, retry/backoff, budget stop, replay verification.

- [ ] 2.1 `agents/prompt.py`: versioned system prompt + user prompt sections (You / The village / recent public events), catalogue generated from the preset, both awareness framings (D-028: unaware stays in-world, aware says simulation), `PROMPT_VERSION` in `meta.json`. Snapshot tests.
- [ ] 2.2 `llm/parsing.py` hardening for real models: code fences, prose around JSON, schema retry with the error appended. Tests with messy sample outputs.
- [ ] 2.3 `llm/evren.py`: `urllib.request` chat completions, `Authorization: Bearer`, `request_delay_s` pacing, timeout, 429 `Retry-After` + backoff, 401/403 abort, `403 terms_not_accepted` message with the `GET /v1/terms/text` curl hint, `reasoning_effort` with 400 fallback, key redaction. Stub-HTTP tests.
- [ ] 2.4 `.env` loader + `python -m aiquarium quota` (`GET /v1/quota`) and `GET /v1/models` verification helper.
- [ ] 2.5 Budget: graceful `budget` ending, full usage report (by purpose, retries, invalid outputs, safe defaults). Tests.
- [ ] 2.6 `ReplayProvider` request-hash verification and clear mismatch report. Tests.
- [ ] 2.7 First real smoke run (verify `/models`, then 2 days, small population) — **ask the user first; costs credits**. Record cost in `dev/NOTES.md`.
- [ ] 2.8 Chronicler narrative (D-029): after each day's facts, one LLM call receiving that day's full event log (true world state + everything villagers said) → short narrative in the configured language (default Turkish) and `[chronicler] model` (empty = `[llm].model`); every claim cites event ids from the log, uncertain cases are marked as uncertain; appended under the Narrative heading of `summaries/day_NN.md` and shown in the terminal; deterministic fallback line when the budget is exhausted.
- [ ] 2.9 Record the M2 acceptance run in `dev/STATE.md`.

**Command to see it working:**
`python -m aiquarium quota` and `python -m aiquarium run --provider evren --days 2`
→ real villagers act in the terminal log, followed by the usage report; `python -m aiquarium replay runs/<run_id>` replays it offline.

**Acceptance criteria**
- With a valid key, a short EVREN run produces validated actions for every villager; invalid outputs are retried once and otherwise become `rest`.
- Requests go out one at a time with the configured delay; 429 honors `Retry-After` (stub-tested); a 403 `terms_not_accepted` stops the run and prints how to read the terms.
- No log file, event, exception or report ever contains the API key.
- A cap below the needed count ends the run gracefully as `budget` with a usage report.
- Replay of the recorded EVREN run reproduces identical events without network access.

## M3 — Memory, relationships, conversations, rumors
Build: locations and perception, memory log with recall budget and summarization, trust/resentment, speech effects, satchel + `take`/`give`, `inspect` command.

- [ ] 3.1 Locations and perception rules (who sees and hears what). Tests.
- [ ] 3.2 `agents/memory.py`: append, recall within token budget, summary entries at day end with deterministic fallback.
- [ ] 3.3 Relationship scores with rule-based updates. Tests.
- [ ] 3.4 `talk` and public `say`: listener memory entries marked as hearsay with source. Tests.
- [ ] 3.5 Personal satchel + `take`/`give` (D-021) + witness rules. Tests.
- [ ] 3.6 Prompt v2: memories, relationships, beliefs; token-count check.
- [ ] 3.7 `python -m aiquarium inspect runs/<id> --villager <name>`: memories, relationship table, what they were told.
- [ ] 3.8 Mock conversation policy for offline demos.
- [ ] 3.9 Rumors and lies with a scripted stub provider: a told claim stays hearsay, can travel A→B→C, and is never stored as fact.
- [ ] 3.10 Record the M3 acceptance run in `dev/STATE.md`.
- [ ] 3.11 Chronicler analysis (D-029): lie detection — a lie is a statement that contradicts what the speaker actually knew, an honest mistake is not a lie — and relationship-change analysis (conflicts, alliances) in the narrative; theft/gift/trade facts filled from `take`/`give` events; every claim cites event ids, uncertain cases marked as uncertain. Tests with scripted logs.
- [ ] 3.12 Sharing by the villagers themselves (D-030 proposal, confirm with the user first): replace the code's nightly `sharing` rule with dusk decisions — eat at the common hearth, take rations into a satchel, give, or steal unnoticed; code only enforces quantities and resolves the night from satchels first, then the common store.

**Command to see it working:**
`python -m aiquarium run --provider mock --days 10` then `python -m aiquarium inspect runs/<run_id> --villager <name>`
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
`python -m aiquarium run --provider mock --preset harsh --days 20 --crisis auto`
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
`python -m aiquarium view runs/<run_id>` → a window plays back the recorded run.

**Acceptance criteria**
- The view renders any M1+ run directory without re-running the simulation or calling an API.
- Removing `src/aiquarium/ui/view2d.py` leaves all tests and `run`/`replay` working.

## Chronicler — observer-only daily summary (D-029)

A chronicler watches each day and writes a short summary so the full log does not have to be read.
Nothing it writes ever reaches a villager's prompt, memory or state.

| Part | Built by | Milestone |
|---|---|---|
| Facts: resource flows, tools, meals, injuries, deaths, departures, failed actions, state; thefts/gifts/trades once those events exist (M3) | code from the event log, no LLM, event ids cited | M1 |
| Narrative: what happened that day, in the configured language (default Turkish) | LLM, one call per day, claims cite event ids, uncertain cases marked | M2 |
| Lie detection (a lie contradicts what the speaker actually knew; honest mistakes are not lies) and relationship-change analysis (conflicts, alliances) | LLM on the day's full log, citations required | M3 |

- Output: shown in the terminal after each day and saved to `runs/<id>/summaries/day_NN.md`.
- Settings: `[chronicler] enabled` (default true), `language` (`tr` default, `en`), `model` (empty = `[llm].model`); CLI `run --no-chronicler`, `run --language`.
- Saved logs: `python -m aiquarium summarize <run_id|path> [--language tr|en] [--no-write]` rebuilds the summaries offline.
- Invariant: same seed with and without a chronicler → byte-identical events and LLM calls.

## Backlog / ideas (not scheduled)
- Longer-term seasons cycle with a year length (winter as a season rather than a crisis).
- Multi-round conversations within one turn.
- Personal tool ownership and simple barter.
- `--export summary` run digest (markdown) for sharing stories.
