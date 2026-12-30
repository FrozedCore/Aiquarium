"""Deterministic rule-based villager policy that speaks the LLMProvider interface (D-007).

It reads the structured policy view in ``request.meta["view"]`` and returns canonical JSON text,
so the engine's parsing/validation pipeline is exercised exactly as with a real model.
No randomness: the same view always gives the same reply.

These thresholds are *policy* choices of the mock villager (not world rules); world numbers all
come from the preset.
"""

from __future__ import annotations

import json
from collections.abc import Iterable
from typing import Any

from aiquarium.llm.base import LLMRequest, LLMResponse

MODEL_NAME = "mock-rule-v1"

LOW_HEALTH = 40  # below this, a villager rests
FOOD_EMERGENCY_DAYS = 0.5  # help produce food when the store holds less than this share of one day's need
STOCK_PLENTY = 10  # stop producing a healing-cost resource once the store holds this many


class MockProvider:
    name = "mock"
    model_name = MODEL_NAME

    def __init__(self, inactive_professions: Iterable[str] = ()) -> None:
        """``inactive_professions``: villagers whose primary profession is listed only ever rest
        (used by scenario tests, e.g. a smith who refuses to work)."""
        self.inactive_professions = frozenset(inactive_professions)

    def complete(self, request: LLMRequest) -> LLMResponse:
        view = request.meta["view"]
        decision = decide(view, self.inactive_professions)
        text = json.dumps(decision, sort_keys=True, ensure_ascii=True)
        prompt_tokens = sum(max(1, len(m.content) // 4) for m in request.messages)
        completion_tokens = max(1, len(text) // 4)
        return LLMResponse(
            text=text,
            prompt_tokens=prompt_tokens,
            completion_tokens=completion_tokens,
            model=MODEL_NAME,
            finish_reason="stop",
            latency_ms=0,
            estimated=True,
        )


def _yield_of(spec: dict[str, Any], skill: int) -> float:
    return spec["base"] + spec["per_skill"] * skill


def _can_afford(store: dict[str, int], costs: dict[str, int]) -> bool:
    return all(store.get(resource, 0) >= amount for resource, amount in costs.items())


def _tool_target(alive: list[dict[str, Any]], actions: dict[str, dict[str, Any]]) -> int:
    """How many tools the village wants: one per living villager whose work a tool improves."""
    count = 0
    for w in alive:
        for spec in actions.values():
            if spec["kind"] == "produce" and spec["tool_multiplier"] > 1.0:
                if _yield_of(spec, w["skills"].get(spec["skill"], 0)) > 0:
                    count += 1
                    break
    return count


def decide(view: dict[str, Any], inactive: frozenset[str] = frozenset()) -> dict[str, Any]:
    v = view["villager"]
    skills = v["skills"]
    store = view["store"]
    tools = view["tools"]
    actions = view["actions"]
    food_res = view["food_resource"]
    need = view["daily_need"]
    alive = [w for w in view["villagers"] if w["alive"] and not w["left"]]

    rest_name = next((n for n, s in actions.items() if s["kind"] == "rest"), None)
    idle_name = next((n for n, s in actions.items() if s["kind"] == "idle"), None)

    def rest() -> dict[str, Any]:
        name = rest_name or idle_name
        return {"action": name} if name else {"action": "idle"}

    def act(name: str, params: dict[str, Any] | None = None) -> dict[str, Any]:
        return {"action": name, "params": params} if params else {"action": name}

    # Scenario hook: listed primary professions never work.
    if v["professions"] and v["professions"][0] in inactive:
        return rest()

    def best_produce(resource: str) -> str | None:
        best_name: str | None = None
        best_yield = 0.0
        for name, spec in actions.items():
            if spec["kind"] != "produce" or spec["resource"] != resource:
                continue
            y = _yield_of(spec, skills.get(spec["skill"], 0))
            if y > 0 and (best_name is None or y > best_yield):
                best_name, best_yield = name, y
        return best_name

    heal_entry = next(((n, s) for n, s in actions.items() if s["kind"] == "heal"), None)
    craft_entry = next(((n, s) for n, s in actions.items() if s["kind"] == "craft_tool"), None)
    heal_resources = set(heal_entry[1]["costs"]) if heal_entry else set()

    # 1. Own health is low: rest.
    if v["health"] < LOW_HEALTH:
        return rest()

    # 2. Food is short: help produce food if I am able to. Anyone can forage a little;
    #    a farmer farms. In a real emergency idle professions pitch in (D-030).
    if store.get(food_res, 0) < FOOD_EMERGENCY_DAYS * need:
        food_action = best_produce(food_res)
        if food_action:
            return act(food_action)

    # 3. Healer duty: treat the villager with the most wounds (herbs mend wounds only),
    #    or gather the herb the treatment needs.
    if heal_entry is not None:
        heal_name, heal_spec = heal_entry
        if skills.get(heal_spec["skill"], 0) >= heal_spec["min_skill"]:
            patients = [w for w in alive if w.get("wounds", 0) > 0]
            if patients:
                if _can_afford(store, heal_spec["costs"]):
                    target = min(patients, key=lambda w: (-w["wounds"], w["health"], w["id"]))
                    return act(heal_name, {"target": target["id"]})
                for cost_res in heal_spec["costs"]:
                    gather = best_produce(cost_res)
                    if gather:
                        return act(gather)

    # 4. Smith duty: keep enough tools in stock, gathering the material if it runs out.
    if craft_entry is not None:
        craft_name, craft_spec = craft_entry
        if skills.get(craft_spec["skill"], 0) >= craft_spec["min_skill"]:
            target_tools = _tool_target(alive, actions)
            if len(tools) < target_tools:
                if _can_afford(store, craft_spec["costs"]):
                    return act(craft_name)
                for cost_res in craft_spec["costs"]:
                    gather = best_produce(cost_res)
                    if gather:
                        return act(gather)

    # 5. Default: best produce action of my primary profession, unless that resource is
    #    already plentiful and is only used up by healing.
    if v["professions"]:
        primary = v["professions"][0]
        choices = [
            (name, spec)
            for name, spec in actions.items()
            if spec["kind"] == "produce"
            and spec["skill"] == primary
            and _yield_of(spec, skills.get(primary, 0)) > 0
            and not (spec["resource"] in heal_resources and store.get(spec["resource"], 0) >= STOCK_PLENTY)
        ]
        if choices:
            name, _spec = max(choices, key=lambda item: (_yield_of(item[1], skills.get(primary, 0)), item[0]))
            return act(name)

    # 6. Nothing useful to do.
    return rest()
