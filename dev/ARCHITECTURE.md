# AI Village — Architecture

Status: **proposed** (part of the M0 plan; nothing below is built yet). Decision numbers refer to `dev/DECISIONS.md`.

## 1. Overview

```
            config.toml + .env
                   │
                   ▼
   cli.py ──► config.py ──► sim/engine.py ◄──── llm/base.py (LLMProvider)
                                │                    ├── mock.py    (rule policy, offline, default)
                                │                    ├── evren.py   (EVREN HTTP, M2)
                                │                    └── replay.py  (serves llm.jsonl, no API)
                                ▼
              world/  model · population · actions · rules · perception(M3) · crises(M4)
                                │
                                ▼  Event stream (sim/events.py)
                    ┌───────────┴───────────┐
                    ▼                       ▼
             sim/runlog.py            ui/terminal.py (M1) · ui/view2d.py (M5)
        runs/<id>/{meta,events,llm,usage}
```

- **Engine** owns the loop and asks each villager's *agent* (prompt + provider) for one action per turn.
- **World** is plain dataclasses plus pure functions; it never calls an LLM and never prints.
- **LLM layer** turns a request into text and enforces parsing, retry, budget and logging.
- **UI** only consumes events. Nothing under `world/`, `agents/`, `llm/`, `sim/` may import `ui/` (enforced by a test).

## 2. Package layout (D-012)

```
Aiquarium/
├── CLAUDE.md  .gitignore  .env.example  config.toml  pyproject.toml     (M1)
├── dev/  GOALS.md DECISIONS.md ARCHITECTURE.md ROADMAP.md STATE.md NOTES.md
├── src/aivillage/
│   ├── __init__.py        __version__
│   ├── __main__.py        python -m aivillage
│   ├── cli.py             run | replay | quota(M2) | inspect(M3) | view(M5)
│   ├── config.py          Config dataclasses, PRESETS, load_config(), validation
│   ├── rng.py             derive_rng(seed, *labels)
│   ├── world/
│   │   ├── model.py       WorldState, Village, Villager, Personality, Relationship, MemoryEntry
│   │   ├── population.py  names, role assignment (D-004), personalities, create_world()
│   │   ├── actions.py     ACTION_SPECS, parse/validate model output, apply_action()
│   │   ├── rules.py       yields, tool use, injury, night_resolution(), death, migration
│   │   ├── perception.py  (M3) who perceives which event → memory entries
│   │   └── crises.py      (M4) drought, fire, epidemic, winter
│   ├── agents/
│   │   ├── prompt.py      build_action_request(), system prompt template, PROMPT_VERSION
│   │   └── memory.py      (M3) append, recall within budget, summarize
│   ├── llm/
│   │   ├── base.py        LLMMessage, LLMRequest, LLMResponse, LLMProvider protocol
│   │   ├── parsing.py     extract_json(), validate_action(), resolve_action() (1 retry → rest)
│   │   ├── mock.py        MockProvider
│   │   ├── evren.py       (M2) EvrenProvider, load_dotenv(), fetch_quota()
│   │   ├── replay.py      ReplayProvider
│   │   └── budget.py      UsageTracker, BudgetExceeded, usage report
│   ├── sim/
│   │   ├── engine.py      run(): day/turn loop, budgeted calls, resolution
│   │   ├── events.py      Event dataclass + EVENT type constants
│   │   └── runlog.py      RunLog writer/reader: meta.json, events.jsonl, llm.jsonl, usage.json
│   └── ui/
│       ├── terminal.py    TerminalUI: handle(event) → print
│       └── view2d.py      (M5)
└── tests/                 test_*.py (stdlib unittest, D-018)
```

## 3. Data model (`world/model.py`)

All state is JSON-serializable via `dataclasses.asdict`. Ids are stable strings: villagers `v01`…`v12`.

