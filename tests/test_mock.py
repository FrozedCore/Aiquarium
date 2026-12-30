import support

import unittest
from dataclasses import replace

from aiquarium.agents.prompt import build_action_request, build_policy_view
from aiquarium.llm.base import LLMRequest
from aiquarium.llm.mock import MockProvider, decide
from aiquarium.presets import load_preset
from aiquarium.world.actions import extract_json, validate_action
from aiquarium.world.population import create_world

SEED = 42


def by_profession(state, profession):
    return next(v for v in state.villagers if v.professions[0] == profession)


class MockTestBase(unittest.TestCase):
    def setUp(self):
        self.preset = load_preset("default")
        self.state = create_world(self.preset, seed=SEED)
        self.provider = MockProvider()

    def view(self, villager):
        return build_policy_view(self.state, villager, self.preset, day=1, turn=0)

    def decision(self, villager):
        return decide(self.view(villager))


class InitialDecisionsTests(MockTestBase):
    def test_farmer_farms_woodcutter_gathers_wood(self):
        self.assertEqual(self.decision(by_profession(self.state, "farming")), {"action": "farm"})
        self.assertEqual(self.decision(by_profession(self.state, "woodcutting")), {"action": "gather_wood"})

    def test_smith_crafts_while_tools_are_below_target(self):
        smith = by_profession(self.state, "smithing")
        self.assertEqual(self.decision(smith), {"action": "craft_tool"})  # 2 tools < target 3
        self.state.village.tools = [8, 8, 8]
        self.assertEqual(self.decision(smith), {"action": "rest"})

    def test_smith_gathers_wood_when_wood_is_missing(self):
        self.state.village.store["wood"] = 1
        smith = by_profession(self.state, "smithing")
        self.assertEqual(self.decision(smith), {"action": "rest"})  # no woodcutting skill
        view = self.view(smith)
        view["villager"]["skills"]["woodcutting"] = 2  # a smith who can also chop
        self.assertEqual(decide(view), {"action": "gather_wood"})

    def test_forager_gathers_herbs_when_low_and_rests_when_plentiful(self):
        forager = by_profession(self.state, "foraging")
        self.assertEqual(self.decision(forager), {"action": "gather_herbs"})  # 8 herbs < 10
        self.state.village.store["herbs"] = 12
        self.assertEqual(self.decision(forager), {"action": "rest"})
        self.state.village.store["herbs"] = 5
        self.assertEqual(self.decision(forager), {"action": "gather_herbs"})

    def test_healer_rests_when_everyone_is_healthy(self):
        self.assertEqual(self.decision(by_profession(self.state, "healing")), {"action": "rest"})


class SituationDecisionsTests(MockTestBase):
    def test_healer_treats_the_worst_wounds_first(self):
        healer = by_profession(self.state, "healing")
        farmer = by_profession(self.state, "farming")
        woodcutter = by_profession(self.state, "woodcutting")
        farmer.wounds, farmer.health = 15, 85
        woodcutter.wounds, woodcutter.health = 10, 90
        self.assertEqual(self.decision(healer), {"action": "heal", "params": {"target": farmer.id}})
        farmer.wounds, farmer.health = 0, 100
        self.assertEqual(self.decision(healer), {"action": "heal", "params": {"target": woodcutter.id}})

    def test_healer_ignores_hunger_only_weakness(self):
        # health lost to hunger is not a wound: there is nothing for herbs to mend (D-030)
        healer = by_profession(self.state, "healing")
        farmer = by_profession(self.state, "farming")
        farmer.health, farmer.wounds = 60, 0
        self.assertEqual(self.decision(healer), {"action": "rest"})

    def test_healer_without_herbs_cannot_heal(self):
        healer = by_profession(self.state, "healing")
        farmer = by_profession(self.state, "farming")
        farmer.wounds, farmer.health = 15, 85
        self.state.village.store["herbs"] = 0
        self.assertEqual(self.decision(healer), {"action": "rest"})

    def test_low_health_rests_even_for_farmers(self):
        farmer = by_profession(self.state, "farming")
        farmer.health = 39
        self.assertEqual(self.decision(farmer), {"action": "rest"})
        farmer.health = 40
        self.assertEqual(self.decision(farmer), {"action": "farm"})

    def test_food_emergency_makes_idle_villagers_forage(self):
        # emergency = store holds less than half a day's need (12 for 6 villagers); anyone can forage
        self.state.village.store["food"] = 10
        for profession in ("foraging", "smithing", "healing", "woodcutting"):
            with self.subTest(profession=profession):
                self.assertEqual(self.decision(by_profession(self.state, profession)), {"action": "forage"})

    def test_farmer_keeps_farming_in_an_emergency(self):
        self.state.village.store["food"] = 10
        self.assertEqual(self.decision(by_profession(self.state, "farming")), {"action": "farm"})

    def test_skilled_food_producer_prefers_farm_over_forage(self):
        forager = by_profession(self.state, "foraging")
        self.state.village.store["food"] = 10
        self.assertEqual(self.decision(forager), {"action": "forage"})
        view = self.view(forager)
        view["villager"]["skills"]["farming"] = 2  # farm: 0.75*2 = 1.5 -> beats forage base 1.0
        self.assertEqual(decide(view), {"action": "farm"})

    def test_no_emergency_at_normal_store_levels(self):
        self.state.village.store["food"] = 19  # the baseline stock hover; >= 0.5 * need (12)
        self.assertEqual(self.decision(by_profession(self.state, "smithing")), {"action": "craft_tool"})
        self.assertEqual(self.decision(by_profession(self.state, "foraging")), {"action": "gather_herbs"})
        self.assertEqual(self.decision(by_profession(self.state, "woodcutting")), {"action": "gather_wood"})

    def test_starving_villagers_rest_instead_of_working(self):
        self.state.village.store["food"] = 10
        farmer = by_profession(self.state, "farming")
        farmer.health = 39
        self.assertEqual(self.decision(farmer), {"action": "rest"})  # own health below 40 comes first

    def test_inactive_professions_only_rest(self):
        provider = MockProvider(inactive_professions={"smithing"})
        smith = by_profession(self.state, "smithing")
        farmer = by_profession(self.state, "farming")
        req = build_action_request(self.state, smith, self.preset, 1, 0)
        self.assertEqual(extract_json(provider.complete(req).text)["action"], "rest")
        req = build_action_request(self.state, farmer, self.preset, 1, 0)
        self.assertEqual(extract_json(provider.complete(req).text)["action"], "farm")


