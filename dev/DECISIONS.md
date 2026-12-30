# AI Village — Decisions

Format: one numbered entry per decision. **Status** is one of:

- `locked` — set by the user (master prompt); changing it requires the user's explicit approval.
- `proposed` — a default suggested by the developer, awaiting user approval.
- `accepted` — a proposal the user approved (record the approval date in the entry).
- `superseded by D-xxx` — no longer in force; kept for history.

Never edit an old decision silently. To change one, add a new entry that supersedes it.

---

## D-001 — Theme: medieval village
- **Date:** 2026-12-30
- **Status:** locked
- **Decision:** The simulation is set in a small medieval village.
- **Rejected:** modern or sci-fi settings (not proposed).

## D-002 — Language and runtime: Python 3.13, stdlib-only at runtime
- **Date:** 2026-12-30
- **Status:** locked (Python) / proposed (stdlib-only runtime)
- **Decision:** Python 3.13 (3.13.7 is installed). Runtime code uses only the standard library: `tomllib` for config, `urllib.request` for HTTP, `unittest` for tests, `dataclasses`, `json`, `random`, `argparse`. No third-party runtime dependencies.
- **Reason:** Nothing to install, nothing to break, easy to audit; all needed pieces exist in the stdlib.
- **Rejected:** `requests`/`httpx`/`openai` SDK (third-party deps for one POST call); `pydantic` (dataclasses + hand-written validation suffice); `python-dotenv` (a 15-line loader suffices); `pytest` (not installed; stdlib `unittest` works — the user can ask for pytest instead).

## D-003 — Interface: terminal first, 2D view later, core independent of UI
- **Date:** 2026-12-30
- **Status:** locked
- **Decision:** First interface is a terminal village log. A 2D view comes in M5. The simulation core never imports UI code; UI receives an event stream (observer).
- **Rejected:** UI-first design; embedding rendering calls in the engine.

## D-004 — Population and skills
- **Date:** 2026-12-30
- **Status:** accepted (2026-12-30) — locked (population) / approved (skill model). Amended by D-024: the profession list and assignment parameters are preset data.
- **Decision:** Population is configurable, default 6, range 3–12 (validated at config load). Five professions / skills, each rated 0–3: `farming`, `woodcutting`, `smithing`, `healing`, `foraging`.
  - **N = 3 or 4:** the five professions are distributed round-robin over the villagers so that every profession is held by someone. A villager holds at most two professions: primary = 3, secondary = 2, all other skills 0.
  - **N = 5:** one profession each (skill 3).
  - **N = 6–12:** one profession each, taken from the repeat order `farmer, woodcutter, healer, smith, forager, farmer, woodcutter` (professions repeat; the 6th villager is a second farmer).
  - Assignment is deterministic from the seed (names and which repeated role goes to which id are shuffled).
- **Reason:** A single villager never has all five skills, so the resource chain always crosses people. Low populations get multi-skilled generalists, high populations get specialists.
- **Rejected:** every villager starts with all skills (breaks interdependence); fixed 6-villager roster (violates configurable population).

## D-005 — Difficulty presets in config: gentle / normal / harsh
- **Date:** 2026-12-30
- **Status:** superseded by D-024 (presets are now complete, data-driven setup files)
- **Decision:** Difficulty is selected by `difficulty.preset` in `config.toml`; presets live in code (`config.PRESETS`) and can be overridden per key in the config file. Initial parameters:

  | Parameter | gentle | normal | harsh |
  |---|---|---|---|
  | `death_enabled` | false | true | true |
  | `health_floor` (min health when death disabled) | 10 | — | — |
  | `food_consumption_multiplier` | 0.5 | 1.0 | 1.5 |
  | `starvation_damage` per night at hunger 100 | 5 | 15 | 25 |
  | `migration_hungry_days` (days at hunger 100 before leaving) | — (never) | 4 | 2 |
  | `starting_resources_multiplier` | 1.5 | 1.0 | 0.75 |
  | `crisis_chance_per_day` (M4) | 0.0 | 0.08 | 0.20 |
  | `crisis_severity_multiplier` (M4) | — | 1.0 | 1.5 |

- **Reason:** The three presets must differ in consumption, crisis frequency and consequences, as required by the master prompt. All knobs are plain numbers so they are easy to tune in M1.
- **Rejected:** difficulty as code-only constants (not configurable); separate config files per preset (duplication).

