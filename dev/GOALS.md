# AI Village — Goals

## Vision

AI Village is a simulation of a small medieval village whose inhabitants are driven by LLMs.
Each villager has a temperament, values, fears, a hidden goal, limited knowledge and personal
relationships. They must cooperate — or fail to — to survive: food, wood, tools and healing
form a chain no single villager can sustain alone.

The world is computed by deterministic Python rules. The model only chooses what a villager
does and says. Nothing in the prompts pushes villagers toward cooperation or conflict; the
stories that emerge are the point.

## Scope (in)

- Deterministic world simulation: time (days and turns), resources, health, hunger, skills, death, migration.
- Fully data-driven game setup in preset files (`presets/*.toml`): turns per day, run length, population (default 6, range 3–12),
  professions, difficulty, starting store, yields and ending rules. Shipped presets: `default`, `gentle`, `harsh`, `famine`,
  `small_band`, `crowded`; a custom setup can be built interactively and saved as a new preset.
- LLM-driven choices through a provider interface: `mock` (rule-based, offline) and `evren` (OpenAI-compatible API).
- Structured JSON actions validated against a schema: one retry, then a safe default.
- Persistent villagers: personality, hidden goal, memory log, directed trust and resentment.
- Limited knowledge: a villager's prompt contains only what they saw or heard; lies and rumors are possible.
- Crises: drought, fire, epidemic, winter.
- Reproducible runs: seeded randomness, full turn and model-response logs, replay without API calls.
- Terminal interface first, a 2D view later. The simulation core never imports UI code.
- Cheap by default: short prompts, only relevant memories, old memories summarized, hard per-run request and token budget.

## Non-goals

- Combat, warfare, or a combat system.
- Multiple villages, diplomacy, or large-scale trade economies.
- Real-time gameplay, 3D graphics, or a web service.
- Scripted story arcs, scripted outcomes, or moralizing prompt text.
- Training or fine-tuning models; being a general-purpose agent framework.
- A save/load system beyond replay: the run log *is* the save format.
- Perfect realism; the goal is a believable, inspectable toy world.

## Design principles (always in force)

1. Code owns the world, the model owns choices.
2. Structured actions: JSON validated against a schema; one retry, then a safe default.
3. Forced interdependence: food, tools, wood and healing form a chain no single profession can sustain.
   If the population makes this impossible, adjust skills, not the rule.
4. Persistent people: temperament, values, fears, hidden goal, memory log, directed trust and resentment.
5. Limited knowledge: prompts contain only what a villager saw or heard.
6. No scripted outcomes and no prompt nudging toward cooperation or conflict.
7. Reproducible: seeded randomness; every turn and model response logged; a run can be replayed without API calls.
8. Cheap: short prompts, only relevant memories, old memories summarized.

## Success criteria

1. A run with the mock provider needs no network and is reproducible from its seed.
2. A recorded run replays to the same events without any API calls.
3. Villagers' prompts contain only information they could have perceived.
4. Cooperation and conflict emerge from choices, not from prompt nudging.
5. A default run's cost is small and bounded by a hard per-run budget.
6. Every milestone has one command that demonstrates it.
