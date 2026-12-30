"""Game-setup presets: the complete, data-driven description of one village scenario (D-024).

A preset is a self-contained TOML file (``presets/<name>.toml``). Every game number the engine
uses comes from a preset; nothing about the world is hardcoded in the engine. Presets are loaded
strictly: unknown keys and invalid values raise :class:`PresetError`.
"""

from __future__ import annotations

import json
import re
import tomllib
from dataclasses import asdict, dataclass, field, fields
from pathlib import Path
from typing import Any

MIN_POPULATION = 3
MAX_POPULATION = 12

ACTION_KINDS = ("produce", "craft_tool", "heal", "rest", "talk", "idle")

# How the code shares food on a night when the store cannot feed everyone (D-030).
# M3 replaces this code rule with the villagers' own decisions (hoard, give, steal).
SHARING_POLICIES = ("roll_order", "equal", "hungriest_first", "random")

# Fields an action of each kind may set. Any other ActionSpec field must stay at its default.
_KIND_FIELDS: dict[str, tuple[str, ...]] = {
    "produce": ("kind", "skill", "resource", "base", "per_skill", "tool_multiplier", "injury_chance"),
    "craft_tool": ("kind", "skill", "min_skill", "costs", "injury_chance"),
    "heal": ("kind", "skill", "min_skill", "costs", "base", "per_skill"),
    "rest": ("kind", "health_gain"),
    "talk": ("kind",),
    "idle": ("kind",),
}

REPO_ROOT = Path(__file__).resolve().parents[2]
_IDENTIFIER = re.compile(r"^[A-Za-z0-9][A-Za-z0-9_-]*$")


class PresetError(ValueError):
    """Raised when a preset is missing, malformed or fails validation."""


# --------------------------------------------------------------------------- dataclasses


@dataclass
class RunSpec:
    days: int = 30
    seed: int = 42
    turns: list[str] = field(default_factory=lambda: ["morning", "afternoon", "evening"])


@dataclass
class PopulationSpec:
    count: int = 6
    professions: list[str] = field(
        default_factory=lambda: ["farming", "woodcutting", "smithing", "healing", "foraging"]
    )
    # Professions for villagers beyond len(professions). Empty (in a loaded file) -> same as professions.
    repeat_order: list[str] = field(
        default_factory=lambda: ["farming", "woodcutting", "healing", "smithing", "foraging", "farming", "woodcutting"]
    )
    primary_skill: int = 3
    secondary_skill: int = 2


@dataclass
class NightSpec:
    food_resource: str = "food"
    food_per_person: float = 4.0
    hunger_fed_recovery: int = 25
    hunger_unfed_penalty: int = 50
    health_recovery_when_rested: int = 5
    wood_resource: str = "wood"  # resource burned as firewood each night
    wood_per_person: float = 2.0  # firewood units per villager per night (0 = no firewood)
    cold_damage: int = 8  # health every living villager loses on a night when firewood is short
    spoilage: dict[str, float] = field(default_factory=lambda: {"food": 0.25, "herbs": 0.25})  # share lost per night
    hunger_harm_at: int = 50  # health starts dropping once hunger reaches this
    hunger_harm_damage: int = 5  # health lost per night while hunger is in [hunger_harm_at, 100)
    sharing: str = "roll_order"  # how a short store is shared (see SHARING_POLICIES)


@dataclass
class WorldSpec:
    starting_store: dict[str, int] = field(default_factory=lambda: {"food": 30, "wood": 24, "herbs": 12})
    starting_tools: int = 2
    tool_durability: int = 8
    injury_damage: int = 15
    hunger_work_penalty: float = 1.0  # share of work output lost at hunger 100 (linear: x (1 - p * hunger/100))
    night: NightSpec = field(default_factory=NightSpec)


@dataclass
class DifficultySpec:
    death_enabled: bool = True
    health_floor: int = 0
    food_consumption_multiplier: float = 1.0
    starvation_damage: int = 15
    migration_hungry_days: int = 4
    crisis_chance_per_day: float = 0.08
    crisis_severity_multiplier: float = 1.0
    starting_resources_multiplier: float = 1.0