## D-006 — LLM provider: EVREN (OpenAI-compatible), details in config
- **Date:** 2026-12-30
- **Status:** superseded by D-027 (endpoint details confirmed by the user)
- **Decision:** The real provider is EVREN, OpenAI-compatible. `base_url` and `model` are config values, never hardcoded. API key comes from `EVREN_API_KEY` in `.env`.
- **Unverified community information to confirm against the EVREN panel before M2:** base URL `https://evren-llmapi.ssyz.org.tr/v1`, auth header `X-API-Key` (not `Authorization: Bearer`), quota endpoint `/quota` (whether it is `/v1/quota` or `/quota` on the host), and the exact `model` name to use.
- **Rejected:** hardcoding a provider or model name; assuming `Authorization: Bearer` without confirmation.

## D-007 — Mock provider first and always available
- **Date:** 2026-12-30
- **Status:** accepted (2026-12-30)
- **Decision:** `MockProvider` is a rule-based, deterministic villager policy that speaks the same `LLMProvider` interface as the real one. It is the default provider in `config.toml` and the only one used in tests. The engine cannot tell mock, EVREN and replay apart.
- **Reason:** Engine, tests and demos run offline and free; required by the master prompt.
- **Rejected:** a separate "offline mode" code path in the engine (two code paths to keep in sync).

## D-008 — EVREN client on `urllib.request`
- **Date:** 2026-12-30
- **Status:** accepted (2026-12-30); amended by D-027 (Bearer auth, request pacing, Retry-After, reasoning_effort)
- **Decision:** `aivillage/llm/evren.py` calls `POST {base_url}/chat/completions` with `urllib.request`, header `X-API-Key`, JSON body `{model, messages, temperature, max_tokens}`. Timeout 30 s (config). Retries: HTTP 429 and 5xx → exponential backoff (1 s, 2 s, 4 s, +jitter, capped at 30 s; honors `Retry-After`), at most 3 attempts. 401/403 → abort the run with a message that does not reveal the key. Other 4xx → abort. Every retry counts against the request budget.
- **Reason:** One POST per call does not justify a dependency. See D-002.
- **Rejected:** `openai` SDK, `httpx`, `requests`.

## D-009 — Config format: TOML
- **Date:** 2026-12-30
- **Status:** accepted (2026-12-30); amended by D-024 (split into `config.toml` for runtime settings and `presets/*.toml` for the game setup)
- **Decision:** `config.toml` at the project root, parsed with stdlib `tomllib`. All tunables live there: run length, seed, provider, model, base URL, budget, population, preset. CLI flags override config for a run and the effective values are written to the run's `meta.json`.
- **Rejected:** JSON (no comments); YAML (extra dependency); Python config files (executable, less safe).

## D-010 — Secrets: `.env` loading and redaction
- **Date:** 2026-12-30
- **Status:** accepted (2026-12-30) — locked (rules) / approved (implementation)
- **Decision:** `.env` is in `.gitignore` from the first commit. A small stdlib loader reads `KEY=VALUE` lines into `os.environ` without overriding existing variables. The key is sent only in the `X-API-Key` header. It is never printed, never written to logs, and any error message that might contain headers is scrubbed. A tracked `.env.example` lists variable names only.
- **Rejected:** `python-dotenv`; passing the key as a CLI flag (leaks into shell history).

## D-011 — Reproducibility: run log + ReplayProvider
- **Date:** 2026-12-30
- **Status:** accepted (2026-12-30)
- **Decision:** Each run writes `runs/<run_id>/` with `meta.json` (seed, effective config, prompt-template version, code version), `events.jsonl` (every engine event, in order), `llm.jsonl` (every request and response with usage), and `usage.json` (final usage report). Replay re-runs the same engine with the same seed and a `ReplayProvider` that serves recorded responses and verifies a SHA-256 hash of each request's messages. A replay that diverges fails loudly.
- **Reason:** Proves determinism, enables offline re-analysis, and satisfies "replay without API calls".
- **Rejected:** event-sourcing the state purely from events without re-running the engine (more code, same result); pickling the final state (opaque, not inspectable).

## D-012 — Package layout
- **Date:** 2026-12-30
- **Status:** superseded by D-025 (package renamed to `aiquarium`)
- **Decision:** `src/` layout, package name `aivillage`, run as `python -m aivillage`. Subpackages: `world` (state and rules), `agents` (prompts, memory), `llm` (providers, budget, parsing), `sim` (engine, events, run log), `ui` (terminal, later 2D). Tests in `tests/`. A `pyproject.toml` declares metadata only (no runtime dependencies).
- **Reason:** Clear boundary between rules, model I/O and presentation; package name is independent of the folder name `Aiquarium`.
- **Rejected:** flat module layout (mixes concerns); naming the package after the folder.

