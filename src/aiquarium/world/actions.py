"""Actions: extract JSON from a model reply, validate it, and apply it to the world.

Action names, skills, yields, costs and the rest all come from the preset's ``[actions.*]``
tables; this module only implements the kinds (produce, craft_tool, heal, rest, talk, idle).
"""

from __future__ import annotations

import json
import re
from dataclasses import dataclass, field
from typing import Any

from aiquarium.presets import ActionSpec, Preset
from aiquarium.rng import derive_rng
from aiquarium.sim.events import Event, new_event
from aiquarium.world.model import Villager, WorldState, round_half_up
from aiquarium.world.rules import compute_damage

MAX_SAY = 300

# Characters some models emit instead of plain ASCII quotes/apostrophes.
_SMART_QUOTES = str.maketrans({"\u201c": '"', "\u201d": '"', "\u2018": "'", "\u2019": "'", "\u00ab": '"', "\u00bb": '"'})
_FENCE_RE = re.compile(r"^```[A-Za-z0-9_-]*\s*\n?(.*?)\n?```$", re.DOTALL)
_TRAILING_COMMA_RE = re.compile(r",\s*([}\]])")


class ActionError(ValueError):
    """Raised when a reply is not a valid action for the current state."""


@dataclass(frozen=True)
class Action:
    name: str
    params: dict[str, Any] = field(default_factory=dict)
    say: str | None = None


# --------------------------------------------------------------------------- extract / validate


def extract_json(text: str) -> Any:
    """Parse the JSON object in a model reply.

    Tolerates surrounding whitespace/prose, markdown code fences, smart quotes and trailing
    commas before ``}`` or ``]``. Raises ``ValueError`` when no JSON object can be recovered.
    """
    if not isinstance(text, str):
        raise ValueError("reply is not text")
    s = text.strip().translate(_SMART_QUOTES)
    match = _FENCE_RE.match(s)
    if match:
        s = match.group(1).strip()
    start = s.find("{")
    end = s.rfind("}")
    if start == -1 or end < start:
        raise ValueError("no JSON object found in the reply")
    candidate = s[start : end + 1]
    for attempt in (candidate, _TRAILING_COMMA_RE.sub(r"\1", candidate)):
        try:
            return json.loads(attempt)
        except json.JSONDecodeError:
            continue
    snippet = candidate if len(candidate) <= 80 else candidate[:77] + "..."
    raise ValueError(f"reply is not valid JSON: {snippet!r}")


def _check_params(params: dict[str, Any], allowed: set[str], name: str) -> None:
    unknown = sorted(set(params) - allowed)
    if unknown:
        raise ActionError(f"{name}: unexpected param(s): {', '.join(unknown)}")


def _living_target(state: WorldState, target: Any, name: str) -> Villager:
    if not isinstance(target, str) or not target:
        raise ActionError(f"{name} needs params.target (a villager id)")
    try:
        villager = state.villager(target)
    except KeyError:
        raise ActionError(f"{name}: unknown villager {target!r}") from None
    if not villager.is_present():
        raise ActionError(f"{name}: {villager.name} ({villager.id}) is not living in the village")
    return villager


def validate_action(obj: Any, state: WorldState, preset: Preset, actor_id: str) -> Action:
    """Check a decoded reply against the action schema and the current state; return a clean Action."""
    if not isinstance(obj, dict):
        raise ActionError("reply must be a JSON object")
    unknown = sorted(set(obj) - {"action", "params", "say"})
    if unknown:
        raise ActionError(f"unknown field(s): {', '.join(unknown)}")
    name = obj.get("action")
    if not isinstance(name, str) or name not in preset.actions:
        raise ActionError(f"unknown action {name!r}; allowed: {', '.join(sorted(preset.actions))}")
    spec = preset.actions[name]

    params = obj.get("params", {})
    if params is None:
        params = {}
    if not isinstance(params, dict):
        raise ActionError("params must be an object")

    say = obj.get("say")
    if say is not None and not isinstance(say, str):
        raise ActionError("say must be a string")
    if isinstance(say, str):
        if len(say) > MAX_SAY:
            raise ActionError(f"say is too long ({len(say)} chars, max {MAX_SAY})")
        say = say.strip() or None

    if spec.kind == "heal":
        _check_params(params, {"target"}, name)
        target = _living_target(state, params.get("target"), name)
        return Action(name, {"target": target.id}, say)
    if spec.kind == "talk":
        _check_params(params, {"target"}, name)
        target = _living_target(state, params.get("target"), name)
        if target.id == actor_id:
            raise ActionError("you cannot talk to yourself; pick another villager as target")
        if not say:
            raise ActionError("talk needs a non-empty 'say'")
        return Action(name, {"target": target.id}, say)

    _check_params(params, set(), name)
    return Action(name, {}, say)