```python
@dataclass
class Personality:
    temperament: list[str]   # 2 adjectives, e.g. ["stubborn", "kind"]
    values: list[str]        # 2 values, e.g. ["family", "fairness"]
    fear: str                # e.g. "being forgotten"
    hidden_goal: str         # never shown to other villagers

@dataclass
class Relationship:          # directed: owner → other
    trust: int = 0           # -100 .. 100
    resentment: int = 0      # 0 .. 100

@dataclass
class MemoryEntry:           # M3
    id: int
    day: int
    turn: int                # 0..2, or -1 for night
    kind: str                # self_action | observed | speech_heard | told | summary
    text: str
    about: list[str]         # villager ids involved
    source: str              # "self" | "seen" | "<villager id who told me>"
    salience: int = 1        # 1..5

@dataclass
class Villager:
    id: str
    name: str
    professions: list[str]   # 1–2 of SKILLS
    skills: dict[str, int]   # SKILLS → 0..3
    health: int = 100        # 0..100
    hunger: int = 0          # 0..100 (100 = starving)
    satchel: dict[str, int]  # M3: personal holdings; empty until then
    alive: bool = True
    left: bool = False       # migrated away
    hungry_days: int = 0     # consecutive nights ended at hunger 100 (migration counter)
    sick: bool = False       # M4
    location: str = "village"  # M3 assigns action sites
    personality: Personality
    relationships: dict[str, Relationship] = field(default_factory=dict)
    memories: list[MemoryEntry] = field(default_factory=list)
    memory_summary_count: int = 0  # M3

@dataclass
class Village:
    name: str
    store: dict[str, int]    # food, wood, herbs (never negative)
    tools: list[int]         # remaining durability of each tool, e.g. [8, 5]

@dataclass
class WorldState:
    seed: int
    day: int = 1             # 1-based
    turn: int = 0            # 0 morning, 1 afternoon, 2 evening; -1 during night
    villagers: list[Villager]
    village: Village
    events_count: int = 0    # next event seq
    ended: bool = False
```

Constants: `SKILLS = ("farming", "woodcutting", "smithing", "healing", "foraging")`, `TURNS = ("morning", "afternoon", "evening")`, `RESOURCES = ("food", "wood", "herbs")`.

## 4. Turn and day flow (`sim/engine.py`)

```
run(config, provider, ui):
  state = create_world(config)                    # rng: derive_rng(seed, "world")
  log   = RunLog.create(run_id, meta)             # runs/<id>/
  usage = UsageTracker(max_requests, max_tokens)
  emit(run_started)
  for day in 1..config.run.days:
    emit(day_started)
    for turn in 0..2:
      emit(turn_started)
      order = living, non-left ids sorted, shuffled by derive_rng(seed, "turn-order", day, turn)
      for vid in order:
        req  = build_action_request(state, vid, config)
        act  = resolve_action(provider, req, state, usage, log)   # validate; 1 retry; else rest
        for ev in apply_action(state, act, day, turn): emit(ev)
      if no villager alive and not left: finish("collapse")
    for ev in night_resolution(state, day): emit(ev)              # rng: derive_rng(seed, "night", day)
    if day == config.run.days: finish("completed")
  # BudgetExceeded is caught in finish(): reason="budget"
  write usage.json; emit(run_ended); print usage report
```

`finish()` computes the outcome per D-016 and writes `run_ended` last.

## 5. Actions and initial balance table (D-014, D-015)

Model output: `{"action": "<name>", "params": {...}, "say": "<optional, ≤300 chars>"}`. Unknown top-level keys or params → invalid. `say` is public speech; `talk` additionally requires `target` and a non-empty `say`.

| action | params | requires | effect (skill s = 0..3) |
|---|---|---|---|
| `farm` | — | — | +food: `(1 + s) × (2 if tool used else 1)` |
| `gather_wood` | — | — | +wood: `(1 + s) × (2 if tool used else 1)` |
| `gather_herbs` | — | — | +herbs: `1 + s` (no tool bonus) |
| `craft_tool` | — | smithing ≥ 1, wood ≥ 2 | wood −2 → one tool with durability 8 |
| `heal` | `target`: villager id | healing ≥ 1, herbs ≥ 1, target alive | herbs −1; target health `+10 + 8×s` (cap 100) |
| `rest` | — | — | health +5 (cap 100) |
| `talk` | `target`: villager id | living target ≠ self | speech to a listener (M2 logged; M3 memory/relationship effects) |
| `idle` | — | — | nothing |
| `take` (M3) | `resource`, `amount` 1..3 | store has enough | store → own satchel; theft unless unobserved |
| `give` (M3) | `target`: villager id or `"village"`, `resource`, `amount` 1..3 | satchel has enough | satchel → target's satchel or store |