## D-013 — Time model: 3 turns per day, night resolution, 30-day default run
- **Date:** 2026-12-30
- **Status:** superseded by D-024 (turns per day, turn names and run length are preset data; the default preset uses these values)
- **Decision:** A day has 3 turns: morning, afternoon, evening. Each living villager takes exactly one action per turn. After the evening turn an automatic *night resolution* runs (no actions): meals, hunger and health update, death and migration checks, day advance. Default run length: 30 days. A default run therefore needs at most 6 × 3 × 30 = 540 action requests plus retries.
- **Reason:** Several decisions per day, but few enough to stay cheap; upkeep is handled by code, not by prompts.
- **Rejected:** 1 turn/day (too few decisions); 5+ turns/day (cost, little added value); variable-length turns.

## D-014 — Turn resolution: sequential in seeded order; safe default `rest`
- **Date:** 2026-12-30
- **Status:** accepted (2026-12-30); amended by D-024 (the action catalogue is preset data; default actions: `farm`, `gather_wood`, `gather_herbs`, `craft_tool`, `heal`, `rest`, `talk`, `idle`)
- **Decision:** Within a turn, villagers act one at a time in an order shuffled from `derive_rng(seed, "turn-order", day, turn)`. An action takes effect immediately, so later actors can see earlier outcomes. Actions the model may return: `farm`, `gather_wood`, `gather_herbs`, `craft_tool`, `heal`, `rest`, `talk`, `idle` (until M3 adds `take` and `give`, see D-021). Output format: `{"action": "...", "params": {...}, "say": "..."}` (`say` optional, ≤ 300 chars; required for `talk`). Invalid output → one retry with the validation error appended to the prompt → then `rest` with no speech, logged as a safe default.
- **Reason:** Deterministic and simple; a safe default that cannot harm the village.
- **Rejected:** simultaneous resolution with conflict arbitration (complex, hard to explain to the model); fixed id order (favoritism in scarcity).

## D-015 — World rules and initial numbers
- **Date:** 2026-12-30
- **Status:** superseded by D-024 (numbers live in `presets/default.toml`, revised balance table there)
- **Decision:** See the "Initial balance table" in `dev/ARCHITECTURE.md`. Summary: common village store (`food`, `wood`, `herbs`, each an integer, plus a list of tools with durability); villagers have `health` 0–100 and `hunger` 0–100; all production goes to the common store; tools are used automatically when available and wear out.
- **Reason:** A shared store makes the chain visible and keeps M1 small. Exact numbers are starting guesses to be validated by the M1 balance scenarios.
- **Rejected:** personal inventories in M1 (more state, no benefit until speech and theft exist in M3).

## D-016 — Ending and success conditions
- **Date:** 2026-12-30
- **Status:** superseded by D-024 (ending rules are preset data; the default thresholds are kept)
- **Decision:** A run ends when (a) the configured number of days has passed → `completed`, or (b) no living, non-migrated villager remains → `collapse`, or (c) the request/token budget is exhausted → `budget`, or (d) the user interrupts. Outcome report at the end:
  - `collapse` — nobody left.
  - `survived` — at least one villager is alive and at least 50 % of the starting population is alive.
  - `prosperous` — all starting villagers alive, population ≥ starting, and food ≥ 2 days of need.
  On `gentle`, `collapse` is impossible because nobody dies or leaves.
- **Reason:** A survival sim has no win button; these three labels give runs a comparable outcome without rewarding any behaviour.
- **Rejected:** a score (tempts tuning toward one play style); open-ended runs without an end (hard to compare, unbounded cost).

## D-017 — Budget: per-run request and token limits with graceful stop
- **Date:** 2026-12-30
- **Status:** superseded by D-023 (caps stay, default values become generous and scale with the run)
- **Decision:** `[llm] max_requests = 800` and `max_tokens = 1_000_000` per run (config). Every attempt, including retries and schema retries, counts. Before a call that would exceed a limit, the engine ends the run gracefully as `budget`, writes `usage.json` and prints the usage report: requests sent, retries, prompt tokens, completion tokens, calls by purpose, invalid outputs, safe defaults used.
- **Reason:** A hard ceiling on credits; a default 30-day run fits in 800 requests with headroom for retries.
- **Rejected:** stopping silently mid-turn; falling back to the mock policy when the budget runs out (changes behaviour invisibly).