@dataclass
class ActionSpec:
    kind: str
    skill: str | None = None
    min_skill: int = 0
    resource: str | None = None
    base: float = 0.0
    per_skill: float = 0.0
    tool_multiplier: float = 1.0
    costs: dict[str, int] = field(default_factory=dict)
    health_gain: float = 0.0
    injury_chance: float = 0.0


_SPEC_DEFAULTS = ActionSpec(kind="idle")


@dataclass
class OutcomeRule:
    label: str
    min_survivors_fraction: float = 0.0
    min_food_days: float = 0.0


@dataclass
class EndingSpec:
    outcomes: list[OutcomeRule] = field(
        default_factory=lambda: [
            OutcomeRule("prosperous", 1.0, 2.0),
            OutcomeRule("survived", 0.5, 0.0),
        ]
    )
    fallback_label: str = "collapsed"


def default_actions() -> dict[str, ActionSpec]:
    return {
        "farm": ActionSpec(
            "produce", skill="farming", resource="food", base=0.0, per_skill=0.75, tool_multiplier=2.0, injury_chance=0.08
        ),
        "gather_wood": ActionSpec(
            "produce", skill="woodcutting", resource="wood", base=0.0, per_skill=0.75, tool_multiplier=2.0, injury_chance=0.08
        ),
        "gather_herbs": ActionSpec(
            "produce", skill="foraging", resource="herbs", base=0.0, per_skill=1.0, tool_multiplier=1.0, injury_chance=0.0
        ),
        # Anyone can forage a little food when the village is short (needs no skill, no tool).
        "forage": ActionSpec(
            "produce", skill="farming", resource="food", base=1.0, per_skill=0.0, tool_multiplier=1.0, injury_chance=0.0
        ),
        "craft_tool": ActionSpec("craft_tool", skill="smithing", min_skill=1, costs={"wood": 2}, injury_chance=0.08),
        "heal": ActionSpec("heal", skill="healing", min_skill=1, costs={"herbs": 1}, base=10.0, per_skill=8.0),
        "rest": ActionSpec("rest", health_gain=5.0),
        "talk": ActionSpec("talk"),
        "idle": ActionSpec("idle"),
    }


@dataclass
class Preset:
    name: str = "default"
    description: str = ""
    run: RunSpec = field(default_factory=RunSpec)
    population: PopulationSpec = field(default_factory=PopulationSpec)
    world: WorldSpec = field(default_factory=WorldSpec)
    difficulty: DifficultySpec = field(default_factory=DifficultySpec)
    actions: dict[str, ActionSpec] = field(default_factory=default_actions)
    ending: EndingSpec = field(default_factory=EndingSpec)


# --------------------------------------------------------------------------- dict conversion


def _expect_dict(value: Any, where: str) -> dict[str, Any]:
    if not isinstance(value, dict):
        raise PresetError(f"{where}: expected a table")
    return value


def _check_keys(table: dict[str, Any], allowed: set[str] | tuple[str, ...], where: str) -> None:
    unknown = sorted(set(table) - set(allowed))
    if unknown:
        raise PresetError(f"{where}: unknown key(s): {', '.join(unknown)}")


def _get_int(table: dict[str, Any], key: str, default: int, where: str) -> int:
    if key not in table:
        return default
    value = table[key]
    if isinstance(value, bool) or not isinstance(value, int):
        raise PresetError(f"{where}.{key}: expected an integer, got {value!r}")
    return value


def _get_float(table: dict[str, Any], key: str, default: float, where: str) -> float:
    if key not in table:
        return default
    value = table[key]
    if isinstance(value, bool) or not isinstance(value, (int, float)):
        raise PresetError(f"{where}.{key}: expected a number, got {value!r}")
    return float(value)


def _get_bool(table: dict[str, Any], key: str, default: bool, where: str) -> bool:
    if key not in table:
        return default
    value = table[key]
    if not isinstance(value, bool):
        raise PresetError(f"{where}.{key}: expected true/false, got {value!r}")
    return value


def _get_str(table: dict[str, Any], key: str, default: str | None, where: str) -> str | None:
    if key not in table:
        return default
    value = table[key]
    if not isinstance(value, str):
        raise PresetError(f"{where}.{key}: expected a string, got {value!r}")
    return value


