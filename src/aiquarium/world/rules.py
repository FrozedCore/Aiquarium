"""World rules outside a villager's action: daily needs, damage, night resolution, outcomes.

Every number comes from the preset (D-024 / D-030). Nothing here is hardcoded game balance.
"""

from __future__ import annotations

import math

from aiquarium.presets import Preset
from aiquarium.rng import derive_rng
from aiquarium.sim.events import Event, new_event
from aiquarium.world.model import WorldState, round_half_up


def daily_need(alive_count: int, preset: Preset) -> int:
    """Food units the village needs per night: ceil(alive * food_per_person * consumption multiplier)."""
    if alive_count <= 0:
        return 0
    night = preset.world.night
    raw = alive_count * night.food_per_person * preset.difficulty.food_consumption_multiplier
    return max(1, math.ceil(raw))


def firewood_need(alive_count: int, preset: Preset) -> int:
    """Firewood units burned per night: max(1, ceil(alive * wood_per_person)); 0 when there is no firewood."""
    per_person = preset.world.night.wood_per_person
    if alive_count <= 0 or per_person <= 0:
        return 0
    return max(1, math.ceil(alive_count * per_person))


def compute_damage(health: int, amount: int, preset: Preset) -> tuple[int, bool]:
    """Return ``(new_health, died)`` after ``amount`` damage, honouring death_enabled / health_floor."""
    if preset.difficulty.death_enabled:
        new_health = max(0, health - amount)
        return new_health, new_health <= 0
    return max(preset.difficulty.health_floor, health - amount), False