## D-018 — Tests: stdlib `unittest`, stub HTTP server, no real API calls
- **Date:** 2026-12-30
- **Status:** accepted (2026-12-30; user confirmed stdlib `unittest`)
- **Decision:** All tests use `unittest` and run offline: `python -m unittest discover -s tests -v`. The EVREN provider is tested against a local `http.server` stub (200, 429-then-200, 5xx, 401, malformed body, timeout). A recorded `llm.jsonl` fixture is used for replay tests. Real API calls happen only in an explicit manual smoke run.
- **Reason:** No dependency to install; no credits spent by tests.
- **Rejected:** `pytest` (not installed; can be adopted later if the user prefers); live API tests in CI.

## D-019 — Run artifacts under `runs/`
- **Date:** 2026-12-30
- **Status:** accepted (2026-12-30)
- **Decision:** `runs/<YYYYMMDD-HHMMSS>-<seed>-<provider>/` holds `meta.json`, `events.jsonl`, `llm.jsonl`, `usage.json`. `runs/` is gitignored. JSONL files are written with `\n` line endings and UTF-8 regardless of platform.
- **Reason:** Self-contained, easy to diff, easy to zip and share. Consistent bytes matter because request hashes are verified on replay.
- **Rejected:** a database (overkill); a single monolithic log file (harder to parse).

## D-020 — Memory and relationships model (M3)
- **Date:** 2026-12-30
- **Status:** accepted (2026-12-30)
- **Decision:** Each villager keeps a `MemoryEntry` list (`day`, `turn`, `kind`, `text`, `about`, `source`, `salience`). `source` is `self`, `seen`, or the id of the villager who told them — told information is stored as hearsay and never as fact. Recall for a prompt: the most recent entries plus the most salient older ones within a fixed token budget; entries older than the recent window are compressed into `summary` entries by an LLM call at day's end (budgeted; deterministic fallback if the budget is exhausted). Relationships are directed: `trust` −100..100 and `resentment` 0..100 per ordered pair, starting at 0, changed only by explicit rule-based updates in code (e.g. healed +trust, harmed +resentment), summarized as words and numbers in prompts. Full rule list is fixed at the start of M3.
- **Reason:** Keeps prompts small and cheap; makes gossip, lies and grudges traceable to concrete entries.
- **Rejected:** giving the full history to the model (cost); free-form LLM-edited relationship numbers (unbounded and hard to test).

## D-021 — Ownership, speech and conflict actions (M3)
- **Date:** 2026-12-30
- **Status:** accepted (2026-12-30) — user approved `take` and `give` with a personal satchel in M3
- **Decision:** M1–M2: everything is held in the common store. M3 adds a personal `satchel` per villager and two actions: `take` (move resources from the store to own satchel — theft if witnessed) and `give` (move from own satchel to a villager or back to the store). The `talk` action and the optional public `say` on any action are valid from M2 for logging; their memory and relationship effects arrive in M3. There are no engine-level penalties for taking; consequences come only from what others perceive and how they react.
- **Reason:** Conflict and generosity should be possible choices, not scripted ones.
- **Rejected:** banning theft in code (removes a legitimate source of conflict); punishing theft automatically (scripted outcome).

## D-022 — 2D view technology (M5)
- **Date:** 2026-12-30
- **Status:** deferred — decide at the start of M5
- **Options to weigh then:** `tkinter` Canvas (stdlib, zero install), `pygame` (third-party, needs approval), or a browser view served by stdlib `http.server`. The view reads `events.jsonl` (replay) and never imports engine internals.
- **Reason:** Not needed now; the choice depends on what looks best for a grid map with a log panel.

---

## D-023 — Budget: safety caps with generous automatic defaults
- **Date:** 2026-12-30
- **Status:** accepted (user instruction, 2026-12-30) — supersedes D-017
- **Decision:** The per-run request and token limits remain, but only as configurable safety caps; we do not optimize around the quota. Defaults are `"auto"` and scale with the run shape:
  `calls = population × days × (turns_per_day + 1)` (one action call per villager per turn plus one memory-summary allowance per villager per day),
  `max_requests = 3 × calls + 50`, `max_total_tokens = 6000 × calls`.
  Default preset: `calls = 6 × 30 × 4 = 720` → 2210 requests, 4 320 000 tokens — far above what a normal run uses, so a normal run never stops early. Explicit integers in `[budget]` override the formula. Hitting a cap still ends the run gracefully as `budget` and the usage report is always printed and written to `usage.json`.