def _get_str_list(table: dict[str, Any], key: str, default: list[str], where: str) -> list[str]:
    if key not in table:
        return list(default)
    value = table[key]
    if not isinstance(value, list) or not all(isinstance(x, str) for x in value):
        raise PresetError(f"{where}.{key}: expected a list of strings, got {value!r}")
    return list(value)


def _get_float_map(table: dict[str, Any], key: str, default: dict[str, float], where: str) -> dict[str, float]:
    if key not in table:
        return dict(default)
    value = table[key]
    if not isinstance(value, dict):
        raise PresetError(f"{where}.{key}: expected a table of numbers, got {value!r}")
    out: dict[str, float] = {}
    for k, v in value.items():
        if not isinstance(k, str) or isinstance(v, bool) or not isinstance(v, (int, float)):
            raise PresetError(f"{where}.{key}: expected resource = number, got {k!r} = {v!r}")
        out[k] = float(v)
    return out


_FLOAT_MAP_FIELDS = {"spoilage"}


def _get_int_map(table: dict[str, Any], key: str, default: dict[str, int], where: str) -> dict[str, int]:
    if key not in table:
        return dict(default)
    value = table[key]
    if not isinstance(value, dict):
        raise PresetError(f"{where}.{key}: expected a table of integer amounts, got {value!r}")
    out: dict[str, int] = {}
    for k, v in value.items():
        if not isinstance(k, str) or isinstance(v, bool) or not isinstance(v, int):
            raise PresetError(f"{where}.{key}: expected resource = integer, got {k!r} = {v!r}")
        out[k] = v
    return out


def _action_from_dict(name: str, raw: Any) -> ActionSpec:
    where = f"actions.{name}"
    d = _expect_dict(raw, where)
    kind = d.get("kind")
    if kind not in _KIND_FIELDS:
        raise PresetError(f"{where}.kind: expected one of {ACTION_KINDS}, got {kind!r}")
    _check_keys(d, _KIND_FIELDS[kind], where)
    spec = ActionSpec(kind=kind)
    if kind in ("produce", "craft_tool", "heal"):
        spec.skill = _get_str(d, "skill", None, where)
    if kind == "produce":
        spec.resource = _get_str(d, "resource", None, where)
        spec.base = _get_float(d, "base", 0.0, where)
        spec.per_skill = _get_float(d, "per_skill", 0.0, where)
        spec.tool_multiplier = _get_float(d, "tool_multiplier", 1.0, where)
        spec.injury_chance = _get_float(d, "injury_chance", 0.0, where)
    elif kind == "craft_tool":
        spec.min_skill = _get_int(d, "min_skill", 0, where)
        spec.costs = _get_int_map(d, "costs", {}, where)
        spec.injury_chance = _get_float(d, "injury_chance", 0.0, where)
    elif kind == "heal":
        spec.min_skill = _get_int(d, "min_skill", 0, where)
        spec.costs = _get_int_map(d, "costs", {}, where)
        spec.base = _get_float(d, "base", 0.0, where)
        spec.per_skill = _get_float(d, "per_skill", 0.0, where)
    elif kind == "rest":
        spec.health_gain = _get_float(d, "health_gain", 0.0, where)
    return spec


_SECTION_DEFAULTS = {
    "run": RunSpec(),
    "population": PopulationSpec(),
    "world": WorldSpec(),
    "night": NightSpec(),
    "difficulty": DifficultySpec(),
}