# --------------------------------------------------------------------------- apply


def _roll_injury(seed: int, day: int, turn: int, villager_id: str, chance: float) -> bool:
    if chance <= 0.0:
        return False
    return derive_rng(seed, "injury", day, turn, villager_id).random() < chance


def _missing_requirements(state: WorldState, actor: Villager, spec: ActionSpec) -> str | None:
    skill = actor.skills.get(spec.skill, 0) if spec.skill else 0
    if skill < spec.min_skill:
        return f"needs {spec.skill} skill {spec.min_skill} (has {skill})"
    for resource, amount in spec.costs.items():
        have = state.village.store.get(resource, 0)
        if have < amount:
            return f"needs {amount} {resource} (store has {have})"
    return None


def _injury_details(actor: Villager, preset: Preset) -> list[tuple[str, dict[str, Any]]]:
    before = actor.health
    new_health, died = compute_damage(before, preset.world.injury_damage, preset)
    actor.health = new_health
    dealt = before - new_health
    if dealt > 0:
        actor.wounds = min(actor.health, actor.wounds + dealt)  # injuries are wounds: a healer can mend them
    details: list[tuple[str, dict[str, Any]]] = []
    if new_health != before:
        details.append(
            (
                "injured",
                {"villager": actor.id, "name": actor.name, "damage": dealt, "health": new_health, "wounds": actor.wounds},
            )
        )
    if died and actor.alive:
        actor.alive = False
        details.append(("villager_died", {"villager": actor.id, "name": actor.name, "cause": "injury"}))
    return details


