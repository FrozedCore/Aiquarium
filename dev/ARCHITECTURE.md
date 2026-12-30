# Aiquarium — Architecture

Status: M1 is being built. Decision numbers refer to `dev/DECISIONS.md`. Where this file and a decision disagree, the decision wins.

## 1. Overview

```
        config.toml (runtime)       presets/<name>.toml (game setup)       .env (secret)
                 │                            │
                 ▼                            ▼
   cli.py ──► config.py ──► presets.py ──► sim/engine.py ◄──── llm/base.py (LLMProvider)
   (run, replay, presets,      │                │                 ├── mock.py    (rule policy, offline, default)
    run --custom → wizard)     │                │                 ├── evren.py   (EVREN HTTP, M2)
                               ▼                │                 └── replay.py  (serves llm.jsonl, no API)
              world/  model · population · actions · rules · perception(M3) · crises(M4)
                                                │
                                                ▼  Event stream (sim/events.py)
                                    ┌───────────┴───────────┐
                                    ▼                       ▼
                             sim/runlog.py            ui/terminal.py (M1) · ui/view2d.py (M5)
                        runs/<id>/{meta,events,llm,usage}
```

- **`config.toml`** holds runtime settings only (LLM provider, endpoint, model, pacing, retries, budget caps, default preset, runs dir).
- **`presets/<name>.toml`** holds the whole game setup (days, turns, population, professions, starting store, yields, night rules, difficulty, ending rules). Every game number comes from the preset; the engine hardcodes none (D-024).
- **Engine** owns the loop; **World** is dataclasses plus pure functions (never calls an LLM, never prints); **LLM layer** handles parsing, retry, budget and logging; **UI** only consumes events. Nothing under `world/`, `agents/`, `llm/`, `sim/` may import `ui/` (enforced by a test).

## 2. Package layout (D-025)

```
Aiquarium/
├── CLAUDE.md  .gitignore  .env.example  config.toml  pyproject.toml
├── dev/  GOALS.md DECISIONS.md ARCHITECTURE.md ROADMAP.md STATE.md NOTES.md
├── presets/  default.toml gentle.toml harsh.toml famine.toml small_band.toml crowded.toml
├── src/aiquarium/
│   ├── __init__.py        __version__
│   ├── __main__.py        python -m aiquarium
│   ├── cli.py             run | replay | presets   (+ quota M2, inspect M3, view M5)
│   ├── config.py          LLMConfig, BudgetConfig, Config, load_config(), resolve_budget()
│   ├── presets.py         Preset dataclasses, load/save/list, validate, TOML dump, to/from dict
│   ├── setup_wizard.py    interactive custom setup → Preset (optionally saved as a preset)
│   ├── chronicler.py      (D-029) observer-only daily summary: compute_day_facts(), render_day_summary() (tr/en), Chronicler
│   ├── rng.py             derive_rng(seed, *labels)
│   ├── world/
│   │   ├── model.py       WorldState, Village, Villager, Personality, Relationship, MemoryEntry
│   │   ├── population.py  names, personalities, profession assignment, create_world()
│   │   ├── actions.py     extract_json(), validate_action(), apply_action(), ActionError
│   │   ├── rules.py       daily_need(), night_resolution(), apply_damage(), evaluate_outcome()
│   │   ├── perception.py  (M3) who perceives which event → memory entries
│   │   └── crises.py      (M4) drought, fire, epidemic, winter
│   ├── agents/
│   │   ├── prompt.py      build_policy_view(), build_action_request(), PROMPT_VERSION
│   │   └── memory.py      (M3) append, recall within budget, summarize
│   ├── llm/
│   │   ├── base.py        LLMMessage, LLMRequest, LLMResponse, LLMProvider protocol, ProviderError
│   │   ├── parsing.py     choose_action(): call → validate → 1 schema retry → safe default `rest`
│   │   ├── mock.py        MockProvider (rule-based policy over the policy view)
│   │   ├── evren.py       (M2) EvrenProvider, load_dotenv(), fetch_quota(), fetch_models()
│   │   ├── replay.py      ReplayProvider, request_hash()
│   │   └── budget.py      UsageTracker, BudgetExceeded, usage report
│   ├── sim/
│   │   ├── engine.py      Engine: day/turn loop, budgeted calls, resolution, run artifacts
│   │   ├── events.py      Event dataclass, new_event()
│   │   └── runlog.py      RunLog writer/reader: meta.json, events.jsonl, llm.jsonl, usage.json
│   └── ui/
│       ├── terminal.py    TerminalUI: handle(event) → print
│       └── view2d.py      (M5)
└── tests/                 support.py + test_*.py (stdlib unittest, D-018)
```