def _section_from_dict(cls: type, raw: Any, where: str) -> Any:
    """Build a flat spec dataclass from a dict using ``_SECTION_DEFAULTS`` for missing keys."""
    d = _expect_dict(raw, where)
    defaults = _SECTION_DEFAULTS[where]
    _check_keys(d, [f.name for f in fields(cls)], where)
    kwargs: dict[str, Any] = {}
    for f in fields(cls):
        key = f.name
        if key not in d:
            continue
        if isinstance(getattr(defaults, key), bool):
            kwargs[key] = _get_bool(d, key, getattr(defaults, key), where)
        elif isinstance(getattr(defaults, key), int):
            kwargs[key] = _get_int(d, key, getattr(defaults, key), where)
        elif isinstance(getattr(defaults, key), float):
            kwargs[key] = _get_float(d, key, getattr(defaults, key), where)
        elif isinstance(getattr(defaults, key), str):
            kwargs[key] = _get_str(d, key, getattr(defaults, key), where)
        elif isinstance(getattr(defaults, key), list):
            kwargs[key] = _get_str_list(d, key, getattr(defaults, key), where)
        elif isinstance(getattr(defaults, key), dict):
            getter = _get_float_map if key in _FLOAT_MAP_FIELDS else _get_int_map
            kwargs[key] = getter(d, key, getattr(defaults, key), where)
        else:  # pragma: no cover - defensive
            raise PresetError(f"{where}.{key}: unsupported field type")
    return cls(**kwargs)


def preset_from_dict(raw: Any) -> Preset:
    """Build and validate a :class:`Preset` from a plain dict (TOML data or ``meta.json``)."""
    d = _expect_dict(raw, "preset")
    _check_keys(
        d,
        ("name", "description", "run", "population", "world", "difficulty", "actions", "ending"),
        "preset",
    )
    defaults = Preset()

    world_raw = _expect_dict(d.get("world", {}), "world")
    _check_keys(
        world_raw,
        ("starting_store", "starting_tools", "tool_durability", "injury_damage", "night"),
        "world",
    )
    world_flat = {k: v for k, v in world_raw.items() if k != "night"}
    world = _section_from_dict(WorldSpec, world_flat, "world")
    night = _section_from_dict(NightSpec, world_raw.get("night", {}), "night")
    world.night = night

    actions_raw = _expect_dict(d.get("actions", {}), "actions")
    if "actions" in d:
        actions = {name: _action_from_dict(name, spec) for name, spec in actions_raw.items()}
    else:
        actions = default_actions()

    ending_raw = _expect_dict(d.get("ending", {}), "ending")
    _check_keys(ending_raw, ("outcomes", "fallback_label"), "ending")
    outcomes_raw = ending_raw.get("outcomes", None)
    if outcomes_raw is None:
        ending = EndingSpec(fallback_label=_get_str(ending_raw, "fallback_label", "collapsed", "ending") or "")
    else:
        if not isinstance(outcomes_raw, list):
            raise PresetError("ending.outcomes: expected a list of tables")
        outcomes = []
        for i, item in enumerate(outcomes_raw):
            where = f"ending.outcomes[{i}]"
            item_d = _expect_dict(item, where)
            _check_keys(item_d, ("label", "min_survivors_fraction", "min_food_days"), where)
            label = _get_str(item_d, "label", None, where)
            if label is None:
                raise PresetError(f"{where}.label: required")
            outcomes.append(
                OutcomeRule(
                    label=label,
                    min_survivors_fraction=_get_float(item_d, "min_survivors_fraction", 0.0, where),
                    min_food_days=_get_float(item_d, "min_food_days", 0.0, where),
                )
            )
        ending = EndingSpec(
            outcomes=outcomes,
            fallback_label=_get_str(ending_raw, "fallback_label", "collapsed", "ending") or "",
        )

    preset = Preset(
        name=_get_str(d, "name", defaults.name, "preset") or "",
        description=_get_str(d, "description", defaults.description, "preset") or "",
        run=_section_from_dict(RunSpec, d.get("run", {}), "run"),
        population=_section_from_dict(PopulationSpec, d.get("population", {}), "population"),
        world=world,
        difficulty=_section_from_dict(DifficultySpec, d.get("difficulty", {}), "difficulty"),
        actions=actions,
        ending=ending,
    )
    return validate_preset(preset)


def _action_to_dict(spec: ActionSpec) -> dict[str, Any]:
    allowed = _KIND_FIELDS[spec.kind]
    out: dict[str, Any] = {}
    for f in fields(ActionSpec):
        if f.name in allowed:
            value = getattr(spec, f.name)
            out[f.name] = dict(value) if isinstance(value, dict) else (list(value) if isinstance(value, list) else value)
    return out


