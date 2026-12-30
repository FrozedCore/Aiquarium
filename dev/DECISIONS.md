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
- **Status:** locked (population) / proposed (skill model)
- **Decision:** Population is configurable, default 6, range 3–12 (validated at config load). Five professions / skills, each rated 0–3: `farming`, `woodcutting`, `smithing`, `healing`, `foraging`.
  - **N = 3 or 4:** the five professions are distributed round-robin over the villagers so that every profession is held by someone. A villager holds at most two professions: primary = 3, secondary = 2, all other skills 0.
  - **N = 5:** one profession each (skill 3).
  - **N = 6–12:** one profession each, taken from the repeat order `farmer, woodcutter, healer, smith, forager, farmer, woodcutter` (professions repeat; the 6th villager is a second farmer).
  - Assignment is deterministic from the seed (names and which repeated role goes to which id are shuffled).
- **Reason:** A single villager never has all five skills, so the resource chain always crosses people. Low populations get multi-skilled generalists, high populations get specialists.
- **Rejected:** every villager starts with all skills (breaks interdependence); fixed 6-villager roster (violates configurable population).

## D-005 — Difficulty presets in config: gentle / normal / harsh
- **Date:** 2026-12-30
- **Status:** locked (presets exist and live in config) / proposed (parameters)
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
- **Status:** locked (provider choice) / unverified (endpoint details)
- **Decision:** The real provider is EVREN, OpenAI-compatible. `base_url` and `model` are config values, never hardcoded. API key comes from `EVREN_API_KEY` in `.env`.
- **Unverified community information to confirm against the EVREN panel before M2:** base URL `https://evren-llmapi.ssyz.org.tr/v1`, auth header `X-API-Key` (not `Authorization: Bearer`), quota endpoint `/quota` (whether it is `/v1/quota` or `/quota` on the host), and the exact `model` name to use.
- **Rejected:** hardcoding a provider or model name; assuming `Authorization: Bearer` without confirmation.

## D-007 — Mock provider first and always available
- **Date:** 2026-12-30
- **Status:** proposed
- **Decision:** `MockProvider` is a rule-based, deterministic villager policy that speaks the same `LLMProvider` interface as the real one. It is the default provider in `config.toml` and the only one used in tests. The engine cannot tell mock, EVREN and replay apart.
- **Reason:** Engine, tests and demos run offline and free; required by the master prompt.
- **Rejected:** a separate "offline mode" code path in the engine (two code paths to keep in sync).

## D-008 — EVREN client on `urllib.request`
- **Date:** 2026-12-30
- **Status:** proposed
- **Decision:** `aivillage/llm/evren.py` calls `POST {base_url}/chat/completions` with `urllib.request`, header `X-API-Key`, JSON body `{model, messages, temperature, max_tokens}`. Timeout 30 s (config). Retries: HTTP 429 and 5xx → exponential backoff (1 s, 2 s, 4 s, +jitter, capped at 30 s; honors `Retry-After`), at most 3 attempts. 401/403 → abort the run with a message that does not reveal the key. Other 4xx → abort. Every retry counts against the request budget.
- **Reason:** One POST per call does not justify a dependency. See D-002.
- **Rejected:** `openai` SDK, `httpx`, `requests`.

## D-009 — Config format: TOML
- **Date:** 2026-12-30
- **Status:** proposed
- **Decision:** `config.toml` at the project root, parsed with stdlib `tomllib`. All tunables live there: run length, seed, provider, model, base URL, budget, population, preset. CLI flags override config for a run and the effective values are written to the run's `meta.json`.
- **Rejected:** JSON (no comments); YAML (extra dependency); Python config files (executable, less safe).

## D-010 — Secrets: `.env` loading and redaction
- **Date:** 2026-12-30
- **Status:** locked (rules) / proposed (implementation)
- **Decision:** `.env` is in `.gitignore` from the first commit. A small stdlib loader reads `KEY=VALUE` lines into `os.environ` without overriding existing variables. The key is sent only in the `X-API-Key` header. It is never printed, never written to logs, and any error message that might contain headers is scrubbed. A tracked `.env.example` lists variable names only.
- **Rejected:** `python-dotenv`; passing the key as a CLI flag (leaks into shell history).

