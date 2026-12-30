import support

import unittest
from dataclasses import replace

from aiquarium.presets import load_preset
from aiquarium.world.actions import (
    MAX_SAY,
    Action,
    ActionError,
    apply_action,
    extract_json,
    validate_action,
)
from aiquarium.world.population import create_world

SEED = 42


def calm(preset):
    """Same preset with every injury chance set to 0 (so effect tests are not disturbed by random wounds)."""
    return replace(preset, actions={k: (replace(v, injury_chance=0.0) if v.injury_chance else v) for k, v in preset.actions.items()})


def fresh(preset=None, seed=SEED):
    preset = calm(load_preset("default")) if preset is None else preset
    return create_world(preset, seed=seed), preset


def by_profession(state, profession):
    return next(v for v in state.villagers if v.professions[0] == profession)


def run(state, preset, vid, obj, day=1, turn=0, seed=SEED):
    action = validate_action(obj, state, preset, vid) if isinstance(obj, dict) else obj
    return apply_action(state, vid, action, preset, day, turn, seed)


def types(events):
    return [e.type for e in events]


class ExtractJsonTests(unittest.TestCase):
    def test_plain_json(self):
        self.assertEqual(extract_json('{"action": "farm"}'), {"action": "farm"})

    def test_code_fences(self):
        self.assertEqual(extract_json('```json\n{"action": "rest"}\n```'), {"action": "rest"})
        self.assertEqual(extract_json('```\n{"action": "rest"}\n```'), {"action": "rest"})

    def test_prose_around_json(self):
        self.assertEqual(extract_json('Sure! {"action": "rest", "say": "hi"} hope that helps'), {"action": "rest", "say": "hi"})

    def test_prose_and_fence(self):
        self.assertEqual(extract_json('Here you go:\n```json\n{"action": "idle"}\n```\nDone.'), {"action": "idle"})

    def test_smart_quotes(self):
        self.assertEqual(extract_json("{\u201caction\u201d: \u201crest\u201d, \u201csay\u201d: \u201cit\u2019s fine\u201d}"), {"action": "rest", "say": "it's fine"})

    def test_trailing_commas(self):
        self.assertEqual(extract_json('{"action": "rest", "params": {},}'), {"action": "rest", "params": {}})
        self.assertEqual(extract_json('{"action": "rest",}'), {"action": "rest"})

    def test_junk_raises(self):
        for text in ["I choose to farm", "", "   ", "[1, 2]", "null", '{"action": "rest"', "{not json}", '{"action": rest}']:
            with self.subTest(text=text):
                with self.assertRaises(ValueError):
                    extract_json(text)

    def test_not_text_raises(self):
        with self.assertRaises(ValueError):
            extract_json(None)