- **Tool use is automatic**: for `farm` and `gather_wood`, if the store has a tool, the engine uses the one with the lowest remaining durability: output ×2, durability −1; at 0 the tool breaks (`tool_broken` event).
- **Injury**: every `farm`, `gather_wood`, `craft_tool` action has `injury_chance` (default 3 %, config `[world]`) of health −15 (`injured` event). RNG: `derive_rng(seed, "injury", day, turn, villager_id)`. Gives the healer steady work in M1.
- **Production destination**: the common store (D-015). Satchels are added in M3 (D-021).
- **Starting world** (normal preset, before the `starting_resources_multiplier`): store `food 18, wood 12, herbs 6`, 2 tools × 8 durability. All health 100, hunger 0. Multiplier applied with round-half-up (gentle: food 27, wood 18, herbs 9, 3 tools; harsh: 14, 9, 5, 2 tools… floor at 1 tool).
- **Night resolution** (after the evening turn), in order:
  1. Meal: `need = max(1, ceil(alive × food_consumption_multiplier))`. If `food ≥ need`: deduct, everyone fed. Else villagers eat in `derive_rng(seed, "night-meal", day)` order until the store is empty; the rest are unfed.
  2. Hunger: fed → `hunger = max(0, hunger − 40)`; unfed → `hunger = min(100, hunger + 35)`.
  3. Health: fed and `hunger == 0` and `health < 100` → +5 (cap 100). `hunger == 100` → `−starvation_damage`. If death is disabled → `health = max(health_floor, health)`.
  4. Death: if `death_enabled` and `health ≤ 0` → dead, cause `starvation`.
  5. Migration: `hungry_days` += 1 if the night ends at hunger ≥ 100 (else reset to 0); at `migration_hungry_days` → leaves at dawn, reason `hunger`. (Preset `null`/absent = never.)
  6. Emit `night_resolved`, `day_ended`; day += 1. (M4 crises hook in here and at day start.)

Preset values: see the table in D-005.

## 6. RNG and determinism

- One helper: `derive_rng(seed, *labels) -> random.Random(f"{seed}|" + "|".join(map(str, labels)))`. Python seeds string-seeded `Random` via SHA-512, so it is stable across runs and platforms.
- Independent streams per purpose (`world`, `turn-order`, `night`, `night-meal`, `injury`, `crisis`, `crisis:<name>`, …) so a rule change in one subsystem does not reshuffle another.
- Never use the global `random` module, `time`, `set` iteration order, or `dict` order derived from unordered input inside rules. Sort before shuffling; iterate `list`/sorted keys. `datetime` is used only for run ids and `meta.json`, never in rules.
- The mock provider is a pure function of `request.meta` (no RNG of its own).

## 7. LLM layer

```python
@dataclass(frozen=True) class LLMMessage:  role: str; content: str
@dataclass class LLMRequest:
    messages: list[LLMMessage]; max_tokens: int; temperature: float
    purpose: str                 # "action" | "memory_summary" (M3)
    villager_id: str | None
    meta: dict                   # NOT sent to the API: mock policy view, logging context
@dataclass class LLMResponse:
    text: str; prompt_tokens: int; completion_tokens: int
    model: str; finish_reason: str | None; latency_ms: int
class LLMProvider(Protocol):
    name: str
    def complete(self, request: LLMRequest) -> LLMResponse: ...
```