## 3. Data model (`world/model.py`)

All state is JSON-serializable. Ids are stable strings: villagers `v01`…`v12` (in creation order).

```python
@dataclass
class Personality:
    temperament: list[str]   # 2 adjectives
    values: list[str]        # 2 values
    fear: str
    hidden_goal: str         # never shown to other villagers

@dataclass
class Relationship:          # directed: owner → other (M3)
    trust: int = 0           # -100 .. 100
    resentment: int = 0      # 0 .. 100

@dataclass
class MemoryEntry:           # M3
    id: int
    day: int
    turn: int                # 0..n-1, or -1 for night
    kind: str                # self_action | observed | speech_heard | told | summary
    text: str
    about: list[str]
    source: str              # "self" | "seen" | "<villager id who told me>"
    salience: int = 1        # 1..5

@dataclass
class Villager:
    id: str
    name: str
    professions: list[str]   # 1–2 profession names
    skills: dict[str, int]   # profession name → 0..primary_skill
    health: int = 100        # 0..100
    wounds: int = 0          # part of health lost to injuries; the only part a healer can restore (D-030)
    hunger: int = 0          # 0..100 (100 = starving)
    satchel: dict[str, int]  # M3: personal holdings; empty until then
    alive: bool = True
    left: bool = False       # migrated away
    hungry_days: int = 0     # consecutive nights ended at hunger 100
    sick: bool = False       # M4
    location: str = "village"  # M3 assigns action sites
    personality: Personality
    relationships: dict[str, Relationship] = field(default_factory=dict)
    memories: list[MemoryEntry] = field(default_factory=list)

@dataclass
class Village:
    name: str
    store: dict[str, int]    # resource name → amount (from preset starting_store)
    tools: list[int]         # remaining durability of each tool

@dataclass
class WorldState:
    seed: int
    starting_population: int
    day: int = 1             # 1-based
    turn: int = 0            # turn index; -1 during night / day-level events
    villagers: list[Villager]
    village: Village
    events_count: int = 0    # next event seq
    ended: bool = False
```

Helper methods: `state.villager(id)`, `state.living()` → `[v for v in villagers if v.alive and not v.left]`.

## 4. Presets — the data-driven game setup (D-024)

A preset is a self-contained TOML file. `presets.py` loads it strictly (unknown keys are an error), validates it and turns it into dataclasses; `dump_preset()` writes the same text back (round-trip tested). `load_preset(name_or_path)` looks for a file path first, then `presets/<name>.toml` in the working directory, then in the repository's `presets/` directory.

```toml
name = "default"
description = "The baseline village."
[run]            days = 30 · seed = 42 · turns = ["morning", "afternoon", "evening"]   # len(turns) = turns per day
[population]     count = 6 · professions = [...] · repeat_order = [...] · primary_skill = 3 · secondary_skill = 2
[world]          starting_store = { food = 30, wood = 24, herbs = 8 } · starting_tools = 2 · tool_durability = 8 · injury_damage = 15 · hunger_work_penalty = 1.0
[world.night]    food_resource = "food" · food_per_person = 4 · hunger_fed_recovery = 25 · hunger_unfed_penalty = 50 · health_recovery_when_rested = 3
                 wood_resource = "wood" · wood_per_person = 2.0 · cold_damage = 8 · spoilage = { food = 0.25, herbs = 0.25 }
                 hunger_harm_at = 50 · hunger_harm_damage = 5 · sharing = "roll_order"   (roll_order | equal | hungriest_first | random)
[difficulty]     death_enabled = true · health_floor = 0 · food_consumption_multiplier = 1.0 · starvation_damage = 15
                 migration_hungry_days = 4 · crisis_chance_per_day = 0.08 · crisis_severity_multiplier = 1.0 · starting_resources_multiplier = 1.0
[actions.<name>] kind + kind-specific fields (below)
[ending]         fallback_label = "collapsed" · [[ending.outcomes]] label, min_survivors_fraction, min_food_days
```

**Action kinds** (mechanics live in `world/actions.py`; names and numbers come from the preset):