def preset_to_dict(preset: Preset) -> dict[str, Any]:
    """Plain JSON-serializable dict; ``preset_from_dict(preset_to_dict(p)) == p`` for valid presets."""
    p = preset
    return {
        "name": p.name,
        "description": p.description,
        "run": {"days": p.run.days, "seed": p.run.seed, "turns": list(p.run.turns)},
        "population": {
            "count": p.population.count,
            "professions": list(p.population.professions),
            "repeat_order": list(p.population.repeat_order),
            "primary_skill": p.population.primary_skill,
            "secondary_skill": p.population.secondary_skill,
        },
        "world": {
            "starting_store": dict(p.world.starting_store),
            "starting_tools": p.world.starting_tools,
            "tool_durability": p.world.tool_durability,
            "injury_damage": p.world.injury_damage,
            "night": asdict(p.world.night),
        },
        "difficulty": asdict(p.difficulty),
        "actions": {name: _action_to_dict(spec) for name, spec in p.actions.items()},
        "ending": {
            "outcomes": [asdict(rule) for rule in p.ending.outcomes],
            "fallback_label": p.ending.fallback_label,
        },
    }


# --------------------------------------------------------------------------- validation


def _validate_action(name: str, spec: ActionSpec, preset: Preset) -> None:
    where = f"actions.{name}"
    if not isinstance(name, str) or not _IDENTIFIER.match(name):
        raise PresetError(f"{where}: action names must match {_IDENTIFIER.pattern}")
    if spec.kind not in _KIND_FIELDS:
        raise PresetError(f"{where}.kind: expected one of {ACTION_KINDS}, got {spec.kind!r}")
    allowed = _KIND_FIELDS[spec.kind]
    for f in fields(ActionSpec):
        if f.name not in allowed and getattr(spec, f.name) != getattr(_SPEC_DEFAULTS, f.name):
            raise PresetError(f"{where}.{f.name}: not allowed for kind {spec.kind!r}")
    professions = preset.population.professions
    store_resources = preset.world.starting_store
    if spec.kind in ("produce", "craft_tool", "heal"):
        if spec.skill not in professions:
            raise PresetError(f"{where}.skill: {spec.skill!r} is not one of the professions {professions}")
    if spec.kind == "produce":
        if not spec.resource:
            raise PresetError(f"{where}.resource: required for produce actions")
        if spec.base < 0 or spec.per_skill < 0:
            raise PresetError(f"{where}: base and per_skill must be >= 0")
        if spec.tool_multiplier <= 0:
            raise PresetError(f"{where}.tool_multiplier: must be > 0")
        if not (0.0 <= spec.injury_chance <= 1.0):
            raise PresetError(f"{where}.injury_chance: must be within 0..1")
    elif spec.kind == "craft_tool":
        if spec.min_skill < 0:
            raise PresetError(f"{where}.min_skill: must be >= 0")
        if not spec.costs:
            raise PresetError(f"{where}.costs: at least one resource cost is required")
        for res, amount in spec.costs.items():
            if res not in store_resources:
                raise PresetError(f"{where}.costs: {res!r} is not a resource of starting_store")
            if amount < 1:
                raise PresetError(f"{where}.costs.{res}: must be >= 1")
        if not (0.0 <= spec.injury_chance <= 1.0):
            raise PresetError(f"{where}.injury_chance: must be within 0..1")
    elif spec.kind == "heal":
        if spec.min_skill < 0:
            raise PresetError(f"{where}.min_skill: must be >= 0")
        if not spec.costs:
            raise PresetError(f"{where}.costs: at least one resource cost is required")
        for res, amount in spec.costs.items():
            if res not in store_resources:
                raise PresetError(f"{where}.costs: {res!r} is not a resource of starting_store")
            if amount < 1:
                raise PresetError(f"{where}.costs.{res}: must be >= 1")
        if spec.base < 0 or spec.per_skill < 0:
            raise PresetError(f"{where}: base and per_skill must be >= 0")
    elif spec.kind == "rest":
        if spec.health_gain < 0:
            raise PresetError(f"{where}.health_gain: must be >= 0")