- **Reason:** User: the quota is large; a normal run must never stop early, but a runaway loop must not burn credits forever. The usage report is kept.
- **Rejected:** fixed small caps (could cut off a normal long run); no caps at all (runaway risk); dropping the usage report.

## D-024 — Data-driven presets, custom setup wizard, revised default numbers
- **Date:** 2026-12-30
- **Status:** accepted (user instruction, 2026-12-30) — supersedes D-005, D-013, D-015, D-016; amends D-004, D-009, D-014
- **Decision:**
  - **Split:** `config.toml` holds runtime/infrastructure settings only (provider, base_url, model, temperature, max_tokens, reasoning_effort, request_delay_s, timeouts, retries, budget caps, default preset name, runs dir). The game setup lives in `presets/<name>.toml` as a complete, self-contained `Preset`.
  - **A `Preset` defines everything the simulation needs:** `[run]` days, turns (list of turn names; its length is turns per day), seed · `[population]` count, professions, repeat_order, primary_skill, secondary_skill · `[world]` starting_store, starting_tools, tool_durability, injury_damage · `[world.night]` food_resource, food_per_person, hunger_fed_recovery, hunger_unfed_penalty, health_recovery_when_rested · `[difficulty]` death_enabled, health_floor, food_consumption_multiplier, starvation_damage, migration_hungry_days, crisis_chance_per_day, crisis_severity_multiplier, starting_resources_multiplier · `[actions.<name>]` the action catalogue (kinds: `produce`, `craft_tool`, `heal`, `rest`, `talk`, `idle`; M3 adds `take`, `give`) · `[ending]` ordered outcome rules (`min_survivors_fraction`, `min_food_days`) and `fallback_label`.
  - **The engine reads every game value from the preset** and hardcodes none of them. The only rule validated in code is the locked population range 3–12.
  - **Shipped presets:** `default`, `gentle`, `harsh`, `famine`, `small_band` (population 4, 20 days), `crowded` (population 12).
  - **Custom setup:** `python -m aiquarium run --custom` starts an interactive wizard whose defaults are the chosen base preset. It asks for population, days, turns, seed, starting store, difficulty knobs, yields, costs and ending thresholds, then offers to save the result as `presets/<name>.toml` before running.
  - **Commands:** `run --preset <name|path>`, `presets` (list all presets), overrides `--seed`, `--days`, `--population` (recorded in `meta.json`).
  - **Revised default numbers** (`presets/default.toml`; these are the former "normal" difficulty and replace the ARCHITECTURE §5 table):

    | Field | Default value |
    |---|---|
    | run | days 30 · turns morning, afternoon, evening · seed 42 |
    | population | 6 · professions farming, woodcutting, smithing, healing, foraging · repeat_order farming, woodcutting, healing, smithing, foraging, farming, woodcutting · primary_skill 3 · secondary_skill 2 |
    | starting store | food 54 · wood 24 · herbs 12 · 2 tools of 8 uses |
    | night | food_per_person 4 · fed hunger −40 · unfed hunger +35 · rested health +5 (when hunger is 0) |
    | difficulty | death on · health_floor 0 · consumption ×1.0 · starvation damage 15 · migration after 4 hungry nights · crisis chance 0.08/day · severity ×1.0 · starting resources ×1.0 |
    | actions | `farm`: farming→food, yield `(0 + 1×skill) × 1.5 with tool`, 3 % injury · `gather_wood`: woodcutting→wood, same formula, 3 % injury · `gather_herbs`: foraging→herbs, `0 + 1×skill`, no tool, no injury · `craft_tool`: smithing ≥ 1, 2 wood → 1 tool · `heal`: healing ≥ 1, 1 herb, `+10 + 8×skill` health · `rest`: +5 health · `talk` · `idle`; injury damage 15 |
    | ending | prosperous: all alive and food ≥ 2 days of need · survived: ≥ 50 % alive · else collapsed |

    Changes against the superseded numbers: base yield 0 and per_skill 1 (untrained villagers cannot produce), tool multiplier ×1.5, food unit 4 per person per day, starting store 54/24/12, 8 actions (no separate forage action).
  - Difficulty presets in the old sense become complete preset files: `gentle` (no death, health floor 10, consumption ×0.5, no migration, no crises, starting store ×1.5), `harsh` (consumption ×1.25, starvation 25, migration after 2 nights, crises 0.2/day, severity ×1.5, starting store ×0.75), `famine` (blighted harvest: the `farm` action yields 1 food per action — `per_skill 0.25`, no tool bonus — starvation 20, migration after 3 hungry nights, starting store ×0.5, crises 0.15/day).
