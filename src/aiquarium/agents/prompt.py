"""Builds the LLM request for one villager's action.

M1 uses a placeholder prompt: the mock provider ignores the messages and reads the structured
policy view in ``request.meta["view"]``. M2 replaces the messages with the versioned prompt and
keeps the same policy view.
"""

from __future__ import annotations

from typing import Any

from aiquarium.llm.base import LLMMessage, LLMRequest
from aiquarium.presets import Preset
from aiquarium.world.model import Villager, WorldState
from aiquarium.world.rules import daily_need

PROMPT_VERSION = "m1-placeholder"


def build_policy_view(state: WorldState, villager: Villager, preset: Preset, day: int, turn: int) -> dict[str, Any]:
    """Structured snapshot handed to the mock policy (and usable for logging)."""
    return {
        "day": day,
        "turn": turn,
        "turn_name": preset.run.turns[turn],
        "villager": {
            "id": villager.id,
            "name": villager.name,
            "professions": list(villager.professions),
            "skills": dict(villager.skills),
            "health": villager.health,
            "hunger": villager.hunger,
        },
        "villagers": [
            {
                "id": v.id,
                "name": v.name,
                "professions": list(v.professions),
                "skills": dict(v.skills),
                "health": v.health,
                "alive": v.alive,
                "left": v.left,
            }
            for v in state.villagers
        ],
        "store": dict(state.village.store),
        "tools": list(state.village.tools),
        "food_resource": preset.world.night.food_resource,
        "daily_need": daily_need(len(state.living()), preset),
        "actions": {
            name: {
                "kind": spec.kind,
                "skill": spec.skill,
                "min_skill": spec.min_skill,
                "resource": spec.resource,
                "base": spec.base,
                "per_skill": spec.per_skill,
                "tool_multiplier": spec.tool_multiplier,
                "costs": dict(spec.costs),
                "health_gain": spec.health_gain,
            }
            for name, spec in preset.actions.items()
        },
        "preset": preset.name,
    }


def build_action_request(
    state: WorldState,
    villager: Villager,
    preset: Preset,
    day: int,
    turn: int,
    *,
    max_tokens: int = 300,
    temperature: float = 0.7,
) -> LLMRequest:
    view = build_policy_view(state, villager, preset, day, turn)
    system = "You are a villager in a small medieval village. Choose one action and reply with a single JSON object."
    user = (
        f"{villager.name} ({', '.join(villager.professions)}): health {villager.health}/100, hunger {villager.hunger}/100. "
        f"Store: {view['store']}. Tools: {len(view['tools'])}. Day {day}, {view['turn_name']}."
    )
    return LLMRequest(
        messages=[LLMMessage("system", system), LLMMessage("user", user)],
        max_tokens=max_tokens,
        temperature=temperature,
        purpose="action",
        villager_id=villager.id,
        meta={"view": view},
    )