| kind | fields | behaviour |
|---|---|---|
| `produce` | skill, resource, base, per_skill, tool_multiplier, injury_chance | yield = round_half_up((base + per_skill × skill) × (tool_multiplier if a tool is used else 1) × (1 − `hunger_work_penalty` × hunger/100)); adds to the store. A tool is used automatically when `tool_multiplier ≠ 1`, the yield is positive and a tool exists (lowest remaining durability first; −1 durability; breaks at 0). |
| `craft_tool` | skill, min_skill, costs, injury_chance | needs skill ≥ min_skill and the costs in the store; deducts costs (store→tool_pool); adds one tool with `world.tool_durability`. |
| `heal` | skill, min_skill, costs, base, per_skill | needs skill ≥ min_skill, costs, a living target (self allowed) **with wounds**; restores min(round_half_up(base + per_skill × skill), target.wounds, 100 − health) health and reduces wounds by the same amount. A target with no wounds cannot be healed (fails, no cost): hunger and cold damage are not wounds (D-030). |
| `rest` | health_gain | health + health_gain, capped at 100. |
| `talk` | — | params: `target` (living villager ≠ self) and a non-empty `say`. |
| `idle` | — | nothing. |

- **Injury**: after a successful `produce`/`craft_tool`, roll `derive_rng(seed, "injury", day, turn, villager_id).random() < injury_chance` → health − `world.injury_damage` (cause `injury`) and the same amount is added to `wounds` (capped at health).
- **Damage helper** `apply_damage()`: if `death_enabled`: health −= damage, dead at ≤ 0; else `health = max(health_floor, health − damage)`.
- **Insufficient costs / skill too low** → the action fails this turn (`villager_acted` outcome `ok: false` with a reason), no other effect.
- **`say`** on any non-talk action is public speech (`speech` event with `public: true`); for `talk` it is private to the target.
- The default preset's action catalogue is in D-024 (farm, gather_wood, gather_herbs, craft_tool, heal, rest, talk, idle). Validation rejects `take`/`give` until M3.

**Profession assignment** (`world/population.py`, parameters from the preset): professions are handed out round-robin to villagers 0..count−1 (so with count < len(professions) the first villagers get a second profession); villagers beyond `len(professions)` take professions from `repeat_order` (cycling). The first profession a villager receives gets `primary_skill`, a second one `secondary_skill`, everything else 0.

**Night resolution** (`world/rules.py`, values from the preset, D-030), after the last turn of the day:
1. **Meal.** `need = max(1, ceil(alive × food_per_person × food_consumption_multiplier))`; one person's share costs `need / alive` units. If `store[food_resource] ≥ need`: deduct `need`, everyone is fed. Else the preset's `sharing` policy decides (the same shortage is shared differently):
   - `roll_order` (default): full shares to the first villagers in the roll (v01, v02, …); the same tail goes without every night.
   - `hungriest_first`: full shares to the hungriest villagers (tie: id).
   - `random`: full shares in `derive_rng(seed, "night-meal", day)` order (the old nightly rotation).
   Full-share policies feed `k = min(alive, available × alive // need)` villagers at a cost of `ceil(k × need / alive)` units; leftovers stay in the store. `equal`: everyone eats the same fraction f = available/need of a share (nobody counts as fed or unfed; `food_used = available`).
2. **Hunger.** Fed → `max(0, hunger − hunger_fed_recovery)`; unfed → `min(100, hunger + hunger_unfed_penalty)`; `equal` → `hunger += round_half_up((1−f)·unfed_penalty − f·fed_recovery)`, clamped. With the defaults (+50 / −25) missing meals outweigh what one meal recovers: a villager fed less than 2/3 of nights drifts toward starvation.
3. **Firewood** (when `wood_per_person > 0`). `need = max(1, ceil(alive × wood_per_person))` units of `wood_resource` are burned; on a shortfall everything left is burned and every living villager takes `cold_damage` (cause `cold`).
4. **Health.** Fed (or `equal` with hunger 0) and `hunger == 0` and `health < 100` → + `health_recovery_when_rested` (cap 100); this natural recovery also mends wounds. Then hunger damage: `hunger == 100` → `starvation_damage` (cause `starvation`); else `hunger ≥ hunger_harm_at` → `hunger_harm_damage` (cause `hunger`). Cold/hunger damage never adds wounds.
5. **Migration.** `hungry_days` += 1 if the night ends at hunger ≥ 100, else 0; at `migration_hungry_days` (if > 0) the villager leaves at dawn (reason `hunger`).
6. **Spoilage.** For each entry of the `spoilage` table: `lost = min(stock, round_half_up(stock × fraction))` rots.
7. Emit `night_resolved` (payload: day, need, food_used, resource, fed, unfed, sharing, hunger, health_changes, firewood {resource, need, used, shortfall}, spoilage), then per villager any `health_changed` (reason `rested` | `cold` | `hunger` | `starvation`), `villager_died` (cause `cold` | `hunger` | `starvation` | `injury`), `villager_left`; then the engine emits `day_ended` and advances the day.