def validate_preset(preset: Preset) -> Preset:
    """Validate a preset in place and return it. Raises :class:`PresetError` on the first problem."""
    if not isinstance(preset.name, str) or not _IDENTIFIER.match(preset.name):
        raise PresetError(f"name: must match {_IDENTIFIER.pattern}, got {preset.name!r}")
    if not isinstance(preset.description, str):
        raise PresetError("description: expected a string")

    run = preset.run
    if not isinstance(run.days, int) or isinstance(run.days, bool) or run.days < 1:
        raise PresetError(f"run.days: must be an integer >= 1, got {run.days!r}")
    if not isinstance(run.seed, int) or isinstance(run.seed, bool):
        raise PresetError(f"run.seed: must be an integer, got {run.seed!r}")
    if not run.turns or not all(isinstance(t, str) and t.strip() for t in run.turns):
        raise PresetError("run.turns: need at least one non-empty turn name")
    if len(set(run.turns)) != len(run.turns):
        raise PresetError("run.turns: turn names must be unique")

    pop = preset.population
    if not isinstance(pop.count, int) or isinstance(pop.count, bool) or not (MIN_POPULATION <= pop.count <= MAX_POPULATION):
        raise PresetError(f"population.count: must be within {MIN_POPULATION}..{MAX_POPULATION}, got {pop.count!r}")
    if not pop.professions or not all(isinstance(p, str) and p.strip() for p in pop.professions):
        raise PresetError("population.professions: need at least one non-empty profession name")
    if len(set(pop.professions)) != len(pop.professions):
        raise PresetError("population.professions: names must be unique")
    if not pop.repeat_order:
        pop.repeat_order = list(pop.professions)
    bad = [p for p in pop.repeat_order if p not in pop.professions]
    if bad:
        raise PresetError(f"population.repeat_order: unknown profession(s): {', '.join(map(str, bad))}")
    if not isinstance(pop.primary_skill, int) or isinstance(pop.primary_skill, bool) or pop.primary_skill < 1:
        raise PresetError("population.primary_skill: must be an integer >= 1")
    if (
        not isinstance(pop.secondary_skill, int)
        or isinstance(pop.secondary_skill, bool)
        or not (0 <= pop.secondary_skill <= pop.primary_skill)
    ):
        raise PresetError("population.secondary_skill: must be an integer within 0..primary_skill")

    world = preset.world
    night = world.night
    if not isinstance(world.starting_store, dict) or not world.starting_store:
        raise PresetError("world.starting_store: need at least one resource")
    for res, amount in world.starting_store.items():
        if not isinstance(res, str) or not res.strip():
            raise PresetError("world.starting_store: resource names must be non-empty strings")
        if isinstance(amount, bool) or not isinstance(amount, int) or amount < 0:
            raise PresetError(f"world.starting_store.{res}: must be an integer >= 0")
    for key, value, minimum in (
        ("starting_tools", world.starting_tools, 0),
        ("tool_durability", world.tool_durability, 1),
        ("injury_damage", world.injury_damage, 0),
    ):
        if isinstance(value, bool) or not isinstance(value, int) or value < minimum:
            raise PresetError(f"world.{key}: must be an integer >= {minimum}, got {value!r}")
    if night.food_resource not in world.starting_store:
        raise PresetError(f"world.night.food_resource: {night.food_resource!r} is not in world.starting_store")
    if not (night.food_per_person > 0):
        raise PresetError("world.night.food_per_person: must be > 0")
    if night.hunger_fed_recovery < 0 or night.hunger_unfed_penalty <= 0 or night.health_recovery_when_rested < 0:
        raise PresetError("world.night: hunger/health recovery values out of range")
    if isinstance(night.wood_per_person, bool) or not isinstance(night.wood_per_person, (int, float)) or night.wood_per_person < 0:
        raise PresetError("world.night.wood_per_person: must be >= 0 (0 = no firewood)")
    if isinstance(night.cold_damage, bool) or not isinstance(night.cold_damage, int) or night.cold_damage < 0:
        raise PresetError("world.night.cold_damage: must be an integer >= 0")
    if night.wood_per_person > 0 and night.wood_resource not in world.starting_store:
        raise PresetError(f"world.night.wood_resource: {night.wood_resource!r} is not in world.starting_store")
    if not isinstance(night.spoilage, dict):
        raise PresetError("world.night.spoilage: expected a table of resource = fraction")
    for res, fraction in night.spoilage.items():
        if res not in world.starting_store:
            raise PresetError(f"world.night.spoilage: {res!r} is not in world.starting_store")
        if isinstance(fraction, bool) or not isinstance(fraction, (int, float)) or not (0.0 <= fraction < 1.0):
            raise PresetError(f"world.night.spoilage.{res}: must be within 0..1 (exclusive of 1)")
    if isinstance(night.hunger_harm_at, bool) or not isinstance(night.hunger_harm_at, int) or not (1 <= night.hunger_harm_at <= 100):
        raise PresetError("world.night.hunger_harm_at: must be an integer within 1..100")
    if isinstance(night.hunger_harm_damage, bool) or not isinstance(night.hunger_harm_damage, int) or night.hunger_harm_damage < 0:
        raise PresetError("world.night.hunger_harm_damage: must be an integer >= 0")
    if night.sharing not in SHARING_POLICIES:
        raise PresetError(f"world.night.sharing: expected one of {SHARING_POLICIES}, got {night.sharing!r}")
    if (
        isinstance(world.hunger_work_penalty, bool)
        or not isinstance(world.hunger_work_penalty, (int, float))
        or not (0.0 <= world.hunger_work_penalty <= 1.0)
    ):
        raise PresetError("world.hunger_work_penalty: must be within 0..1")

    diff = preset.difficulty
    if not isinstance(diff.death_enabled, bool):
        raise PresetError("difficulty.death_enabled: expected true/false")
    if isinstance(diff.health_floor, bool) or not isinstance(diff.health_floor, int) or diff.health_floor < 0:
        raise PresetError("difficulty.health_floor: must be an integer >= 0")
    if not diff.death_enabled and diff.health_floor < 1:
        raise PresetError("difficulty.health_floor: must be >= 1 when death is disabled")
    if not (diff.food_consumption_multiplier > 0):
        raise PresetError("difficulty.food_consumption_multiplier: must be > 0")
    if isinstance(diff.starvation_damage, bool) or not isinstance(diff.starvation_damage, int) or diff.starvation_damage < 0:
        raise PresetError("difficulty.starvation_damage: must be an integer >= 0")
    if (
        isinstance(diff.migration_hungry_days, bool)
        or not isinstance(diff.migration_hungry_days, int)
        or diff.migration_hungry_days < 0
    ):
        raise PresetError("difficulty.migration_hungry_days: must be an integer >= 0 (0 = never)")
    if not (0.0 <= diff.crisis_chance_per_day <= 1.0):
        raise PresetError("difficulty.crisis_chance_per_day: must be within 0..1")
    if not (diff.crisis_severity_multiplier > 0) or not (diff.starting_resources_multiplier > 0):
        raise PresetError("difficulty multipliers must be > 0")

    if not preset.actions:
        raise PresetError("actions: need at least one action")
    for name, spec in preset.actions.items():
        _validate_action(name, spec, preset)
    if not any(spec.kind == "produce" for spec in preset.actions.values()):
        raise PresetError("actions: need at least one produce action")
    rest = preset.actions.get("rest")
    if rest is None or rest.kind != "rest":
        raise PresetError("actions.rest: a 'rest' action of kind 'rest' is required (it is the safe default)")

    ending = preset.ending
    if not ending.outcomes:
        raise PresetError("ending.outcomes: need at least one outcome rule")
    labels: list[str] = []
    for i, rule in enumerate(ending.outcomes):
        where = f"ending.outcomes[{i}]"
        if not isinstance(rule.label, str) or not rule.label.strip():
            raise PresetError(f"{where}.label: must be a non-empty string")
        if rule.label in labels:
            raise PresetError(f"{where}.label: duplicate label {rule.label!r}")
        labels.append(rule.label)
        if not (0.0 <= rule.min_survivors_fraction <= 1.0):
            raise PresetError(f"{where}.min_survivors_fraction: must be within 0..1")
        if rule.min_food_days < 0:
            raise PresetError(f"{where}.min_food_days: must be >= 0")
    if not isinstance(ending.fallback_label, str) or not ending.fallback_label.strip():
        raise PresetError("ending.fallback_label: must be a non-empty string")
    return preset