## D-011 — Reproducibility: run log + ReplayProvider
- **Date:** 2026-12-30
- **Status:** proposed
- **Decision:** Each run writes `runs/<run_id>/` with `meta.json` (seed, effective config, prompt-template version, code version), `events.jsonl` (every engine event, in order), `llm.jsonl` (every request and response with usage), and `usage.json` (final usage report). Replay re-runs the same engine with the same seed and a `ReplayProvider` that serves recorded responses and verifies a SHA-256 hash of each request's messages. A replay that diverges fails loudly.
- **Reason:** Proves determinism, enables offline re-analysis, and satisfies "replay without API calls".
- **Rejected:** event-sourcing the state purely from events without re-running the engine (more code, same result); pickling the final state (opaque, not inspectable).

## D-012 — Package layout
- **Date:** 2026-12-30
- **Status:** proposed
- **Decision:** `src/` layout, package name `aivillage`, run as `python -m aivillage`. Subpackages: `world` (state and rules), `agents` (prompts, memory), `llm` (providers, budget, parsing), `sim` (engine, events, run log), `ui` (terminal, later 2D). Tests in `tests/`. A `pyproject.toml` declares metadata only (no runtime dependencies).
- **Reason:** Clear boundary between rules, model I/O and presentation; package name is independent of the folder name `Aiquarium`.
- **Rejected:** flat module layout (mixes concerns); naming the package after the folder.

## D-013 — Time model: 3 turns per day, night resolution, 30-day default run
- **Date:** 2026-12-30
- **Status:** proposed
- **Decision:** A day has 3 turns: morning, afternoon, evening. Each living villager takes exactly one action per turn. After the evening turn an automatic *night resolution* runs (no actions): meals, hunger and health update, death and migration checks, day advance. Default run length: 30 days. A default run therefore needs at most 6 × 3 × 30 = 540 action requests plus retries.
- **Reason:** Several decisions per day, but few enough to stay cheap; upkeep is handled by code, not by prompts.
- **Rejected:** 1 turn/day (too few decisions); 5+ turns/day (cost, little added value); variable-length turns.

## D-014 — Turn resolution: sequential in seeded order; safe default `rest`
- **Date:** 2026-12-30
- **Status:** proposed
- **Decision:** Within a turn, villagers act one at a time in an order shuffled from `derive_rng(seed, "turn-order", day, turn)`. An action takes effect immediately, so later actors can see earlier outcomes. Actions the model may return: `farm`, `gather_wood`, `gather_herbs`, `craft_tool`, `heal`, `rest`, `talk`, `idle` (until M3 adds `take` and `give`, see D-021). Output format: `{"action": "...", "params": {...}, "say": "..."}` (`say` optional, ≤ 300 chars; required for `talk`). Invalid output → one retry with the validation error appended to the prompt → then `rest` with no speech, logged as a safe default.
- **Reason:** Deterministic and simple; a safe default that cannot harm the village.
- **Rejected:** simultaneous resolution with conflict arbitration (complex, hard to explain to the model); fixed id order (favoritism in scarcity).

## D-015 — World rules and initial numbers
- **Date:** 2026-12-30
- **Status:** proposed (numbers expected to be tuned in M1)
- **Decision:** See the "Initial balance table" in `dev/ARCHITECTURE.md`. Summary: common village store (`food`, `wood`, `herbs`, each an integer, plus a list of tools with durability); villagers have `health` 0–100 and `hunger` 0–100; all production goes to the common store; tools are used automatically when available and wear out.
- **Reason:** A shared store makes the chain visible and keeps M1 small. Exact numbers are starting guesses to be validated by the M1 balance scenarios.
- **Rejected:** personal inventories in M1 (more state, no benefit until speech and theft exist in M3).

## D-016 — Ending and success conditions
- **Date:** 2026-12-30
- **Status:** proposed
- **Decision:** A run ends when (a) the configured number of days has passed → `completed`, or (b) no living, non-migrated villager remains → `collapse`, or (c) the request/token budget is exhausted → `budget`, or (d) the user interrupts. Outcome report at the end:
  - `collapse` — nobody left.
  - `survived` — at least one villager is alive and at least 50 % of the starting population is alive.
  - `prosperous` — all starting villagers alive, population ≥ starting, and food ≥ 2 days of need.
  On `gentle`, `collapse` is impossible because nobody dies or leaves.