class MockProviderContractTests(MockTestBase):
    def test_every_villager_reply_is_valid_json_action(self):
        for villager in self.state.villagers:
            with self.subTest(villager=villager.id):
                req = build_action_request(self.state, villager, self.preset, 1, 0)
                resp = self.provider.complete(req)
                action = validate_action(extract_json(resp.text), self.state, self.preset, villager.id)
                self.assertIn(action.name, self.preset.actions)

    def test_response_is_deterministic_and_flagged_estimated(self):
        farmer = by_profession(self.state, "farming")
        req = build_action_request(self.state, farmer, self.preset, 1, 0)
        a = self.provider.complete(req)
        b = self.provider.complete(req)
        self.assertEqual(a, b)
        self.assertTrue(a.estimated)
        self.assertEqual(a.model, "mock-rule-v1")
        self.assertEqual(a.finish_reason, "stop")
        self.assertEqual(a.latency_ms, 0)
        self.assertGreater(a.prompt_tokens, 0)
        self.assertGreater(a.completion_tokens, 0)

    def test_uses_canonical_json_and_ignores_messages(self):
        farmer = by_profession(self.state, "farming")
        req = build_action_request(self.state, farmer, self.preset, 1, 0)
        altered = LLMRequest(messages=[], max_tokens=1, temperature=0.0, purpose="action", villager_id=farmer.id, meta=req.meta)
        self.assertEqual(self.provider.complete(req).text, self.provider.complete(altered).text)
        self.assertEqual(self.provider.complete(req).text, '{"action": "farm"}')

    def test_protocol_and_attributes(self):
        from aiquarium.llm.base import LLMProvider

        self.assertIsInstance(self.provider, LLMProvider)
        self.assertEqual(self.provider.name, "mock")
        self.assertEqual(self.provider.model_name, "mock-rule-v1")

    def test_works_for_every_shipped_preset(self):
        for preset in [load_preset(n) for n in ("default", "gentle", "harsh", "famine", "small_band", "crowded")]:
            with self.subTest(preset=preset.name):
                state = create_world(preset, seed=SEED)
                for villager in state.villagers:
                    req = build_action_request(state, villager, preset, 1, 0)
                    resp = self.provider.complete(req)
                    validate_action(extract_json(resp.text), state, preset, villager.id)

    def test_view_does_not_alias_world_state(self):
        view = self.view(by_profession(self.state, "farming"))
        view["store"]["food"] = -999
        view["tools"].append(1)
        self.assertEqual(self.state.village.store["food"], 30)
        self.assertEqual(self.state.village.tools, [8, 8])

    def test_view_exposes_wounds_for_the_policy(self):
        farmer = by_profession(self.state, "farming")
        farmer.wounds = 15
        view = self.view(farmer)
        self.assertEqual(view["villager"]["wounds"], 15)
        self.assertEqual(next(w for w in view["villagers"] if w["id"] == farmer.id)["wounds"], 15)

    def test_tool_target_counts_only_villagers_who_benefit(self):
        preset = replace(self.preset, world=replace(self.preset.world, starting_tools=3))
        state = create_world(preset, seed=SEED)
        smith = by_profession(state, "smithing")
        view = build_policy_view(state, smith, preset, 1, 0)
        # 2 farmers + 1 woodcutter benefit from tools -> target 3, stock is 3 -> no crafting
        self.assertEqual(decide(view), {"action": "rest"})


if __name__ == "__main__":
    unittest.main()