class ValidateActionTests(unittest.TestCase):
    def setUp(self):
        self.state, self.preset = fresh()
        self.farmer = self.state.villagers[0]
        self.healer = by_profession(self.state, "healing")
        self.other = self.state.villagers[1]

    def test_valid_simple_actions(self):
        for name in ("farm", "gather_wood", "gather_herbs", "craft_tool", "rest", "idle"):
            with self.subTest(name=name):
                act = validate_action({"action": name}, self.state, self.preset, self.farmer.id)
                self.assertEqual(act, Action(name, {}, None))

    def test_missing_params_defaults_and_none_say(self):
        act = validate_action({"action": "rest", "params": None, "say": "   "}, self.state, self.preset, self.farmer.id)
        self.assertEqual(act.say, None)

    def test_unknown_action_and_bad_shapes(self):
        with self.assertRaises(ActionError):
            validate_action({"action": "dance"}, self.state, self.preset, self.farmer.id)
        with self.assertRaises(ActionError):
            validate_action({}, self.state, self.preset, self.farmer.id)
        with self.assertRaises(ActionError):
            validate_action("farm", self.state, self.preset, self.farmer.id)
        with self.assertRaises(ActionError):
            validate_action({"action": "farm", "reason": "because"}, self.state, self.preset, self.farmer.id)
        with self.assertRaises(ActionError):
            validate_action({"action": "farm", "params": [1]}, self.state, self.preset, self.farmer.id)
        with self.assertRaises(ActionError):
            validate_action({"action": "farm", "params": {"x": 1}}, self.state, self.preset, self.farmer.id)

    def test_say_limits(self):
        act = validate_action({"action": "rest", "say": "x" * MAX_SAY}, self.state, self.preset, self.farmer.id)
        self.assertEqual(len(act.say), MAX_SAY)
        with self.assertRaises(ActionError):
            validate_action({"action": "rest", "say": "x" * (MAX_SAY + 1)}, self.state, self.preset, self.farmer.id)
        with self.assertRaises(ActionError):
            validate_action({"action": "rest", "say": 5}, self.state, self.preset, self.farmer.id)

    def test_heal_targets(self):
        ok = validate_action({"action": "heal", "params": {"target": self.farmer.id}}, self.state, self.preset, self.healer.id)
        self.assertEqual(ok.params, {"target": self.farmer.id})
        self_heal = validate_action({"action": "heal", "params": {"target": self.healer.id}}, self.state, self.preset, self.healer.id)
        self.assertEqual(self_heal.params["target"], self.healer.id)
        with self.assertRaises(ActionError):
            validate_action({"action": "heal"}, self.state, self.preset, self.healer.id)
        with self.assertRaises(ActionError):
            validate_action({"action": "heal", "params": {"target": "v99"}}, self.state, self.preset, self.healer.id)
        self.farmer.alive = False
        with self.assertRaises(ActionError):
            validate_action({"action": "heal", "params": {"target": self.farmer.id}}, self.state, self.preset, self.healer.id)
        with self.assertRaises(ActionError):
            validate_action({"action": "heal", "params": {"target": self.other.id, "x": 1}}, self.state, self.preset, self.healer.id)

    def test_talk_targets_and_say(self):
        ok = validate_action({"action": "talk", "params": {"target": self.other.id}, "say": "Hello."}, self.state, self.preset, self.farmer.id)
        self.assertEqual((ok.params, ok.say), ({"target": self.other.id}, "Hello."))
        with self.assertRaises(ActionError):
            validate_action({"action": "talk", "params": {"target": self.other.id}}, self.state, self.preset, self.farmer.id)
        with self.assertRaises(ActionError):
            validate_action({"action": "talk", "params": {"target": self.farmer.id}, "say": "hi"}, self.state, self.preset, self.farmer.id)
        self.other.left = True
        with self.assertRaises(ActionError):
            validate_action({"action": "talk", "params": {"target": self.other.id}, "say": "hi"}, self.state, self.preset, self.farmer.id)

    def test_full_pipeline_from_model_text(self):
        text = '```json\n{"action": "rest", "say": "A quiet morning."}\n```'
        act = validate_action(extract_json(text), self.state, self.preset, self.farmer.id)
        self.assertEqual(act, Action("rest", {}, "A quiet morning."))


class ProduceTests(unittest.TestCase):
    def test_farmer_with_tool(self):
        state, preset = fresh()
        farmer = by_profession(state, "farming")
        food_before = state.village.store["food"]
        events = run(state, preset, farmer.id, {"action": "farm"})
        # skill 3 -> (0 + 1*3) * 1.5 = 4.5 -> round half up 5
        self.assertEqual(state.village.store["food"], food_before + 5)
        self.assertEqual(state.village.tools, [7, 8])  # first of the equal-durability tools is used
        self.assertEqual(types(events), ["villager_acted", "store_changed"])
        outcome = events[0].payload["outcome"]
        self.assertEqual((outcome["ok"], outcome["amount"], outcome["tool_used"], outcome["skill"]), (True, 5, True, 3))
        self.assertEqual(events[1].payload, {"resource": "food", "delta": 5, "before": food_before, "after": food_before + 5, "reason": "farm"})

    def test_farmer_without_tool(self):
        state, preset = fresh()
        state.village.tools = []
        farmer = by_profession(state, "farming")
        events = run(state, preset, farmer.id, {"action": "farm"})
        # (0 + 0.75 * 3) = 2.25 -> round half up 2 without a tool
        self.assertEqual(events[0].payload["outcome"]["amount"], 2)
        self.assertFalse(events[0].payload["outcome"]["tool_used"])

    def test_tool_breaks_at_zero_durability(self):
        state, preset = fresh()
        state.village.tools = [1]
        farmer = by_profession(state, "farming")
        events = run(state, preset, farmer.id, {"action": "farm"})
        self.assertEqual(state.village.tools, [])
        self.assertEqual(types(events), ["villager_acted", "store_changed", "tool_broken"])
        self.assertEqual(events[2].payload, {"tools_left": 0})

    def test_lowest_durability_tool_is_used_first(self):
        state, preset = fresh()
        state.village.tools = [5, 2, 8]
        farmer = by_profession(state, "farming")
        run(state, preset, farmer.id, {"action": "farm"})
        self.assertEqual(state.village.tools, [5, 1, 8])

    def test_untrained_villager_yields_nothing_and_burns_no_tool(self):
        state, preset = fresh()
        smith = by_profession(state, "smithing")
        food_before = state.village.store["food"]
        events = run(state, preset, smith.id, {"action": "farm"})
        outcome = events[0].payload["outcome"]
        self.assertEqual((outcome["amount"], outcome["tool_used"]), (0, False))
        self.assertEqual(state.village.store["food"], food_before)
        self.assertEqual(state.village.tools, [8, 8])

    def test_gather_herbs_never_uses_a_tool(self):
        state, preset = fresh()
        forager = by_profession(state, "foraging")
        herbs_before = state.village.store["herbs"]
        events = run(state, preset, forager.id, {"action": "gather_herbs"})
        self.assertEqual(state.village.store["herbs"], herbs_before + 3)
        self.assertEqual(state.village.tools, [8, 8])
        self.assertFalse(events[0].payload["outcome"]["tool_used"])

    def test_public_say_produces_speech_after_action(self):
        state, preset = fresh()
        farmer = by_profession(state, "farming")
        events = run(state, preset, farmer.id, {"action": "farm", "say": "Good soil today."})
        self.assertEqual(types(events)[:2], ["villager_acted", "speech"])
        speech = events[1].payload
        self.assertEqual((speech["from"], speech["to"], speech["text"], speech["public"]), (farmer.id, None, "Good soil today.", True))