**Outcome** (`evaluate_outcome`): `fraction = alive / starting_population`; `food_days = store[food_resource] / need(alive)` (0 if nobody is alive). The first rule in `ending.outcomes` whose `min_survivors_fraction` and `min_food_days` are both met wins; otherwise `ending.fallback_label`. Run end reasons: `completed`, `collapse` (nobody left), `budget`, `interrupted`.

**Starting world**: `store = round_half_up(starting_store × starting_resources_multiplier)`, `tools = [tool_durability] × (round_half_up(starting_tools × multiplier), at least 1 if starting_tools > 0)`. `round_half_up(x) = floor(x + 0.5)`.

**Shipped presets** (`presets/`, D-030): `default` (the numbers above; D-030 table) · `gentle` (no death, floor 10, consumption ×0.5, no migration, no crises, start ×1.5, spoilage 0.1, firewood 1.0, cold 5) · `harsh` (consumption ×1.2 → need 29 of 30, starvation 25, migration 2 nights, crisis 0.20, severity ×1.5, start ×0.75) · `famine` (blighted harvest: `farm` per_skill 0.25, no tool bonus → 1 food per action; starvation 20, migration 3 nights, start ×0.5, crisis 0.15) · `small_band` (population 4, 20 days) · `crowded` (population 12, farm per_skill 1.0, wood_per_person 3.0).

**Balance report** (`scripts/balance_report.py`): mock provider only, no logs written; runs `--seeds N` consecutive seeds for "all working" and each profession idle in turn and prints outcomes, end stores and the **harm day** (= first day of visible suffering: unfed, firewood shortfall, hunger/starvation damage, cold, death, departure, tools = 0, food = 0 at day end, or end-of-day health deficit ≥ 30). The rebalanced defaults: cooperating 20/20 survived, 0/20 harmed ≤ 10 days; every idle profession 20/20 harmed ≤ 10 days (farming, woodcutting, smithing collapse; healing, foraging erode health); a sustained 40 % shortage (consumption ×1.75) collapses 20/20 with the first loss on day 7.

**Custom setup** (`setup_wizard.py`, `python -m aiquarium run --custom`): prompts start from a base preset (default `default`), validate each answer, then offer to save the result to `presets/<name>.toml` (refusing to overwrite a file without confirmation) before the run starts. The wizard is pure input/output functions with injected `ask`/`say` callables, so tests drive it with scripted answers.

## 5. Turn and day flow (`sim/engine.py`)

```
Engine(preset, llm_config, budget, provider, seed, runs_dir, ui).run():
  state = create_world(preset, seed)                    # rng: derive_rng(seed, "world")
  run_id = YYYYMMDD-HHMMSS-<seed>-<provider>
  meta = {run_id, started_at, seed, code_version, prompt_version, python, provider, preset: preset.to_dict(), llm: {...}, budget: {...}}
  log  = RunLog.create(runs_dir, run_id, meta)
  emit run_started, world_created (villager roster)
  for day in 1..days:
    emit day_started
    for turn in 0..len(turns)-1:
      emit turn_started {name: turns[turn]}
      order = living, non-left ids sorted, shuffled by derive_rng(seed, "turn-order", day, turn)
      for vid in order:
        events = _act(state, vid, day, turn)            # choose action, apply effects; emit each
      if state.living() is empty → finish("collapse")
    events = night_resolution(state, preset, day)       # emit each
    emit day_ended {alive, store, tools}
    if state.living() is empty → finish("collapse")
  finish("completed")
  # BudgetExceeded → finish("budget"); ProviderError → finish("error") after printing a clear message
finish(reason): outcome = evaluate_outcome(state, preset) (fallback "collapsed"), write usage.json, emit run_ended
```

`_act(state, vid, day, turn)`:
1. `req = build_action_request(state, villager, preset, day, turn, max_tokens, temperature)` (see §8).
2. `choose_action(...)` (`llm/parsing.py`): loop attempt 0 … `schema_retries` (default 1): `usage.check()` → `provider.complete(req)` → `usage.add(resp, purpose, attempt)` → write an `llm.jsonl` record (request hash, messages, response, valid, error) → `validate_action(extract_json(resp.text), state, preset, actor_id)`. On success return the `Action`. On failure emit `action_invalid`, and for a retry call `with_retry_feedback(req, resp.text, error)` (appends the bad reply and a user message carrying the error). After the last failure: `usage.safe_defaults += 1`, emit `safe_default`, return `Action("rest", {}, None)`.
3. `apply_action(...)` → events.