def night_resolution(state: WorldState, preset: Preset, day: int) -> list[Event]:
    """Automatic end-of-day update, in this order (D-030):

    1. Meal. If the store covers ``need`` everyone is fed. Otherwise the preset's ``sharing``
       policy decides: ``roll_order`` (default) gives full shares to the first villagers in the
       roll (v01, v02, ...) - the same tail goes without every night; ``hungriest_first`` feeds
       the hungriest first; ``equal`` gives everyone the same fraction of a share; ``random``
       rotates nightly. Full-share policies feed ``k = min(alive, available * alive // need)``
       villagers at a cost of ``ceil(k * need / alive)`` units.
    2. Hunger: fed -> -= hunger_fed_recovery; unfed -> += hunger_unfed_penalty.
    3. Firewood (when ``wood_per_person > 0``): ``firewood_need`` units are burned; on a
       shortfall everyone takes ``cold_damage`` (cause ``cold``).
    4. Health: fed and hunger == 0 -> + health_recovery_when_rested (food-based recovery, also
       mends wounds). Hunger >= hunger_harm_at -> - hunger_harm_damage; hunger == 100 ->
       - starvation_damage instead (causes ``hunger`` / ``starvation``). Neither ever adds
       wounds, so a healer cannot undo them.
    5. Migration: consecutive nights ending at hunger 100 -> leaves at ``migration_hungry_days``.
    6. Spoilage: the preset's ``spoilage`` table rots a share of what is left in the store.

    Emits ``night_resolved`` first, then per villager (id order) any ``health_changed``,
    ``villager_died`` and ``villager_left``. Mutates ``state``.
    """
    night = preset.world.night
    diff = preset.difficulty
    food_res = night.food_resource
    living = state.living()  # id order
    alive_n = len(living)
    need = daily_need(alive_n, preset)
    available = state.village.store.get(food_res, 0)
    policy = night.sharing

    fed_ids: set[str] = set()
    unfed_ids: set[str] = set()
    eat_fraction = 1.0  # only used by the "equal" policy
    if alive_n == 0:
        food_used = 0
    elif available >= need:
        food_used = need
        fed_ids = {v.id for v in living}
        state.village.store[food_res] = available - need
    elif policy == "equal":
        food_used = available
        eat_fraction = available / need if need else 0.0
        state.village.store[food_res] = 0
    else:
        k = min(alive_n, (available * alive_n) // need)  # villagers that fit a full share
        if policy == "roll_order":
            order = [v.id for v in living]
        elif policy == "hungriest_first":
            order = [v.id for v in sorted(living, key=lambda v: (-v.hunger, v.id))]
        elif policy == "random":
            order = [v.id for v in living]
            derive_rng(state.seed, "night-meal", day).shuffle(order)
        else:  # pragma: no cover - presets validate the policy
            raise ValueError(f"unknown sharing policy: {policy!r}")
        fed_ids = set(order[:k])
        cost = (k * need + alive_n - 1) // alive_n if k > 0 else 0  # ceil(k * need / alive), <= available
        food_used = cost
        state.village.store[food_res] = available - cost
        unfed_ids = {v.id for v in living} - fed_ids
    fed = [v.id for v in living if v.id in fed_ids]
    unfed = [v.id for v in living if v.id in unfed_ids]

    # Firewood: burned every night; a shortfall means everyone is cold.
    wood_res = night.wood_resource
    wood_need = firewood_need(alive_n, preset)
    wood_used = 0
    cold = False
    if wood_need > 0:
        wood_avail = state.village.store.get(wood_res, 0)
        wood_used = min(wood_need, wood_avail)
        state.village.store[wood_res] = wood_avail - wood_used
        cold = wood_used < wood_need

    health_changes: dict[str, int] = {}
    reasons: dict[str, str] = {}
    died: dict[str, str] = {}
    left: dict[str, str] = {}

    def record_delta(villager_id: str, delta: int, reason: str) -> None:
        if delta:
            health_changes[villager_id] = health_changes.get(villager_id, 0) + delta
            reasons[villager_id] = reason

    for v in living:
        if policy == "equal" and alive_n and available < need:
            delta_hunger = round_half_up((1.0 - eat_fraction) * night.hunger_unfed_penalty - eat_fraction * night.hunger_fed_recovery)
            v.hunger = min(100, max(0, v.hunger + delta_hunger))
            ate = eat_fraction > 0
        elif v.id in fed_ids:
            v.hunger = max(0, v.hunger - night.hunger_fed_recovery)
            ate = True
        else:
            v.hunger = min(100, v.hunger + night.hunger_unfed_penalty)
            ate = False

        # Food-based recovery: only a fed villager with an empty stomach recovers; this also
        # mends wounds naturally. Damage from hunger or cold is never a wound.
        if ate and v.hunger == 0 and v.health < 100 and night.health_recovery_when_rested > 0:
            before = v.health
            v.health = min(100, before + night.health_recovery_when_rested)
            gained = v.health - before
            v.wounds = max(0, v.wounds - gained)
            record_delta(v.id, gained, "rested")

        if cold and night.cold_damage > 0:
            before = v.health
            new_health, is_dead = compute_damage(before, night.cold_damage, preset)
            v.health = new_health
            record_delta(v.id, new_health - before, "cold")
            if is_dead:
                v.alive = False
                died[v.id] = "cold"
                continue

        harm, cause = 0, None
        if v.hunger >= 100 and diff.starvation_damage > 0:
            harm, cause = diff.starvation_damage, "starvation"
        elif v.hunger >= night.hunger_harm_at and night.hunger_harm_damage > 0:
            harm, cause = night.hunger_harm_damage, "hunger"
        if harm:
            before = v.health
            new_health, is_dead = compute_damage(before, harm, preset)
            v.health = new_health
            record_delta(v.id, new_health - before, cause)
            if is_dead:
                v.alive = False
                died[v.id] = cause
                continue

        if v.alive:
            v.hungry_days = v.hungry_days + 1 if v.hunger >= 100 else 0
            if diff.migration_hungry_days > 0 and v.hungry_days >= diff.migration_hungry_days:
                v.left = True
                left[v.id] = "hunger"

    # Spoilage: a share of what is left in the store rots by morning.
    spoilage: dict[str, int] = {}
    for res, fraction in night.spoilage.items():
        if fraction <= 0:
            continue
        current = state.village.store.get(res, 0)
        lost = min(current, round_half_up(current * fraction))
        if lost > 0:
            state.village.store[res] = current - lost
            spoilage[res] = lost

    share_info = {"policy": policy}
    if policy == "equal" and alive_n and available < need:
        share_info["fraction"] = round(eat_fraction, 4)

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
            sharing=share_info,
            hunger={v.id: v.hunger for v in living},
            health_changes=health_changes,
            firewood={"resource": wood_res, "need": wood_need, "used": wood_used, "shortfall": cold},
            spoilage=spoilage,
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