class InjuryTests(unittest.TestCase):
    def preset_with_injury(self, chance, **world_overrides):
        preset = load_preset("default")
        farm = replace(preset.actions["farm"], injury_chance=chance)
        world = replace(preset.world, **world_overrides) if world_overrides else preset.world
        return replace(preset, actions={**preset.actions, "farm": farm}, world=world)

    def test_certain_injury_reduces_health_and_emits_event(self):
        preset = self.preset_with_injury(1.0)
        state, _ = fresh(preset)
        farmer = by_profession(state, "farming")
        events = run(state, preset, farmer.id, {"action": "farm"})
        self.assertEqual(farmer.health, 85)
        self.assertEqual(farmer.wounds, 15)  # injuries are wounds: a healer can mend them
        self.assertEqual(types(events), ["villager_acted", "store_changed", "injured"])
        self.assertEqual(events[2].payload, {"villager": farmer.id, "name": farmer.name, "damage": 15, "health": 85, "wounds": 15})

    def test_no_injury_when_chance_is_zero(self):
        preset = self.preset_with_injury(0.0)
        state, _ = fresh(preset)
        farmer = by_profession(state, "farming")
        events = run(state, preset, farmer.id, {"action": "farm"})
        self.assertNotIn("injured", types(events))
        self.assertEqual(farmer.health, 100)

    def test_injury_roll_is_deterministic_for_seed_day_turn_villager(self):
        preset = self.preset_with_injury(0.5)
        results = []
        for _ in range(2):
            state, _ = fresh(preset)
            farmer = by_profession(state, "farming")
            run(state, preset, farmer.id, {"action": "farm"}, day=3, turn=1, seed=99)
            results.append(farmer.health)
        self.assertEqual(results[0], results[1])
        # a different (day, turn, villager) draws from a different stream; at least one of many differs
        outcomes = set()
        for turn in range(30):
            state, _ = fresh(preset)
            farmer = by_profession(state, "farming")
            run(state, preset, farmer.id, {"action": "farm"}, day=1, turn=turn, seed=99)
            outcomes.add(farmer.health)
        self.assertEqual(outcomes, {85, 100})

    def test_injury_can_kill_when_death_enabled(self):
        preset = self.preset_with_injury(1.0)
        state, _ = fresh(preset)
        farmer = by_profession(state, "farming")
        farmer.health = 10
        events = run(state, preset, farmer.id, {"action": "farm"})
        self.assertFalse(farmer.alive)
        self.assertEqual(farmer.health, 0)
        self.assertEqual(types(events), ["villager_acted", "store_changed", "injured", "villager_died"])
        self.assertEqual(events[3].payload["cause"], "injury")

    def test_injury_respects_health_floor_when_death_disabled(self):
        preset = load_preset("gentle")  # death disabled, floor 10, damage 15
        farm = replace(preset.actions["farm"], injury_chance=1.0)
        preset = replace(preset, actions={**preset.actions, "farm": farm})
        state, _ = fresh(preset)
        farmer = by_profession(state, "farming")
        farmer.health = 12
        events = run(state, preset, farmer.id, {"action": "farm"})
        self.assertTrue(farmer.alive)
        self.assertEqual(farmer.health, 10)
        self.assertNotIn("villager_died", types(events))
        self.assertEqual(events[2].payload["damage"], 2)