- **Reason:** User requirement: turns per day, run length, population, professions, difficulty, starting store, yields and ending rules must all be data-driven; ship several presets; support a custom interactive setup that can be saved as a preset; the proposed numbers become the default preset.
- **Rejected:** numbers hardcoded in the engine; one config file mixing infrastructure and game setup (saved presets would then contain API settings); YAML presets; inheritance between presets (a preset file must be readable on its own).

## D-025 — Project and package name: `aiquarium`
- **Date:** 2026-12-30
- **Status:** accepted (user instruction, 2026-12-30) — supersedes D-012
- **Decision:** Project, package and repository are named **Aiquarium**. Package `aiquarium`, run as `python -m aiquarium`. Layout otherwise as in D-012: `src/aiquarium/{world,agents,llm,sim,ui}`, `tests/`, `config.toml`, `presets/`, `pyproject.toml` (name `aiquarium`). Tests stay stdlib `unittest`.
- **Rejected:** keeping `aivillage`.

## D-026 — GitHub workflow: repository `Aiquarium`, GitHub identity as author, push after every step
- **Date:** 2026-12-30
- **Status:** accepted (user instruction, 2026-12-30)
- **Decision:** Remote repository `Aiquarium` on the user's GitHub account: use it if it exists, otherwise create it public. The git author is the user's GitHub identity read with `gh` (login; noreply email `<id>+<login>@users.noreply.github.com`), set in the repo-local git config. The existing docs commit is re-authored (amend) before the first push. From now on: commit and push after every working step. If `gh` is missing or not authenticated, stop pushing, do not invent an identity, and tell the user the exact commands to run.
- **Rejected:** placeholder author; pushing under the old `AI Village Dev` identity.

## D-027 — EVREN integration details (confirmed)
- **Date:** 2026-12-30
- **Status:** accepted (user-supplied, 2026-12-30) — supersedes D-006; amends D-008. Verify with `GET /models` on first real use.
- **Decision:**
  - Base URL `https://evren-llmapi.ssyz.org.tr/v1` (config `[llm] base_url`).
  - Auth header: `Authorization: Bearer <EVREN_API_KEY>` (not `X-API-Key`).
  - Model: `deepseek-v4.1-flash` for villager actions and for memory summaries (M3). Model name lives in config.
  - Quota: `GET {base_url}/quota`, i.e. `GET /v1/quota`.
  - `403` with `terms_not_accepted`: the account owner must accept the terms. The code never accepts them for the user; the error text tells the user how to read them: `GET {base_url}/terms/text` with the same Bearer header (M2 prints the ready-made `curl` command).
  - Pacing: requests are strictly sequential (the engine is single-threaded). A configurable delay `[llm] request_delay_s = 5.0` is applied between requests for the community-reported ~5 s cooldown. On `429` honor `Retry-After` if present; otherwise exponential backoff (1, 2, 4 s + jitter, cap 30 s), at most 3 transport retries. Every retry counts against the budget.
  - `[llm] reasoning_effort = "low"` is configurable and sent only when non-empty; if the endpoint rejects the parameter with a 400, M2 drops it and retries once without it.
  - First real use (M2 smoke run): confirm the endpoint with `GET {base_url}/models` before the first completion call.
- **Rejected:** `X-API-Key` (superseded community information); parallel requests (cooldown risk).

## D-028 — Prompt awareness setting: `awareness = "unaware"` (default) | `"aware"`
- **Date:** 2026-12-30
- **Status:** accepted (user instruction, 2026-12-30)
- **Decision:** New config option `config.toml [llm] awareness` (default `"unaware"`; CLI override `run --awareness unaware|aware` for side-by-side runs). It is a runtime setting, not a preset field.
  - `"unaware"` — every villager prompt stays fully in-world. No system or user message mentions a simulation, a game, turns, rounds or scores (enforced by tests with a word-boundary list: simulation, game, turn, score, scoring, scenario, roleplay, role-play, model, AI, player, computer, program, virtual). In-world time words such as "Day 1, morning" are fine.
  - `"aware"` — the system message tells the villager it is a character in an AI simulation (a game run by a computer program) and that the other villagers are driven by AI models.
  - The JSON action format is still required in both modes: the system message asks for one JSON object `{"action", "params", "say"}` and nothing else. This output contract is interface text, not in-world content.
  - Only the system message differs between the two modes; the user message and the policy view are identical, so two runs with the same seed differ only by awareness.
  - The effective value is stored in every run's `meta.json` under `llm.awareness`. Replay reads it from there, so a recorded `aware` run replays with the `aware` prompt and its request hashes still match.
