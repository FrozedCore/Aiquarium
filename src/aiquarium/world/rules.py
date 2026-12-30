"""World rules outside a villager's action: daily food need, damage, night resolution, outcomes.

Every number comes from the preset (D-024). Nothing here is hardcoded game balance.
"""

from __future__ import annotations

import math

from aiquarium.presets import Preset
from aiquarium.rng import derive_rng
from aiquarium.sim.events import Event, new_event
from aiquarium.world.model import WorldState


def daily_need(alive_count: int, preset: Preset) -> int:
    """Food units the village needs per night: ceil(alive * food_per_person * consumption multiplier)."""
    if alive_count <= 0:
        return 0
    night = preset.world.night
    raw = alive_count * night.food_per_person * preset.difficulty.food_consumption_multiplier
    return max(1, math.ceil(raw))


def compute_damage(health: int, amount: int, preset: Preset) -> tuple[int, bool]:
    """Return ``(new_health, died)`` after ``amount`` damage, honouring death_enabled / health_floor."""
    if preset.difficulty.death_enabled:
        new_health = max(0, health - amount)
        return new_health, new_health <= 0
    return max(preset.difficulty.health_floor, health - amount), False


def night_resolution(state: WorldState, preset: Preset, day: int) -> list[Event]:
    """Automatic end-of-day update: meal, hunger, health, death, migration.

    Emits, in order: ``night_resolved``, then per villager (id order) any ``health_changed``,
    ``villager_died`` and ``villager_left`` events. Mutates ``state``.
    """
    night = preset.world.night
    diff = preset.difficulty
    food_res = night.food_resource
    living = state.living()  # id order
    need = daily_need(len(living), preset)
    available = state.village.store.get(food_res, 0)

    if available >= need or not living:
        food_used = need if living else 0
        fed_ids = {v.id for v in living}
        state.village.store[food_res] = max(0, available - food_used)
    else:
        # Not enough for everyone: full shares go to as many villagers as the store can cover,
        # in seeded order. A share costs need / alive food units.
        alive_n = len(living)
        k = min(alive_n, (available * alive_n) // need)  # villagers that fit a full share
        cost = (k * need + alive_n - 1) // alive_n if k > 0 else 0  # ceil(k * need / alive), <= available
        order = [v.id for v in living]
        derive_rng(state.seed, "night-meal", day).shuffle(order)
        fed_ids = set(order[:k])
        food_used = cost
        state.village.store[food_res] = available - cost
    fed = [v.id for v in living if v.id in fed_ids]
    unfed = [v.id for v in living if v.id not in fed_ids]

    health_changes: dict[str, int] = {}
    reasons: dict[str, str] = {}
    died: dict[str, str] = {}
    left: dict[str, str] = {}

    for v in living:
        if v.id in fed_ids:
            v.hunger = max(0, v.hunger - night.hunger_fed_recovery)
        else:
            v.hunger = min(100, v.hunger + night.hunger_unfed_penalty)

        if v.id in fed_ids and v.hunger == 0 and v.health < 100 and night.health_recovery_when_rested > 0:
            before = v.health
            v.health = min(100, before + night.health_recovery_when_rested)
            if v.health != before:
                health_changes[v.id] = v.health - before
                reasons[v.id] = "rested"

        if v.hunger >= 100 and diff.starvation_damage > 0:
            before = v.health
            new_health, is_dead = compute_damage(before, diff.starvation_damage, preset)
            v.health = new_health
            if v.health != before:
                health_changes[v.id] = health_changes.get(v.id, 0) + (v.health - before)
                reasons[v.id] = "starvation"
            if is_dead:
                v.alive = False
                died[v.id] = "starvation"
                continue

        if v.alive:
            v.hungry_days = v.hungry_days + 1 if v.hunger >= 100 else 0
            if diff.migration_hungry_days > 0 and v.hungry_days >= diff.migration_hungry_days:
                v.left = True
                left[v.id] = "hunger"

    events: list[Event] = [
        new_event(
            state,
            day,
            -1,
            "night_resolved",
            day=day,
            need=need,
            food_used=food_used,
            resource=food_res,
            fed=fed,
            unfed=unfed,
            hunger={v.id: v.hunger for v in living},
            health_changes=health_changes,
        )
    ]
    for v in living:
        if v.id in health_changes:
            events.append(
                new_event(
                    state,
                    day,
                    -1,
                    "health_changed",
                    actor=None,
                    villager=v.id,
                    name=v.name,
                    delta=health_changes[v.id],
                    health=v.health,
                    reason=reasons.get(v.id, "night"),
                )
            )
        if v.id in died:
            events.append(new_event(state, day, -1, "villager_died", actor=None, villager=v.id, name=v.name, cause=died[v.id]))
        if v.id in left:
            events.append(new_event(state, day, -1, "villager_left", actor=None, villager=v.id, name=v.name, reason=left[v.id]))
    return events


def evaluate_outcome(state: WorldState, preset: Preset) -> str:
    """Return the outcome label of the first ending rule that matches (else the fallback label)."""
    alive = len(state.living())
    starting = state.starting_population or 1
    fraction = alive / starting
    need = daily_need(alive, preset)
    food = state.village.store.get(preset.world.night.food_resource, 0)
    food_days = (food / need) if alive > 0 and need > 0 else 0.0
    for rule in preset.ending.outcomes:
        if fraction + 1e-9 >= rule.min_survivors_fraction and food_days + 1e-9 >= rule.min_food_days:
            return rule.label
    return preset.ending.fallback_label