class CraftToolTests(unittest.TestCase):
    def test_smith_crafts_a_tool(self):
        state, preset = fresh()
        smith = by_profession(state, "smithing")
        wood_before = state.village.store["wood"]
        events = run(state, preset, smith.id, {"action": "craft_tool"})
        self.assertEqual(state.village.store["wood"], wood_before - 2)
        self.assertEqual(state.village.tools, [8, 8, 8])
        self.assertEqual(types(events)[:3], ["villager_acted", "store_changed", "tool_crafted"])
        outcome = events[0].payload["outcome"]
        self.assertEqual((outcome["ok"], outcome["tools"], outcome["tool_durability"]), (True, 3, 8))

    def test_missing_wood_fails_without_effect(self):
        preset = load_preset("default")
        craft = replace(preset.actions["craft_tool"], injury_chance=1.0)  # no injury on a failed attempt
        preset = replace(preset, actions={**preset.actions, "craft_tool": craft})
        state, _ = fresh(preset)
        state.village.store["wood"] = 1
        smith = by_profession(state, "smithing")
        events = run(state, preset, smith.id, {"action": "craft_tool"})
        self.assertEqual(types(events), ["villager_acted"])
        outcome = events[0].payload["outcome"]
        self.assertFalse(outcome["ok"])
        self.assertIn("wood", outcome["reason"])
        self.assertEqual(state.village.tools, [8, 8])
        self.assertEqual(state.village.store["wood"], 1)
        self.assertEqual(smith.health, 100)

    def test_non_smith_lacks_the_skill(self):
        state, preset = fresh()
        farmer = by_profession(state, "farming")
        events = run(state, preset, farmer.id, {"action": "craft_tool"})
        outcome = events[0].payload["outcome"]
        self.assertFalse(outcome["ok"])
        self.assertIn("smithing", outcome["reason"])
        self.assertEqual(state.village.tools, [8, 8])


class HealTests(unittest.TestCase):
    def test_healer_mends_wounds_with_herbs(self):
        state, preset = fresh()
        healer = by_profession(state, "healing")
        patient = by_profession(state, "farming")
        patient.health = 85
        patient.wounds = 15
        herbs_before = state.village.store["herbs"]
        events = run(state, preset, healer.id, {"action": "heal", "params": {"target": patient.id}})
        # healing skill 3 -> 10 + 8*3 = 34 available; the wound is 15
        self.assertEqual((patient.health, patient.wounds), (100, 0))
        self.assertEqual(state.village.store["herbs"], herbs_before - 1)
        self.assertEqual(types(events), ["villager_acted", "store_changed", "health_changed"])
        outcome = events[0].payload["outcome"]
        self.assertEqual((outcome["healed"], outcome["wounds_left"]), (15, 0))
        self.assertEqual(events[2].payload["reason"], "healed")

    def test_heal_stops_at_what_the_wounds_and_health_allow(self):
        state, preset = fresh()
        healer = by_profession(state, "healing")
        patient = by_profession(state, "farming")
        patient.health = 60
        patient.wounds = 40  # 34 healing leaves 6
        events = run(state, preset, healer.id, {"action": "heal", "params": {"target": patient.id}})
        self.assertEqual((patient.health, patient.wounds), (94, 6))
        self.assertEqual(events[0].payload["outcome"]["healed"], 34)
        events = run(state, preset, healer.id, {"action": "heal", "params": {"target": patient.id}})
        self.assertEqual((patient.health, patient.wounds), (100, 0))
        self.assertEqual(events[0].payload["outcome"]["healed"], 6)

    def test_herbs_do_not_cure_hunger_or_cold_damage(self):
        # health lost to starvation/cold is not a wound: only food and rest mend it (D-030)
        state, preset = fresh()
        healer = by_profession(state, "healing")
        patient = by_profession(state, "farming")
        patient.health = 60
        patient.wounds = 0
        herbs_before = state.village.store["herbs"]
        events = run(state, preset, healer.id, {"action": "heal", "params": {"target": patient.id}})
        self.assertEqual(types(events), ["villager_acted"])
        outcome = events[0].payload["outcome"]
        self.assertFalse(outcome["ok"])
        self.assertIn("no wounds", outcome["reason"])
        self.assertEqual((patient.health, patient.wounds), (60, 0))
        self.assertEqual(state.village.store["herbs"], herbs_before)  # nothing wasted

    def test_heal_without_herbs_fails(self):
        state, preset = fresh()
        state.village.store["herbs"] = 0
        healer = by_profession(state, "healing")
        patient = by_profession(state, "farming")
        patient.health = 85
        patient.wounds = 15
        events = run(state, preset, healer.id, {"action": "heal", "params": {"target": patient.id}})
        self.assertEqual(types(events), ["villager_acted"])
        self.assertFalse(events[0].payload["outcome"]["ok"])
        self.assertIn("herbs", events[0].payload["outcome"]["reason"])
        self.assertEqual(patient.health, 85)

    def test_non_healer_cannot_heal(self):
        state, preset = fresh()
        farmer = by_profession(state, "farming")
        other = state.villagers[1]
        other.health = 80
        other.wounds = 20
        events = run(state, preset, farmer.id, {"action": "heal", "params": {"target": other.id}})
        self.assertFalse(events[0].payload["outcome"]["ok"])
        self.assertIn("healing", events[0].payload["outcome"]["reason"])
        self.assertEqual(other.health, 80)