- **Reason:** User instruction 2026-12-30: compare villager behaviour with and without awareness on the same seed, default `"unaware"` so prompts stay in-world.
- **Rejected:** making awareness a preset field (it is an experiment knob of the model interface, not a village rule); wording the JSON contract in in-world prose (no clean in-world way to ask for JSON; accepted as interface text).

## D-029 — Chronicler: an observer-only daily summary (facts in M1, LLM narrative in M2, lies and relationships in M3)
- **Date:** 2026-12-30
- **Status:** accepted (user instruction, 2026-12-30); M1 slice (code-built facts) implemented in M1
- **Decision:** A **chronicler** watches each day and writes a short daily summary so the user does not have to read the full log.
  - **Observer only.** It reads events; nothing it writes may reach any villager's prompt, memory or state. Enforced by tests: `world/` and `agents/` never import the chronicler; the same seed with and without a chronicler gives byte-identical `events.jsonl` and `llm.jsonl`.
  - **Input.** After each day it receives that day's full event log — including the true world state (store, tools, health, hunger, alive/dead/left) and everything villagers said (`speech` events).
  - **Output — two parts**, written to `runs/<id>/summaries/day_NN.md` and shown in the terminal after each day:
    1. **Facts**, built by code from the event log, no LLM: resource flows (produced and spent, store start → end), tools crafted and broken, the night meal (need, eaten, fed, unfed), night health changes (starvation, recovery), injuries, deaths, departures, failed actions, end-of-day state — every line cites the event ids it comes from (`[#12, #13]`). Categories **thefts, gifts, trades** exist in the fact structure and render once their events exist (M3 `take`/`give`).
    2. **Narrative**, written by the LLM (M2): short prose on who lied to whom, conflicts, alliances and relationship changes. A **lie** is a statement that contradicts what the speaker actually knew — an honest mistake is not a lie. Every claim must cite event ids from the log; uncertain cases must be marked as uncertain. (In M1 the narrative section is a placeholder line.)
  - **Settings.** `[chronicler] enabled = true | false`, `language = "tr" | "en"` (default `"tr"`, Turkish; the facts text is translated by a code catalogue), `model = ""` (narrative model, M2; empty = `[llm].model`). CLI: `run --no-chronicler`, `run --language tr|en`. Effective values are stored in `meta.json` (`chronicler.enabled`, `chronicler.language`).
  - **Off and later.** `enabled = false` or `--no-chronicler` turns it off. `python -m aiquarium summarize <run_id|path> [--language tr|en] [--no-write]` rebuilds the summaries of a saved run from `events.jsonl` alone and writes `summaries/day_NN.md`.
  - **Schedule.** Code-built facts in M1; the LLM narrative in M2; lie detection and relationship analysis in M3.
- **Reason:** User instruction 2026-12-30.
- **Rejected:** letting the chronicler write into villager memory (breaks observer-only); letting the LLM build the facts (facts must be code-verified); prose without event citations (not auditable); a non-configurable language (Turkish is the default per the user).