- **Reason:** A survival sim has no win button; these three labels give runs a comparable outcome without rewarding any behaviour.
- **Rejected:** a score (tempts tuning toward one play style); open-ended runs without an end (hard to compare, unbounded cost).

## D-017 — Budget: per-run request and token limits with graceful stop
- **Date:** 2026-12-30
- **Status:** proposed
- **Decision:** `[llm] max_requests = 800` and `max_tokens = 1_000_000` per run (config). Every attempt, including retries and schema retries, counts. Before a call that would exceed a limit, the engine ends the run gracefully as `budget`, writes `usage.json` and prints the usage report: requests sent, retries, prompt tokens, completion tokens, calls by purpose, invalid outputs, safe defaults used.
- **Reason:** A hard ceiling on credits; a default 30-day run fits in 800 requests with headroom for retries.
- **Rejected:** stopping silently mid-turn; falling back to the mock policy when the budget runs out (changes behaviour invisibly).

## D-018 — Tests: stdlib `unittest`, stub HTTP server, no real API calls
- **Date:** 2026-12-30
- **Status:** proposed
- **Decision:** All tests use `unittest` and run offline: `python -m unittest discover -s tests -v`. The EVREN provider is tested against a local `http.server` stub (200, 429-then-200, 5xx, 401, malformed body, timeout). A recorded `llm.jsonl` fixture is used for replay tests. Real API calls happen only in an explicit manual smoke run.
- **Reason:** No dependency to install; no credits spent by tests.
- **Rejected:** `pytest` (not installed; can be adopted later if the user prefers); live API tests in CI.

## D-019 — Run artifacts under `runs/`
- **Date:** 2026-12-30
- **Status:** proposed
- **Decision:** `runs/<YYYYMMDD-HHMMSS>-<seed>-<provider>/` holds `meta.json`, `events.jsonl`, `llm.jsonl`, `usage.json`. `runs/` is gitignored. JSONL files are written with `\n` line endings and UTF-8 regardless of platform.
- **Reason:** Self-contained, easy to diff, easy to zip and share. Consistent bytes matter because request hashes are verified on replay.
- **Rejected:** a database (overkill); a single monolithic log file (harder to parse).

## D-020 — Memory and relationships model (M3)
- **Date:** 2026-12-30
- **Status:** proposed
- **Decision:** Each villager keeps a `MemoryEntry` list (`day`, `turn`, `kind`, `text`, `about`, `source`, `salience`). `source` is `self`, `seen`, or the id of the villager who told them — told information is stored as hearsay and never as fact. Recall for a prompt: the most recent entries plus the most salient older ones within a fixed token budget; entries older than the recent window are compressed into `summary` entries by an LLM call at day's end (budgeted; deterministic fallback if the budget is exhausted). Relationships are directed: `trust` −100..100 and `resentment` 0..100 per ordered pair, starting at 0, changed only by explicit rule-based updates in code (e.g. healed +trust, harmed +resentment), summarized as words and numbers in prompts. Full rule list is fixed at the start of M3.
- **Reason:** Keeps prompts small and cheap; makes gossip, lies and grudges traceable to concrete entries.
- **Rejected:** giving the full history to the model (cost); free-form LLM-edited relationship numbers (unbounded and hard to test).

## D-021 — Ownership, speech and conflict actions (M3)
- **Date:** 2026-12-30
- **Status:** proposed
- **Decision:** M1–M2: everything is held in the common store. M3 adds a personal `satchel` per villager and two actions: `take` (move resources from the store to own satchel — theft if witnessed) and `give` (move from own satchel to a villager or back to the store). The `talk` action and the optional public `say` on any action are valid from M2 for logging; their memory and relationship effects arrive in M3. There are no engine-level penalties for taking; consequences come only from what others perceive and how they react.
- **Reason:** Conflict and generosity should be possible choices, not scripted ones.
- **Rejected:** banning theft in code (removes a legitimate source of conflict); punishing theft automatically (scripted outcome).

## D-022 — 2D view technology (M5)
- **Date:** 2026-12-30
- **Status:** deferred — decide at the start of M5
- **Options to weigh then:** `tkinter` Canvas (stdlib, zero install), `pygame` (third-party, needs approval), or a browser view served by stdlib `http.server`. The view reads `events.jsonl` (replay) and never imports engine internals.
- **Reason:** Not needed now; the choice depends on what looks best for a grid map with a log panel.