`ProviderError` (transport/auth, M2) is raised by the provider after its own retries; the engine lets it abort the run with reason `error` and still writes the usage report.

## 6. RNG and determinism

- `derive_rng(seed, *labels) -> random.Random(f"{seed}|" + "|".join(map(str, labels)))`. String-seeded `Random` uses SHA-512 internally → stable across runs and platforms.
- Independent streams: `world`, `turn-order`, `night-meal`, `injury`, `crisis`, `crisis:<name>`. A change in one subsystem does not reshuffle another.
- Never use the global `random` module, `time`, `set` iteration order or `hash()` inside rules. Sort before shuffling. `datetime` only for run ids / `meta.json` timestamps; `latency_ms` only in logs.

## 7. LLM layer

```python
@dataclass(frozen=True) class LLMMessage: role: str; content: str
@dataclass class LLMRequest:
    messages: list[LLMMessage]; max_tokens: int; temperature: float
    purpose: str                 # "action" | "memory_summary" (M3)
    villager_id: str | None
    meta: dict                   # NOT sent to the API: mock policy view, logging context
@dataclass class LLMResponse:
    text: str; prompt_tokens: int; completion_tokens: int
    model: str; finish_reason: str | None; latency_ms: int; estimated: bool = False
class LLMProvider(Protocol):
    name: str; model_name: str
    def complete(self, request: LLMRequest) -> LLMResponse: ...
```

- **MockProvider** (`mock.py`): deterministic priority policy over `request.meta["view"]`; returns canonical JSON text so parsing/validation is exercised identically. Token counts are estimated (`len//4`) and flagged `estimated: true`. Optional constructor args (for scenario tests): `inactive_professions` (those villagers only ever rest) and later `talkers`. Policy order: (1) own health below 40 → `rest`; (2) food emergency (`store[food] < 2 × daily_need`) and I can produce food → best food action; (3) healer duty: lowest-health villager below 90 → `heal` if herbs available, else gather the herb the heal costs; (4) smith duty: `craft_tool` while `len(tools) < tool_target` (number of living villagers for whom a tool raises output) and wood is available, else gather wood if able; (5) profession default: best produce action for my primary profession (forager gathers herbs only while the herb stock is below 10, otherwise rests); (6) `rest`.
- **EvrenProvider** (`evren.py`, M2, D-027): `POST {base_url}/chat/completions`, `Authorization: Bearer <EVREN_API_KEY>`, body `{model, messages, temperature, max_tokens}` (+ `reasoning_effort` when configured; dropped with one retry if the API answers 400). Strictly sequential; `request_delay_s` (default 5.0) sleep between requests; on 429 honor `Retry-After`, else exponential backoff 1/2/4 s + jitter (cap 30 s); at most `max_transport_retries` (3). 401/403 → `ProviderError` with a clear message; 403 `terms_not_accepted` → message explaining how to read the terms at `GET {base_url}/terms/text` (never accepted automatically). Key scrubbed from every exception/log. `fetch_quota()` → `GET {base_url}/quota`; `fetch_models()` → `GET {base_url}/models`.
- **ReplayProvider** (`replay.py`): serves recorded responses from `llm.jsonl` in order; `request_hash = sha256(canonical JSON of messages, max_tokens, temperature)`; mismatch → `ReplayMismatch`.
- **UsageTracker** (`budget.py`): `check()` before every request (raises `BudgetExceeded`), `add(resp, purpose, attempt)` after; counters: requests, retries_transport, retries_schema, safe_defaults, prompt/completion tokens, by_purpose. `resolve_budget(settings, calls)` (D-023): `calls = population × days × (turns_per_day + 1)`; `"auto"` → `max_requests = 3 × calls + 50`, `max_total_tokens = 6000 × calls`. `usage.json`: `{"provider","model","requests","retries_transport","retries_schema","safe_defaults","prompt_tokens","completion_tokens","total_tokens","by_purpose":{...},"budget":{"max_requests","max_total_tokens","exhausted"}}`.

## 8. Run artifacts (D-019) and events

`runs/<YYYYMMDD-HHMMSS>-<seed>-<provider>/` (suffix `-2`, `-3`… if the directory exists):