class HungerWorkPenaltyTests(unittest.TestCase):
    def test_hungry_farmer_produces_less(self):
        state, preset = fresh()
        farmer = by_profession(state, "farming")  # skill 3, tooled: 2.25 * 2 = 4.5
        farmer.hunger = 50  # x(1 - 1.0 * 50/100) = x0.5 -> 2.25 -> 2
        events = run(state, preset, farmer.id, {"action": "farm"})
        outcome = events[0].payload["outcome"]
        self.assertEqual((outcome["amount"], outcome["work_multiplier"], outcome["tool_used"]), (2, 0.5, True))
        farmer.hunger = 25  # x0.75 -> 3.375 -> 3
        events = run(state, preset, farmer.id, {"action": "farm"})
        self.assertEqual(events[0].payload["outcome"]["amount"], 3)

    def test_starving_villager_produces_nothing_and_burns_no_tool(self):
        state, preset = fresh()
        state.village.tools = [8]
        farmer = by_profession(state, "farming")
        farmer.hunger = 100  # x0 -> nothing
        events = run(state, preset, farmer.id, {"action": "farm"})
        outcome = events[0].payload["outcome"]
        self.assertEqual((outcome["amount"], outcome["tool_used"], outcome["work_multiplier"]), (0, False, 0.0))
        self.assertEqual(state.village.tools, [8])

    def test_full_villager_is_not_penalised(self):
        state, preset = fresh()
        farmer = by_profession(state, "farming")
        events = run(state, preset, farmer.id, {"action": "farm"})
        self.assertEqual((events[0].payload["outcome"]["amount"], events[0].payload["outcome"]["work_multiplier"]), (5, 1.0))


class RestTalkIdleTests(unittest.TestCase):
    def test_rest_recovers_health_and_caps(self):
        state, preset = fresh()
        v = state.villagers[0]
        v.health = 90
        events = run(state, preset, v.id, {"action": "rest"})
        self.assertEqual(v.health, 95)
        self.assertEqual(types(events), ["villager_acted", "health_changed"])
        v.health = 98
        events = run(state, preset, v.id, {"action": "rest"})
        self.assertEqual(v.health, 100)
        self.assertEqual(events[0].payload["outcome"]["healed"], 2)
        v.health = 100
        events = run(state, preset, v.id, {"action": "rest"})
        self.assertEqual(types(events), ["villager_acted"])

    def test_private_talk(self):
        state, preset = fresh()
        a, b = state.villagers[0], state.villagers[1]
        events = run(state, preset, a.id, {"action": "talk", "params": {"target": b.id}, "say": "The store looks low."})
        self.assertEqual(types(events), ["villager_acted", "speech"])
        speech = events[1].payload
        self.assertEqual((speech["from"], speech["to"], speech["text"], speech["public"]), (a.id, b.id, "The store looks low.", False))
        self.assertEqual(events[0].payload["outcome"]["target"], b.id)

    def test_idle_emits_only_the_action(self):
        state, preset = fresh()
        events = run(state, preset, state.villagers[0].id, {"action": "idle"})
        self.assertEqual(types(events), ["villager_acted"])
        self.assertEqual(events[0].payload["outcome"], {"kind": "idle", "ok": True})


class EventSequenceTests(unittest.TestCase):
    def test_sequence_numbers_are_consecutive(self):
        state, preset = fresh()
        before = state.events_count
        events1 = run(state, preset, state.villagers[0].id, {"action": "farm"})
        events2 = run(state, preset, state.villagers[1].id, {"action": "gather_wood"})
        seqs = [e.seq for e in events1 + events2]
        self.assertEqual(seqs, list(range(before, before + len(events1) + len(events2))))
        self.assertEqual(state.events_count, before + len(events1) + len(events2))
        self.assertEqual(events1[0].day, 1)
        self.assertEqual(events1[0].turn, 0)
        self.assertEqual(events2[0].actor, state.villagers[1].id)


if __name__ == "__main__":
    unittest.main()
