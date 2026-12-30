"""Interactive custom setup (D-024).

Every prompt shows the base preset's value in brackets; Enter keeps it. ``ask`` and ``say``
are injectable so tests can drive the wizard with scripted answers. At the end the wizard
offers to save the result as ``presets/<name>.toml``.
"""

from __future__ import annotations

import re
from dataclasses import replace
from pathlib import Path
from typing import Callable

from aiquarium.presets import (
    MAX_POPULATION,
    MIN_POPULATION,
    Preset,
    save_preset,
    validate_preset,
)

Ask = Callable[[str], str]
Say = Callable[[str], None]

_NAME_RE = re.compile(r"^[A-Za-z0-9][A-Za-z0-9_-]*$")


def _ask_text(ask: Ask, say: Say, prompt: str, default: str, pattern: re.Pattern[str] | None = None) -> str:
    while True:
        raw = ask(f"{prompt} [{default}]: ").strip()
        if raw == "":
            return default
        if pattern is not None and not pattern.match(raw):
            say("  Letters, digits, '-' and '_' only (must start with a letter or digit).")
            continue
        return raw


def _ask_int(ask: Ask, say: Say, prompt: str, default: int, lo: int | None = None, hi: int | None = None) -> int:
    bounds = ""
    if lo is not None and hi is not None:
        bounds = f" ({lo}-{hi})"
    elif lo is not None:
        bounds = f" (>= {lo})"
    while True:
        raw = ask(f"{prompt}{bounds} [{default}]: ").strip()
        if raw == "":
            return default
        try:
            value = int(raw)
        except ValueError:
            say("  Please enter a whole number.")
            continue
        if lo is not None and value < lo:
            say(f"  Must be at least {lo}.")
            continue
        if hi is not None and value > hi:
            say(f"  Must be at most {hi}.")
            continue
        return value


def _ask_float(ask: Ask, say: Say, prompt: str, default: float, lo: float | None = None, hi: float | None = None) -> float:
    while True:
        raw = ask(f"{prompt} [{default}]: ").strip()
        if raw == "":
            return float(default)
        try:
            value = float(raw)
        except ValueError:
            say("  Please enter a number.")
            continue
        if lo is not None and value < lo:
            say(f"  Must be at least {lo}.")
            continue
        if hi is not None and value > hi:
            say(f"  Must be at most {hi}.")
            continue
        return value


def _ask_yes_no(ask: Ask, say: Say, prompt: str, default: bool) -> bool:
    hint = "Y/n" if default else "y/N"
    while True:
        raw = ask(f"{prompt} [{hint}]: ").strip().lower()
        if raw == "":
            return default
        if raw in ("y", "yes"):
            return True
        if raw in ("n", "no"):
            return False
        say("  Please answer y or n.")


def _ask_names(ask: Ask, say: Say, prompt: str, defaults: list[str]) -> list[str]:
    shown = ", ".join(defaults)
    while True:
        raw = ask(f"{prompt} [{shown}]: ").strip()
        if raw == "":
            return list(defaults)
        items = [part.strip() for part in raw.split(",")]
        if any(not item for item in items):
            say("  Names must not be empty.")
            continue
        if len(set(items)) != len(items):
            say("  Names must be unique.")
            continue
        return items


def _ask_numbers(ask: Ask, say: Say, prompt: str, defaults: list[float], lo: float | None = None) -> list[float]:
    shown = ", ".join(str(float(d)) for d in defaults)
    while True:
        raw = ask(f"{prompt} [{shown}]: ").strip()
        if raw == "":
            return [float(d) for d in defaults]
        parts = [part.strip() for part in raw.split(",")]
        if len(parts) != len(defaults):
            say(f"  Need {len(defaults)} numbers separated by commas.")
            continue
        try:
            values = [float(p) for p in parts]
        except ValueError:
            say("  Please enter numbers only.")
            continue
        if lo is not None and any(v < lo for v in values):
            say(f"  Values must be at least {lo}.")
            continue
        return values