def apply_action(
    state: WorldState,
    actor_id: str,
    action: Action,
    preset: Preset,
    day: int,
    turn: int,
    seed: int,
) -> list[Event]:
    """Apply a validated action, mutating ``state``; return its events in narrative order."""
    actor = state.villager(actor_id)
    spec = preset.actions[action.name]
    kind = spec.kind
    outcome: dict[str, Any] = {"kind": kind, "ok": True}
    details: list[tuple[str, dict[str, Any]]] = []
    target_v: Villager | None = None
    store = state.village.store

    if kind == "produce":
        skill = actor.skills.get(spec.skill, 0) if spec.skill else 0
        base_yield = spec.base + spec.per_skill * skill
        # Hungry hands work less (D-030): linear from x1 at hunger 0 to x(1 - penalty) at hunger 100.
        work_multiplier = 1.0 - preset.world.hunger_work_penalty * actor.hunger / 100.0
        used_tool = False
        tool_broke = False
        # A tool is used automatically when it would help, if one is available. The
        # lowest remaining durability is used up first (deterministic choice).
        if spec.tool_multiplier != 1.0 and base_yield > 0 and work_multiplier > 0 and state.village.tools:
            idx = min(range(len(state.village.tools)), key=lambda i: (state.village.tools[i], i))
            state.village.tools[idx] -= 1
            used_tool = True
            if state.village.tools[idx] <= 0:
                del state.village.tools[idx]
                tool_broke = True
        gain = round_half_up(base_yield * (spec.tool_multiplier if used_tool else 1.0) * work_multiplier)
        before = store.get(spec.resource, 0)
        store[spec.resource] = before + gain
        outcome.update(resource=spec.resource, amount=gain, skill=skill, tool_used=used_tool, work_multiplier=round(work_multiplier, 4))
        details.append(
            ("store_changed", {"resource": spec.resource, "delta": gain, "before": before, "after": before + gain, "reason": action.name})
        )
        if tool_broke:
            details.append(("tool_broken", {"tools_left": len(state.village.tools)}))
        if _roll_injury(seed, day, turn, actor_id, spec.injury_chance):
            details.extend(_injury_details(actor, preset))

    elif kind == "craft_tool":
        missing = _missing_requirements(state, actor, spec)
        if missing is not None:
            outcome.update(ok=False, reason=missing)
        else:
            for resource, amount in spec.costs.items():
                before = store[resource]
                store[resource] = before - amount
                details.append(
                    ("store_changed", {"resource": resource, "delta": -amount, "before": before, "after": before - amount, "reason": action.name})
                )
            state.village.tools.append(preset.world.tool_durability)
            outcome.update(tool_durability=preset.world.tool_durability, tools=len(state.village.tools))
            details.append(("tool_crafted", {"tools_left": len(state.village.tools)}))
            if _roll_injury(seed, day, turn, actor_id, spec.injury_chance):
                details.extend(_injury_details(actor, preset))

    elif kind == "heal":
        target_v = state.villager(action.params["target"])
        missing = _missing_requirements(state, actor, spec)
        if missing is not None:
            outcome.update(ok=False, reason=missing)
        elif target_v.wounds <= 0:
            # Herbs mend wounds only; health lost to hunger or cold is cured by food and rest (D-030).
            outcome.update(ok=False, reason=f"{target_v.name} has no wounds to treat (herbs do not cure hunger or cold)")
        else:
            for resource, amount in spec.costs.items():
                before = store[resource]
                store[resource] = before - amount
                details.append(
                    ("store_changed", {"resource": resource, "delta": -amount, "before": before, "after": before - amount, "reason": action.name})
                )
            skill = actor.skills.get(spec.skill, 0) if spec.skill else 0
            healing = round_half_up(spec.base + spec.per_skill * skill)
            restorable = max(0, min(healing, target_v.wounds, 100 - target_v.health))
            before_health = target_v.health
            target_v.health = before_health + restorable
            target_v.wounds -= restorable
            delta = restorable
            outcome.update(
                target=target_v.id, target_name=target_v.name, healed=delta, health=target_v.health, wounds_left=target_v.wounds
            )
            details.append(
                ("health_changed", {"villager": target_v.id, "name": target_v.name, "delta": delta, "health": target_v.health, "reason": "healed"})
            )

    elif kind == "rest":
        before_health = actor.health
        actor.health = min(100, before_health + round_half_up(spec.health_gain))
        delta = actor.health - before_health
        outcome.update(healed=delta, health=actor.health)
        if delta:
            details.append(
                ("health_changed", {"villager": actor.id, "name": actor.name, "delta": delta, "health": actor.health, "reason": "rest"})
            )

    elif kind == "talk":
        target_v = state.villager(action.params["target"])
        outcome.update(target=target_v.id, target_name=target_v.name)

    elif kind == "idle":
        pass

    else:  # pragma: no cover - presets validate kinds
        raise ActionError(f"unsupported action kind: {kind}")

    events: list[Event] = [
        new_event(
            state,
            day,
            turn,
            "villager_acted",
            actor=actor_id,
            villager=actor_id,
            name=actor.name,
            action=action.name,
            params=dict(action.params),
            say=action.say,
            outcome=outcome,
        )
    ]
    if action.say:
        if kind == "talk" and target_v is not None:
            events.append(
                new_event(
                    state,
                    day,
                    turn,
                    "speech",
                    actor=actor_id,
                    **{"from": actor_id, "from_name": actor.name, "to": target_v.id, "to_name": target_v.name, "text": action.say, "public": False},
                )
            )
        else:
            events.append(
                new_event(
                    state,
                    day,
                    turn,
                    "speech",
                    actor=actor_id,
                    **{"from": actor_id, "from_name": actor.name, "to": None, "to_name": None, "text": action.say, "public": True},
                )
            )
    for type_, payload in details:
        events.append(new_event(state, day, turn, type_, actor=actor_id, **payload))
    return events