- `meta.json`: `run_id`, `started_at` (UTC ISO), `seed`, `code_version`, `prompt_version`, `python`, `provider`, `model`, `preset_name`, `preset` (full dict → replay does not depend on the preset file any more), `llm` (`temperature`, `max_tokens`, `schema_retries`, `awareness`), `budget` (resolved ints), `chronicler` (`enabled`, `language`).
- `summaries/day_NN.md`: the chronicler's daily summary (facts + narrative section), written after each day when the chronicler is enabled (D-029).
- `events.jsonl`: `{"seq", "day", "turn", "type", "actor", "payload"}` (`turn = -1` for night/day-level events, `day = 0` for run-level).
- `llm.jsonl`: `{"seq", "day", "turn", "villager", "purpose", "attempt", "request_hash", "messages", "temperature", "max_tokens", "response": {"text","prompt_tokens","completion_tokens","model","finish_reason","latency_ms","estimated"}, "valid", "error"}`.
- `usage.json`: the usage report.

Event types (M1): `run_started`, `world_created` (villagers: id, name, professions, skills; store; tools), `day_started`, `turn_started` (name), `villager_acted` (villager, name, action, params, say, outcome), `action_invalid` (villager, attempt, error), `safe_default`, `store_changed` (resource, delta, before, after, reason), `tool_broken` (tools_left), `tool_crafted` (tools_left), `injured` (damage, health), `health_changed` (villager, delta, health, reason), `speech` (from, to, text, public), `night_resolved` (day, need, food_used, fed, unfed, hunger, health_changes), `villager_died` (villager, cause), `villager_left` (villager, reason), `day_ended` (day, alive, store, tools), `run_ended` (reason, outcome, days_completed, alive, dead, left, store, tools). M3 adds `memory_summary`; M4 adds crisis events.

Replay (`python -m aiquarium replay <run_id|path>`): read `meta.json`; rebuild the preset with `preset_from_dict(meta["preset"])` and the LLM settings from `meta["llm"]`; run the engine with `ReplayProvider(run.llm_records)`; compare every emitted event with `events.jsonl`; print `REPLAY OK (N events)` or the first difference and exit 1. No new run directory is created.

## 9. Prompts (`agents/prompt.py`)

- M1: `build_policy_view(state, villager, preset)` → the dict in `request.meta["view"]` (villager, villagers, store, tools, food_resource, daily_need, tool_durability, actions, day, turn, turn_name). Minimal messages: a system message from `system_prompt(name, awareness)` + a one-line user message. `PROMPT_VERSION = "m1-prompt-2"`.
- **Awareness (D-028, `[llm] awareness`, default `"unaware"`):** `system_prompt()` has two framings. `unaware` stays fully in-world — the prompt never contains simulation, game, turn, round, score, scenario, roleplay, model, AI, player, computer, program or virtual (word-boundary test over every villager of every shipped preset). `aware` says the villager is a character in an AI simulation / game run by a computer program and that other villagers are driven by AI models. The JSON output contract (`{"action", "params", "say"}`) is required in both. Only the system message differs; the user message and policy view are identical, so same-seed runs differ only by awareness. The value is stored in `meta.json` (`llm.awareness`) and read back by replay.
- M2: versioned system template (neutral rules + action catalogue generated from the preset + JSON output contract, in both awareness framings) and user message sections **You / The village / What you remember (M3) / Relationships (M3) / This turn**. `PROMPT_VERSION = sha256(system template)[:12]`, stored in `meta.json`. No sentence may push toward cooperation or conflict.

## 10. Memory, perception, speech (M3 sketch — settled at M3 start, D-020/D-021)