## D-030 — Rebalance: spoilage, firewood, accumulating hunger, wounds, foraging and the food-sharing rule
- **Date:** 2026-12-30
- **Status:** accepted (user instruction, 2026-12-30) — supersedes the default-number table and night rules of D-024
- **Decision:** the default preset is retuned (and the others re-derived); every number still lives in `presets/*.toml`:
  - **Spoilage** (`[world.night] spoilage = { resource = fraction }`, default `{ food = 0.25, herbs = 0.25 }`): after the meal and the firewood, `round_half_up(stock × fraction)` of each listed resource rots. Food now settles near 19 units (0.8 day) instead of growing to 234.
  - **Firewood** (`wood_resource = "wood"`, `wood_per_person = 2.0`, `cold_damage = 8`): `max(1, ceil(alive × wood_per_person))` wood is burned every night; when the store cannot cover it every living villager loses `cold_damage` health (cause `cold`). Wood settles near 46 instead of 406.
  - **Hunger accumulates** (`hunger_fed_recovery = 25`, `hunger_unfed_penalty = 50`): a missed meal (+50) weighs twice a meal's recovery (−25); a villager fed less than 2/3 of nights drifts towards starvation.
  - **Harm before hunger 100**: hunger ≥ `hunger_harm_at` (50) costs `hunger_harm_damage` (5) health per night ("weakened by hunger", cause `hunger`); hunger 100 costs `starvation_damage` (15) instead. Work output falls linearly with hunger: gain × `(1 − hunger_work_penalty × hunger/100)` (`[world] hunger_work_penalty = 1.0`: ×0.5 at hunger 50, nothing at 100 — and no tool is spent then).
  - **Wounds** (`Villager.wounds`): health lost to injuries is a wound; `heal` (herbs) restores at most the target's wounds. Health lost to hunger or cold is never a wound, so herbs cannot undo starvation — only food and rest (the nightly `health_recovery_when_rested = 3` when fed and hunger 0, which also mends wounds) recover it. Healing a target without wounds fails and costs nothing.
  - **Sharing a short store** (`[world.night] sharing`): `roll_order` (default) gives full shares to the first villagers in the roll (v01, v02, …); the same tail goes without every night until hunger, harm, migration or death takes them. Alternatives: `hungriest_first` (feed the hungriest first — spreads the shortage), `equal` (everyone eats the same fraction f of a share; hunger delta = (1−f)·unfed − f·fed), `random` (the old nightly rotation, kept for comparison — it is what let a 90 %-fed village survive forever). Full-share policies feed `k = min(alive, available × alive // need)` villagers at `ceil(k × need / alive)` units.
  - **`forage` action** (produce, skill `farming`, base 1.0, per_skill 0, no tool, no injury): anyone can gather a little wild food (3/day). The mock forages when the store holds less than half a day's need (`FOOD_EMERGENCY_DAYS = 0.5`), so idle professions (smith, healer, forager, woodcutter) pitch in during a shortage while farmers keep farming; the healer targets the villager with the most wounds.
  - **Default numbers** (`presets/default.toml`): store food 30, wood 24, herbs 8, 2 tools × 8 uses; `farm`/`gather_wood` per_skill 0.75, tool ×2.0 (bare 2.25 → 2, tooled 4.5 → 5); `gather_herbs` per_skill 1.0; `heal` +10+8×skill; `rest` +5; injury chance 12 %, injury damage 15; night: food 4/person, wood 2/person, cold 8, spoilage 0.25/0.25, hunger 25/50, harm 5 at 50, rested 3, sharing `roll_order`; difficulty unchanged (death on, starvation 15, migration after 4 hungry nights, crisis 0.08/day). Derived presets: `harsh` consumption ×1.2 (need 29 of 30); `crowded` farm per_skill 1.0 and wood_per_person 3.0; `famine` blighted farm (per_skill 0.25, no tool bonus); `gentle` spoilage 0.1/0.1, firewood 1.0, cold 5 (plus its D-024 difficulty values); `small_band` as before.
  - **Evidence** (`scripts/balance_report.py`, seeds 42–61, 20 seeds): cooperating → 20/20 survived, 6.0 alive, end food 19, wood 46, 0/20 harmed in the first 10 days; farming / woodcutting / smithing idle → 20/20 collapsed (median first harm day 2); healing idle → 20/20 harmed ≤ 10 days (median 2.5; health deficit grows, some villagers leave in bad seeds); foraging idle → 20/20 harmed ≤ 10 days (median 7). Sustained 40 % shortage (consumption ×1.75: need 42 vs a steady supply of ~24): collapsed 20/20, first death or departure on day 7. Seed 15 at ×1.5: before — 6/6 alive, no health loss; after — unfed from day 5, harm day 5, starvation day 6, first departure day 9, collapsed.
  - **M3 proposal (not yet approved) — villagers share food themselves**: the code's sharing rule is replaced by villager decisions at dusk: each villager chooses in character to eat at the common hearth, take rations into a personal satchel (`take`), give from it (`give`) or steal unnoticed (`take` is theft when witnessed). The code only enforces quantities (store/satchel balances, `take`/`give` limits) and resolves the night from satchels first, then whatever was left in the common store; nothing is rotated by code. Who goes hungry then follows from whose choices, with perception, witnessed theft and resentment as the consequences.
- **Reason:** user (2026-12-30): the default preset was too easy; an idle profession must hurt within ~10 days; the surplus must stay small; chronic underfeeding must accumulate; the healer must not cure starvation; migration never triggered under rotation; the mock must react to shortages; propose how food is shared; wood needed a sink; a sustained 40 % shortage must force a departure or death well before day 30.
- **Rejected:** keeping random rotation (it hides shortages from every villager); equal shares as the default (a 17 % shortfall then has no lasting consequence — kept as an option); letting the healer restore any health (herbs replaced food); wood spoilage (the nightly fire burns it instead).