- **MockProvider** (`mock.py`): deterministic priority policy over `request.meta["view"]` (villager skills/health/hunger, store, tools, other villagers). It returns canonical JSON text, so parsing/validation runs unchanged. Token counts are estimated (`len(text)//4`) and marked `estimated: true` in logs. Policy sketch: low health → `rest` (or `heal` if healer with herbs); healer heals the lowest-health villager below 80 when herbs ≥ 1; smith crafts a tool when wood ≥ 2 and (tools empty or < 2); healer with no herbs → `gather_herbs`; food < 2 days of need → `farm`; wood < 4 and woodcutter → `gather_wood`; otherwise profession default (farmer → farm, woodcutter → gather_wood, forager → gather_herbs, smith → craft if possible else farm); occasional `talk` only in M3 demos. Exact thresholds live in `mock.py` and are covered by tests.
- **EvrenProvider** (`evren.py`, M2): `POST {base_url}/chat/completions`, headers `Content-Type: application/json` and `X-API-Key: <EVREN_API_KEY>`, body `{model, messages, temperature, max_tokens}`. Reads `choices[0].message.content` and `usage.{prompt_tokens,completion_tokens}`. Backoff and error handling per D-008. `fetch_quota()` → `GET {base_url}/quota` (confirm path, D-006). Key scrubbed from all exceptions and logs.
- **ReplayProvider** (`replay.py`): reads `llm.jsonl` from an existing run, serves responses in order, verifies `request_hash = sha256(canonical_json(messages, max_tokens, temperature))` and raises `ReplayMismatch` on any difference. Usage comes from the recorded response.
- **resolve_action** (`parsing.py`): `extract_json` strips markdown fences, leading/trailing prose and smart quotes; `validate_action` checks the schema against the state (allowed action, params, target exists and is alive, amounts in range, `say` length). On failure: one retry with the error appended as an extra user message (attempt 1). Second failure → `rest`, no speech, `safe_default=true`. Every attempt (including schema retries and transport retries) goes through `UsageTracker.check()` first; `BudgetExceeded` ends the run as `budget`.
- **UsageTracker** (`budget.py`): counts requests, retries (transport/schema), safe defaults, tokens overall and per purpose. `usage.json` schema:
  `{"provider","model","requests","retries_transport","retries_schema","safe_defaults","prompt_tokens","completion_tokens","total_tokens","by_purpose":{...},"budget":{"max_requests","max_tokens","exhausted"}}`.

## 8. Run artifacts (D-019)

`runs/<YYYYMMDD-HHMMSS>-<seed>-<provider>/`:

- `meta.json`: `run_id`, `started_at` (UTC ISO), `seed`, `code_version`, `prompt_version`, `python`, effective `config` (never secrets).
- `events.jsonl`: one line per event: `{"seq", "day", "turn", "type", "actor", "payload"}` (`turn = -1` for night/day-level events; `day = 0` for run-level).
- `llm.jsonl`: one line per call: `{"seq", "day", "turn", "villager", "purpose", "attempt", "request_hash", "messages", "temperature", "max_tokens", "response": {"text","prompt_tokens","completion_tokens","model","finish_reason","latency_ms","estimated"}, "valid", "error"}`.
- `usage.json`: the usage report.

Event types (M1): `run_started`, `day_started`, `turn_started`, `villager_acted` (villager, action, params, say, outcome), `action_invalid` (villager, attempt, error), `safe_default` (villager), `store_changed` (resource, delta, before, after, reason), `tool_broken`, `injured`, `health_changed`, `speech` (from, to, text, public), `night_resolved` (day, food_used, fed, unfed), `villager_died` (cause), `villager_left` (reason), `day_ended` (alive, store), `run_ended` (reason, outcome, days_completed, alive, dead, left, store). M3 adds `memory_summary`; M4 adds `crisis_started`, `crisis_ended`, `sick`, `cured`.

## 9. Prompts (`agents/prompt.py`, M2; full version M3)

`PROMPT_VERSION = sha256(system template)[:12]` is stored in `meta.json`; a replay with a different version is reported clearly (a prompt change legitimately changes hashes).

System message (fixed, no nudging): who you are, a short neutral list of the world rules and allowed actions with expected effects, and the output contract ("reply with one JSON object and nothing else").

User message sections: **You** (name, professions, skills, temperament, values, fear, hidden goal, health, hunger) · **The village** (store totals, tools with durability, day and turn, the living villagers with professions) · **What you remember** (M3; ≤ ~250 tokens: recent entries, salient older ones, day summaries) · **Relationships** (M3: per villager, trust/resentment as number + word) · **This turn** (the instruction to choose an action).

M1–M2 use only the first two sections plus the most recent public events of the current day.

## 10. Memory, perception, speech (M3 sketch — settled at M3 start, D-020/D-021)