- **Locations**: action site map (produce resource → site, craft → smithy, heal → healer's hut, rest → home). Observers of an event = living villagers whose turn location equals the actor's, plus the actor. `talk` is heard only by its target; `say` by everyone at the site. Store totals are public. Night results are private (own meal/health); deaths and departures are public at dawn.
- **Memory**: `perception.py` appends entries after each turn; recall capped by token budget; end-of-day LLM summary (`purpose="memory_summary"`) when new entries ≥ threshold, deterministic fallback if the budget is exhausted.
- **Hearsay**: everything heard is stored with `source=<speaker>`; nothing told is stored as fact.
- **Relationships**: rule-based updates only: healed by X → trust +10; received `give` from X → trust +8; witnessed X `take` → resentment +15, trust −10. Clamped to range.
- **Satchel**: `take` (store → own satchel, 1..3) and `give` (satchel → villager or store, 1..3).
- **Sharing proposal for M3 (D-030, not yet approved)**: the code's nightly `sharing` rule is replaced by villager decisions at dusk — eat at the common hearth, take rations into a satchel, give from it, or steal unnoticed. Code only enforces quantities and resolves the night from satchels first, then the common store; nobody is rotated by code.

## 11. Crises (M4 sketch)

At day start, not before day 4, only if none is active: `derive_rng(seed, "crisis", day).random() < crisis_chance_per_day` → seeded choice of crisis for 3–5 days (fire one-shot). `--crisis <name>` forces one for demos and tests.

| crisis | effect |
|---|---|
| drought | food-producing actions × 0.25, herb producing × 0.5 |
| winter | farm-type actions disabled, herbs × 0.25, `food_consumption_multiplier` × 1.5, heating `ceil(alive / 2)` wood per night (shortfall: every villager −5 health) |
| fire | destroys round-half-up 50 % of wood and food; each tool has a seeded 50 % chance to break |
| epidemic | one villager falls sick; each night a sick villager infects co-located villagers with seeded probability; sick: health −6/night; `heal` cures; natural recovery after 5 days |

Villagers learn only observable signs (dry fields, cold, smoke, coughing), never hidden numbers.

## 12. UI

- **TerminalUI (M1)**: `handle(event)` prints one human line per event, grouped by day and turn; registers names from `world_created`. `--quiet` prints only day summaries and the final report. Ends with the usage report block.
- **2D view (M5)**: reads `events.jsonl` of a finished run (or tails a live one); grid map, villager tokens, store HUD, log panel, play/pause/step/speed. Technology deferred (D-022).

## 13. Testing (D-018)

`python -m unittest discover -s tests -v` (stdlib only, offline, no real API calls).

- **Unit**: rng; config + budget resolution; presets (all shipped presets load/validate, dump→load round trip, unknown key rejected, invalid values rejected, spoilage/sharing/firewood/harm fields validated); population for every N in 3..12 (every profession covered, ≤ 2 professions per villager, skill values, determinism); extract_json (plain, fenced, prose, smart quotes, trailing commas, junk); validate_action (unknown action, bad target, dead target, talk without say, oversize say, extra keys); yields, hunger work penalty (×0.5 at hunger 50, nothing and no tool at 100), tool wear and breakage, tool_multiplier 1.0 consumes nothing; injury (chance 0 / 1.0 / seeded determinism, adds wounds); craft costs and failure reasons; heal mends wounds only (partial, capped, fails on hunger/cold damage without cost); rest cap; death vs health floor; night resolution (meal, hunger accumulation, hunger harm tier at `hunger_harm_at`, starvation at 100, firewood burn + cold shortfall, spoilage, migration counter, the four sharing policies: `roll_order` feeds the roll head and starves the same tail, `hungriest_first`, `random` seeded, `equal` accumulates); outcome rules; mock policy decisions (healer works on wounds, idle villagers forage in a shortage); budget accounting; run log round trip.
- **Engine**: same-seed runs give byte-identical `events.jsonl`; replay reproduces events with zero provider calls; tampered `llm.jsonl` → `ReplayMismatch`; invalid output → exactly one schema retry then `rest`; budget exhaustion → reason `budget` + usage report; collapse detection.
- **CLI**: `presets` lists all; `run --provider mock --days 1 --quiet` exits 0 and writes a run dir; `replay` exits 0 on a fresh run; `run --provider evren` exits with the M2 message; wizard with scripted answers returns a modified preset and can save it.
- **Scenarios** (`test_scenarios.py`, rebalanced defaults): the default 30-day mock run is tight — `survived` (never `prosperous`), 6 alive, food ≤ 2 days of need, wood ≤ 80, no harm in the first 10 days; the other shipped presets complete (`gentle` prosperous, `harsh`/`small_band`/`crowded` survived); **every profession idle in turn is visibly harmed within 10 days**: farming / woodcutting / smithing idle collapse the village, healing and foraging idle erode health (0 heals, health deficit ≥ 30 within 10 days) while all six survive; a sustained ~40 % shortage (consumption ×1.75) collapses with a death or departure well before day 30; chronic underfeeding (seed 15, consumption ×1.5) shows mild hunger harm then starvation, leaves or deaths, and hunger-halved farm yields; `gentle` + total scarcity → nobody dies or leaves, health never below floor 10; the same scarcity with death enabled → `collapsed`; `famine` → `collapsed` with departures. `scripts/balance_report.py` runs the same checks over many seeds.
- **Prompts** (`test_prompt.py`): unaware prompts contain none of the forbidden meta-words for every villager of every shipped preset; aware prompts say "simulation"; both carry the JSON contract; only the system message differs between modes.
- **Chronicler** (`test_chronicler.py`): `compute_day_facts` on synthetic logs (store/tools carry-over, production/spending aggregation with seqs, injuries, failed actions, night meal, starvation, deaths, departures, end state, mid-day collapse without `day_ended`); render snapshots in tr and en; `Chronicler.end_day`; engine writes `summaries/day_NN.md`, calls `ui.day_summary`, records `meta.chronicler`; same-seed runs with and without a chronicler are byte-identical (observer only); CLI `--no-chronicler`, `--language`, `summarize` rebuilds from `events.jsonl`.
- **Core independence**: AST scan of `world/`, `agents/`, `llm/`, `sim/` for imports of `aiquarium.ui` / `ui` → none, and for imports of the `chronicler` → none (D-029: nothing it writes can reach a prompt).

## 14. Chronicler (D-029, observer only)

`aiquarium/chronicler.py` watches the event stream and writes a daily summary (`runs/<id>/summaries/day_NN.md` + terminal via `ui.day_summary(text)`).

- **Observer only**: the engine calls `chronicler.observe(event_dict)` for every emitted event and `chronicler.end_day(day)` after `day_ended` (also on a mid-day collapse). Nothing flows back: `world/`, `agents/`, `llm/`, `sim/` never import the chronicler, and same-seed runs with and without one are byte-identical.
- **Input**: the day's full event log — including the true state (store, tools, health, hunger, alive/dead/left, tracked from events) and every `speech` event (captured in `DayFacts.speech` for the M2 narrative).
- **Part 1 — facts (M1, code only, no LLM)**: `compute_day_facts(events) -> list[DayFacts]`; `render_facts(facts, language)`. Lines: store start → end with net change; tools start → end (crafted/broken); production per villager and resource; spending per villager/resource/action; the night meal (need, eaten, resource, fed, unfed); firewood (burned/needed, shortfall = the village could not keep warm); spoilage; night health (cold, weakened by hunger, starving, recovery); injuries; deaths; departures; failed actions; theft/gift/trade categories (rendered only when their events exist — M3); end-of-day state (alive/total, per-villager health/hunger). Every line cites the event ids it came from (`[#12, #13]`), and the section ends with the day's event range.
- **Part 2 — narrative (M2)**: an LLM call per day with the day's full log → short prose (who lied to whom, conflicts, alliances, relationship changes — lies and relationship analysis are detailed in M3); every claim cites event ids; uncertain cases are marked uncertain; a lie is a statement contradicting what the speaker actually knew. M1 renders a placeholder line.
- **Language & model**: `[chronicler] enabled = true`, `language = "tr"` (default; `"en"` supported), `model = ""` (narrative model, M2; empty = `[llm].model`). Labels live in a code catalogue (`_LABELS`). Summary output is deterministic for a given log and language.
- **Terminal safety**: `ui.terminal.print_safe()` prints Turkish natively on a console whose encoding supports it, and folds to ASCII on non-UTF-8 pipes/redirects (e.g. Git Bash on a cp1254 Windows box) so nothing is mojibake.
- **Off / later**: `[chronicler] enabled = false` or `run --no-chronicler`; `run --language tr|en`; `python -m aiquarium summarize <run_id|path> [--language tr|en] [--no-write]` rebuilds the summaries of a saved run from `events.jsonl` alone.
- **Schedule**: facts M1 · narrative M2 · lie detection, relationship analysis and theft/gift/trade facts M3.

## 15. What exists when

| Milestone | New modules |
|---|---|
| M1 | config, presets (+ presets/*.toml), setup_wizard, chronicler (facts), rng, world/{model,population,actions,rules}, agents/prompt (awareness framings), llm/{base,parsing,mock,replay,budget}, sim/{engine,events,runlog}, ui/terminal, cli (run, replay, summarize, presets), config.toml, pyproject.toml, .env.example |
| M2 | llm/evren (Bearer, pacing, Retry-After, reasoning_effort, terms/models/quota helpers), full agents/prompt, chronicler narrative, cli quota |
| M3 | world/perception, agents/memory, satchel + take/give, chronicler lies/relationships + theft/gift/trade facts, cli inspect |
| M4 | world/crises, sickness fields |
| M5 | ui/view2d, cli view |