# --------------------------------------------------------------------------- TOML writing


def _toml_value(value: Any) -> str:
    if isinstance(value, bool):
        return "true" if value else "false"
    if isinstance(value, int):
        return str(value)
    if isinstance(value, float):
        return repr(value)
    if isinstance(value, str):
        return json.dumps(value, ensure_ascii=False)
    if isinstance(value, (list, tuple)):
        return "[" + ", ".join(_toml_value(x) for x in value) + "]"
    if isinstance(value, dict):
        return "{ " + ", ".join(f"{k} = {_toml_value(v)}" for k, v in value.items()) + " }"
    raise PresetError(f"cannot serialize {value!r} to TOML")


def dump_preset(preset: Preset) -> str:
    """Serialize a preset to TOML text that ``load_preset_file`` reads back identically."""
    validate_preset(preset)
    d = preset_to_dict(preset)
    lines: list[str] = [f"name = {_toml_value(d['name'])}", f"description = {_toml_value(d['description'])}"]

    def table(header: str, body: dict[str, Any]) -> None:
        lines.append("")
        lines.append(f"[{header}]")
        for key, value in body.items():
            lines.append(f"{key} = {_toml_value(value)}")

    table("run", d["run"])
    table("population", d["population"])
    world = d["world"]
    table("world", {k: v for k, v in world.items() if k != "night"})
    table("world.night", world["night"])
    table("difficulty", d["difficulty"])
    for name, action in d["actions"].items():
        table(f"actions.{name}", action)
    lines.append("")
    lines.append("[ending]")
    lines.append(f"fallback_label = {_toml_value(d['ending']['fallback_label'])}")
    for outcome in d["ending"]["outcomes"]:
        lines.append("")
        lines.append("[[ending.outcomes]]")
        for key, value in outcome.items():
            lines.append(f"{key} = {_toml_value(value)}")
    return "\n".join(lines) + "\n"