- **Locations**: each action has a site (farm→fields, gather_wood→forest, gather_herbs→meadow, craft_tool→smithy, heal→healer's hut, rest→home); the actor is "at" that site for the turn. Observers of an event = living villagers whose turn location equals the actor's, plus the actor. `talk` is heard only by its target; `say` is heard by everyone at the site. Store totals are public. Night results are private to each villager (own meal/health); deaths and departures are public at dawn.
- **Memory**: after each turn, `perception.py` appends one entry per villager for what they perceived. Recall is capped by token budget. At day's end, if new entries ≥ threshold, one LLM call (`purpose="memory_summary"`) compresses them into a `summary` entry; deterministic fallback (first sentence of the top-5 salient entries) if the budget is exhausted.
- **Hearsay**: everything heard is stored with `source=<speaker>`; nothing told is stored as fact. Whether to believe it is the model's decision.
- **Relationships**: rule-based updates only: healed by X → trust +10; received `give` from X → trust +8; witnessed X `take` → resentment +15, trust −10. Clamped. Others are left to the model reading its memories.

## 11. Crises (M4 sketch)

At day start, not before day 4 and only if none is active: `derive_rng(seed, "crisis", day).random() < crisis_chance_per_day` → pick a crisis (seeded) and run it for 3–5 days (fire: one-shot). `--crisis <name>` forces one for demos and tests.

| crisis | effect |
|---|---|
| drought | farm yield × 0.25, gather_herbs × 0.5 |
| winter | farm disabled, gather_herbs × 0.25, food need × 1.5, heating costs `ceil(alive / 2)` wood per night (shortfall: every villager health −5) |
| fire | destroys round-half-up 50 % of food and wood; each tool has a seeded 50 % chance to be destroyed |
| epidemic | one villager falls sick; each night a sick villager infects co-located villagers with seeded probability; sick: health −6/night; `heal` cures and consumes the herb; natural recovery after 5 days |

Villagers learn only the observable signs (dry fields, cold, smoke, coughing), never the hidden numbers.

## 12. UI

- **TerminalUI (M1)**: subscribes via `handle(event)`; prints one human line per event, grouped by day and turn. No colour required; `--quiet` prints only day summaries and the final report.
- **2D view (M5)**: reads `events.jsonl` of a finished run (or tails a live one), draws the sites as a small grid map, villager tokens, a store HUD and a log panel, with play/pause/step/speed. Technology deferred (D-022).

## 13. Testing (D-018)

`python -m unittest discover -s tests -v`, all offline.

- **Unit**: presets and config validation; role assignment for every N in 3..12 (every profession covered, ≤ 2 professions per villager); action validation (valid, unknown action, bad target, oversize `say`, markdown-fenced JSON, prose around JSON); yields and tool wear; injury determinism; night resolution per preset (gentle floor and no death; normal starvation damage; harsh migration counter); budget accounting and `BudgetExceeded`; run log round trip; replay hash mismatch detection; mock policy determinism.
- **Stub HTTP** (`http.server` on localhost): EvrenProvider on 200, 429-then-200 (backoff, `Retry-After`), 500, 401, malformed body, timeout; key never appears in captured logs or exception text.
- **Integration** (`test_runs.py`): two same-seed mock runs produce byte-identical `events.jsonl`; replay of a mock run reproduces identical events with zero provider calls; gentle with empty store kills nobody; harsh with a scarce start produces a death or a departure within 30 days; removing the smith role (bench scenario where the smith only rests) lowers end-of-run wood/tools versus baseline; removing the healer raises total health loss; core packages contain no import of `ui`.
- **Balance pass (M1.9)**: the numbers in §5 are the starting point; the M1 acceptance run is the evidence that they give a survivable-but-not-trivial `normal` preset.

## 14. What exists when

| Milestone | New modules |
|---|---|
| M1 | config, rng, world/{model,population,actions,rules}, llm/{base,parsing,mock,replay,budget}, agents/prompt (minimal), sim/{engine,events,runlog}, ui/terminal, cli run+replay, config.toml, pyproject.toml, .env.example |
| M2 | llm/evren, full agents/prompt, cli quota |
| M3 | world/perception, agents/memory, satchel + take/give, cli inspect |
| M4 | world/crises, sickness fields |
| M5 | ui/view2d, cli view |