def custom_setup(
    base: Preset,
    ask: Ask | None = None,
    say: Say | None = None,
    presets_dir: str | Path | None = None,
) -> tuple[Preset, Path | None]:
    """Ask for every game value and return ``(preset, saved_path_or_None)``.

    Prompts (in order): name; population; days; turns; seed; each starting-store resource;
    starting tools; tool durability; injury damage; food per person; hunger recovery after a
    meal; hunger added by a missed meal; health regained per rested night; firewood per person;
    cold damage; spoilage per spoilable resource; death enabled; health floor; consumption
    multiplier; starvation damage; hungry nights before leaving; starting resources multiplier;
    yields (base, per_skill, tool_multiplier) of every produce action; costs of craft actions;
    costs and healing numbers of heal actions; each ending rule; fallback outcome label;
    "Save as a preset?" (then file name, overwrite check).
    """
    ask = input if ask is None else ask
    say = print if say is None else say

    say("Custom setup: press Enter to keep the value in brackets.")
    name = _ask_text(ask, say, "Preset name", base.name, pattern=_NAME_RE)
    pop = base.population
    count = _ask_int(ask, say, "Population", pop.count, MIN_POPULATION, MAX_POPULATION)
    days = _ask_int(ask, say, "Days to simulate", base.run.days, 1)
    turns = _ask_names(ask, say, "Turns per day (comma-separated names)", base.run.turns)
    seed = _ask_int(ask, say, "Seed", base.run.seed)

    world = base.world
    say("Starting store:")
    store = {res: _ask_int(ask, say, f"  {res}", amount, 0) for res, amount in world.starting_store.items()}
    starting_tools = _ask_int(ask, say, "Starting tools", world.starting_tools, 0)
    tool_durability = _ask_int(ask, say, "Uses per tool", world.tool_durability, 1)
    injury_damage = _ask_int(ask, say, "Injury damage (health lost per hurt)", world.injury_damage, 0)

    night = world.night
    food_per_person = _ask_float(ask, say, "Food per person per day", night.food_per_person, lo=0.01)
    fed_recovery = _ask_int(ask, say, "Hunger recovery after a meal", night.hunger_fed_recovery, 0)
    unfed_penalty = _ask_int(ask, say, "Hunger added by a missed meal", night.hunger_unfed_penalty, 1)
    rested_recovery = _ask_int(ask, say, "Health regained per rested night", night.health_recovery_when_rested, 0)
    wood_per_person = _ask_float(ask, say, "Firewood per person per night (0 = none)", night.wood_per_person, lo=0.0)
    cold_damage = _ask_int(ask, say, "Cold damage per night when firewood is short", night.cold_damage, 0)
    spoilage = {
        res: _ask_float(ask, say, f"Spoilage of {res} per night (share lost, 0-0.99)", frac, lo=0.0, hi=0.99)
        for res, frac in night.spoilage.items()
    }

    d = base.difficulty
    death_enabled = _ask_yes_no(ask, say, "Death enabled", d.death_enabled)
    health_floor = _ask_int(ask, say, "Health floor (0 = none)", d.health_floor, 0)
    if not death_enabled and health_floor < 1:
        say("  Death is disabled, so the health floor must be at least 1; using 1.")
        health_floor = 1
    consumption = _ask_float(ask, say, "Food consumption multiplier", d.food_consumption_multiplier, lo=0.01)
    starvation = _ask_int(ask, say, "Starvation damage per night at hunger 100", d.starvation_damage, 0)
    migration = _ask_int(ask, say, "Hungry nights before a villager leaves (0 = never)", d.migration_hungry_days, 0)
    start_mult = _ask_float(ask, say, "Starting resources multiplier", d.starting_resources_multiplier, lo=0.01)

    actions = dict(base.actions)
    say("Yields as three numbers: base, per_skill, tool_multiplier")
    for act_name, spec in base.actions.items():
        if spec.kind == "produce":
            vals = _ask_numbers(ask, say, f"  {act_name}", [spec.base, spec.per_skill, spec.tool_multiplier], lo=0.0)
            tool_multiplier = vals[2]
            if tool_multiplier <= 0:
                say(f"  tool_multiplier must be > 0; keeping {spec.tool_multiplier}.")
                tool_multiplier = spec.tool_multiplier
            actions[act_name] = replace(spec, base=vals[0], per_skill=vals[1], tool_multiplier=tool_multiplier)
    for act_name, spec in base.actions.items():
        if spec.kind == "craft_tool":
            costs = {res: _ask_int(ask, say, f"  {act_name}: {res} cost", amount, 1) for res, amount in spec.costs.items()}
            actions[act_name] = replace(spec, costs=costs)
        elif spec.kind == "heal":
            costs = {res: _ask_int(ask, say, f"  {act_name}: {res} cost", amount, 1) for res, amount in spec.costs.items()}
            vals = _ask_numbers(ask, say, f"  {act_name} healing: base, per_skill", [spec.base, spec.per_skill], lo=0.0)
            actions[act_name] = replace(spec, costs=costs, base=vals[0], per_skill=vals[1])

    outcomes = []
    for rule in base.ending.outcomes:
        vals = _ask_numbers(
            ask,
            say,
            f"Outcome '{rule.label}': min survivors fraction (0-1), min food days",
            [rule.min_survivors_fraction, rule.min_food_days],
            lo=0.0,
        )
        fraction = vals[0]
        if fraction > 1.0:
            say("  Survivors fraction capped at 1.0.")
            fraction = 1.0
        outcomes.append(replace(rule, min_survivors_fraction=fraction, min_food_days=vals[1]))
    fallback = _ask_text(ask, say, "Outcome label when no rule matches", base.ending.fallback_label)

    preset = validate_preset(
        replace(
            base,
            name=name,
            run=replace(base.run, days=days, seed=seed, turns=turns),
            population=replace(pop, count=count),
            world=replace(
                world,
                starting_store=store,
                starting_tools=starting_tools,
                tool_durability=tool_durability,
                injury_damage=injury_damage,
                night=replace(
                    night,
                    food_per_person=food_per_person,
                    hunger_fed_recovery=fed_recovery,
                    hunger_unfed_penalty=unfed_penalty,
                    health_recovery_when_rested=rested_recovery,
                    wood_per_person=wood_per_person,
                    cold_damage=cold_damage,
                    spoilage=spoilage,
                ),
            ),
            difficulty=replace(
                d,
                death_enabled=death_enabled,
                health_floor=health_floor,
                food_consumption_multiplier=consumption,
                starvation_damage=starvation,
                migration_hungry_days=migration,
                starting_resources_multiplier=start_mult,
            ),
            actions=actions,
            ending=replace(base.ending, outcomes=outcomes, fallback_label=fallback),
        )
    )
    say(
        f"Setup '{preset.name}': {preset.population.count} villagers, {preset.run.days} days, "
        f"{len(preset.run.turns)} turns/day, seed {preset.run.seed}."
    )

    if _ask_yes_no(ask, say, "Save as a preset?", False):
        target_dir = Path(presets_dir) if presets_dir is not None else Path.cwd() / "presets"
        while True:
            save_name = _ask_text(ask, say, "Preset file name", preset.name, pattern=_NAME_RE)
            path = target_dir / f"{save_name}.toml"
            if path.exists() and not _ask_yes_no(ask, say, f"{path} exists. Overwrite it?", False):
                continue
            saved = save_preset(replace(preset, name=save_name), path)
            say(f"Saved preset to {saved}")
            return replace(preset, name=save_name), saved
    return preset, None