# --------------------------------------------------------------------------- files


def load_preset_file(path: str | Path) -> Preset:
    p = Path(path)
    if not p.is_file():
        raise PresetError(f"preset file not found: {p}")
    try:
        data = tomllib.loads(p.read_text(encoding="utf-8"))
    except tomllib.TOMLDecodeError as exc:
        raise PresetError(f"{p}: invalid TOML: {exc}") from exc
    try:
        return preset_from_dict(data)
    except PresetError as exc:
        raise PresetError(f"{p}: {exc}") from exc


def _preset_files() -> dict[str, Path]:
    """Name → file for all presets found; files in ./presets shadow the repository's presets/."""
    found: dict[str, Path] = {}
    for base in (REPO_ROOT / "presets", Path.cwd() / "presets"):
        if base.is_dir():
            for file in sorted(base.glob("*.toml")):
                found[file.stem] = file
    return found


def load_preset(name_or_path: str | Path) -> Preset:
    """Load a preset by file path or by name (looked up in ``./presets`` then the repository's)."""
    text = str(name_or_path)
    p = Path(text)
    if p.is_file():
        return load_preset_file(p)
    name = text[:-5] if text.endswith(".toml") else text
    files = _preset_files()
    if name in files:
        return load_preset_file(files[name])
    raise PresetError(f"preset not found: {text!r} (available: {', '.join(sorted(files)) or 'none'})")


def list_presets() -> list[Preset]:
    """All presets visible from the current directory and the repository, sorted by name."""
    files = _preset_files()
    return [load_preset_file(files[name]) for name in sorted(files)]


def save_preset(preset: Preset, path: str | Path) -> Path:
    """Validate and write a preset as TOML (UTF-8, LF line endings)."""
    p = Path(path)
    text = dump_preset(preset)
    p.parent.mkdir(parents=True, exist_ok=True)
    with open(p, "w", encoding="utf-8", newline="\n") as fh:
        fh.write(text)
    return p
