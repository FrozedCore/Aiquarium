import support

import unittest
from dataclasses import replace

from aiquarium.presets import load_preset
from aiquarium.world.population import create_world
from aiquarium.world.rules import compute_damage, daily_need, evaluate_outcome, firewood_need, night_resolution

SEED = 42


def types(events):
    return [e.type for e in events]


def plain(preset=None):
    """Default preset without firewood or spoilage, for tests focused on meals and hunger."""
    preset = preset or load_preset("default")
    night = replace(preset.world.night, wood_per_person=0.0, cold_damage=0, spoilage={})
    return replace(preset, world=replace(preset.world, night=night))


def with_night(preset, **changes):
    return replace(preset, world=replace(preset.world, night=replace(preset.world.night, **changes)))


class DailyNeedTests(unittest.TestCase):
    def test_default_preset_values(self):
        preset = load_preset("default")
        self.assertEqual(daily_need(6, preset), 24)
        self.assertEqual(daily_need(5, preset), 20)
        self.assertEqual(daily_need(1, preset), 4)
        self.assertEqual(daily_need(0, preset), 0)

    def test_difficulty_multipliers(self):
        self.assertEqual(daily_need(6, load_preset("gentle")), 12)  # ceil(6*4*0.5)
        self.assertEqual(daily_need(6, load_preset("harsh")), 29)  # ceil(6*4*1.2) = ceil(28.8)
        self.assertEqual(daily_need(6, load_preset("famine")), 24)  # famine bites through yields, not consumption

    def test_fractional_settings_round_up_and_never_drop_below_one(self):
        preset = with_night(load_preset("default"), food_per_person=0.3)
        self.assertEqual(daily_need(6, preset), 2)  # ceil(1.8)
        self.assertEqual(daily_need(1, preset), 1)  # max(1, ceil(0.3))


class FirewoodNeedTests(unittest.TestCase):
    def test_default_firewood(self):
        preset = load_preset("default")  # wood_per_person 2.0
        self.assertEqual(firewood_need(6, preset), 12)
        self.assertEqual(firewood_need(5, preset), 10)
        self.assertEqual(firewood_need(4, preset), 8)
        self.assertEqual(firewood_need(1, preset), 2)
        self.assertEqual(firewood_need(0, preset), 0)

    def test_fractional_and_disabled(self):
        preset = with_night(load_preset("default"), wood_per_person=0.5)
        self.assertEqual(firewood_need(3, preset), 2)  # ceil(1.5)
        self.assertEqual(firewood_need(1, preset), 1)  # max(1, ceil(0.5))
        self.assertEqual(firewood_need(6, with_night(load_preset("default"), wood_per_person=0.0)), 0)


class ComputeDamageTests(unittest.TestCase):
    def test_with_death(self):
        preset = load_preset("default")
        self.assertEqual(compute_damage(100, 15, preset), (85, False))
        self.assertEqual(compute_damage(15, 15, preset), (0, True))
        self.assertEqual(compute_damage(10, 15, preset), (0, True))

    def test_floor_without_death(self):
        preset = load_preset("gentle")
        self.assertEqual(compute_damage(12, 15, preset), (10, False))
        self.assertEqual(compute_damage(100, 15, preset), (85, False))
        self.assertEqual(compute_damage(10, 15, preset), (10, False))


class NightResolutionTests(unittest.TestCase):
    """Meals, hunger, harm and migration with no firewood and no spoilage."""

    def setUp(self):
        self.preset = plain()
        self.state = create_world(self.preset, seed=SEED)  # store food 30
        self.ids = [v.id for v in self.state.villagers]

    def test_full_meal(self):
        events = night_resolution(self.state, self.preset, day=1)
        self.assertEqual(types(events), ["night_resolved"])
        p = events[0].payload
        self.assertEqual((p["need"], p["food_used"], p["fed"], p["unfed"]), (24, 24, self.ids, []))
        self.assertEqual(p["sharing"], {"policy": "roll_order"})
        self.assertEqual(p["hunger"], {vid: 0 for vid in self.ids})
        self.assertEqual(self.state.village.store["food"], 30 - 24)
        self.assertTrue(all(v.health == 100 and v.hunger == 0 for v in self.state.villagers))

    def test_fed_villager_recovers_hunger(self):
        self.state.villagers[0].hunger = 70
        night_resolution(self.state, self.preset, day=1)
        self.assertEqual(self.state.villagers[0].hunger, 45)  # 70 - 25

    def test_rested_and_full_recovers_health_and_mends_wounds(self):
        v = self.state.villagers[0]
        v.health = 90
        v.wounds = 8
        events = night_resolution(self.state, self.preset, day=1)
        self.assertEqual((v.health, v.wounds), (93, 5))
        self.assertEqual(events[0].payload["health_changes"], {v.id: 3})
        self.assertEqual(types(events), ["night_resolved", "health_changed"])
        self.assertEqual(events[1].payload["reason"], "rested")
        self.assertEqual(events[1].payload["delta"], 3)

    def test_no_health_recovery_while_hunger_above_zero(self):
        v = self.state.villagers[0]
        v.health = 90
        v.hunger = 50
        night_resolution(self.state, self.preset, day=1)
        self.assertEqual(v.hunger, 25)  # fed, but not to zero
        self.assertEqual(v.health, 90)

    def test_unfed_villager_gets_hungry_and_hurt_before_hunger_100(self):
        self.state.village.store["food"] = 0
        events = night_resolution(self.state, self.preset, day=1)
        p = events[0].payload
        self.assertEqual((p["food_used"], p["fed"], len(p["unfed"])), (0, [], 6))
        self.assertTrue(all(v.hunger == 50 for v in self.state.villagers))
        self.assertTrue(all(v.health == 95 for v in self.state.villagers))  # mild hunger harm at 50 before any starvation
        self.assertEqual(p["health_changes"], {vid: -5 for vid in self.ids})
        changed = [e for e in events if e.type == "health_changed"]
        self.assertEqual(len(changed), 6)
        self.assertTrue(all(e.payload["reason"] == "hunger" and e.payload["delta"] == -5 for e in changed))

    def test_second_missed_night_is_full_starvation(self):
        self.state.village.store["food"] = 0
        night_resolution(self.state, self.preset, day=1)
        events = night_resolution(self.state, self.preset, day=2)
        v = self.state.villagers[0]
        self.assertEqual((v.hunger, v.health, v.hungry_days), (100, 80, 1))
        changed = [e for e in events if e.type == "health_changed"]
        self.assertTrue(all(e.payload["reason"] == "starvation" and e.payload["delta"] == -15 for e in changed))
        self.assertEqual(v.wounds, 0)  # hunger never makes wounds: herbs cannot mend it

    def test_hunger_harm_threshold_and_damage_come_from_the_preset(self):
        preset = with_night(self.preset, hunger_harm_at=75, hunger_harm_damage=4)
        state = create_world(preset, seed=SEED)
        state.village.store["food"] = 0
        night_resolution(state, preset, day=1)  # hunger 50 < 75: no harm yet
        self.assertTrue(all(v.health == 100 for v in state.villagers))
        events = night_resolution(state, preset, day=2)  # hunger 100: full starvation damage (15)
        self.assertEqual(state.villagers[0].health, 85)
        self.assertTrue(all(e.payload["reason"] == "starvation" for e in events if e.type == "health_changed"))

    def test_roll_order_feeds_the_first_villagers_and_the_tail_goes_without(self):
        self.state.village.store["food"] = 14  # share 4: 3 full shares = 12 units
        events = night_resolution(self.state, self.preset, day=1)
        p = events[0].payload
        self.assertEqual((p["need"], p["food_used"]), (24, 12))
        self.assertEqual(p["fed"], ["v01", "v02", "v03"])
        self.assertEqual(p["unfed"], ["v04", "v05", "v06"])
        self.assertEqual(self.state.village.store["food"], 2)  # leftovers stay in store
        self.assertEqual([self.state.villager(v).hunger for v in self.ids], [0, 0, 0, 50, 50, 50])
        self.assertEqual([self.state.villager(v).health for v in self.ids], [100, 100, 100, 95, 95, 95])
        # the same tail is unfed again tomorrow: hunger accumulates for the same people
        night_resolution(self.state, self.preset, day=2)
        v06 = self.state.villager("v06")
        self.assertEqual((v06.hunger, v06.health, v06.hungry_days), (100, 80, 1))

    def test_food_below_one_share_feeds_nobody_and_stays_in_store(self):
        self.state.village.store["food"] = 3
        events = night_resolution(self.state, self.preset, day=1)
        p = events[0].payload
        self.assertEqual((p["food_used"], p["fed"], len(p["unfed"])), (0, [], 6))
        self.assertEqual(self.state.village.store["food"], 3)
        self.assertTrue(all(v.hunger == 50 for v in self.state.villagers))

    def test_migration_after_consecutive_hungry_nights(self):
        self.state.village.store["food"] = 0
        left_days = []
        for day in range(1, 8):
            events = night_resolution(self.state, self.preset, day=day)
            n_left = types(events).count("villager_left")
            if n_left:
                left_days.append((day, n_left))
                break
            self.assertTrue(all(v.is_present() for v in self.state.villagers), msg=f"day {day}")
        # hunger: 50 (n1), 100 (n2) -> hungry_days 1,2,3,4 -> everybody leaves on night 5
        self.assertEqual(left_days, [(5, 6)])
        self.assertEqual(self.state.living(), [])
        self.assertTrue(all(v.left and v.alive for v in self.state.villagers))

    def test_migration_counter_resets_when_fed(self):
        v = self.state.villagers[0]
        self.state.village.store["food"] = 0
        night_resolution(self.state, self.preset, day=1)
        night_resolution(self.state, self.preset, day=2)
        night_resolution(self.state, self.preset, day=3)
        self.assertEqual((v.hunger, v.hungry_days), (100, 2))
        self.state.village.store["food"] = 24
        night_resolution(self.state, self.preset, day=4)
        self.assertEqual((v.hunger, v.hungry_days, v.left), (75, 0, False))

    def test_starvation_death_when_nobody_migrates(self):
        preset = replace(self.preset, difficulty=replace(self.preset.difficulty, migration_hungry_days=0))
        state = create_world(preset, seed=SEED)
        state.village.store["food"] = 0
        died_on = None
        for day in range(1, 15):
            events = night_resolution(state, preset, day=day)
            if "villager_died" in types(events):
                died_on = day
                break
        # n1: 50 (-5) -> 95; n2: 100 (-15) -> 80; then -15 per night -> dead on night 8
        self.assertEqual(died_on, 8)
        self.assertTrue(all(not v.alive and v.health == 0 for v in state.villagers))
        self.assertEqual(state.living(), [])

    def test_gentle_floors_health_and_nobody_dies_or_leaves(self):
        preset = plain(load_preset("gentle"))
        state = create_world(preset, seed=SEED)
        state.village.store["food"] = 0
        for day in range(1, 21):
            events = night_resolution(state, preset, day=day)
            self.assertNotIn("villager_died", types(events))
            self.assertNotIn("villager_left", types(events))
        self.assertTrue(all(v.alive and not v.left for v in state.villagers))
        self.assertTrue(all(v.health == 10 and v.hunger == 100 for v in state.villagers))

    def test_dead_and_departed_do_not_eat(self):
        self.state.villagers[0].alive = False
        self.state.villagers[1].left = True
        events = night_resolution(self.state, self.preset, day=1)
        p = events[0].payload
        self.assertEqual(p["need"], 16)
        self.assertEqual(p["fed"], self.ids[2:])
        self.assertEqual(self.state.village.store["food"], 30 - 16)


class SharingPolicyTests(unittest.TestCase):
    def make(self, policy):
        return with_night(plain(), sharing=policy)

    def test_hungriest_first_feeds_the_hungriest(self):
        preset = self.make("hungriest_first")
        state = create_world(preset, seed=SEED)
        state.village.store["food"] = 14  # 3 full shares
        state.villager("v04").hunger = 30
        state.villager("v06").hunger = 90
        events = night_resolution(state, preset, day=1)
        p = events[0].payload
        self.assertEqual(p["sharing"], {"policy": "hungriest_first"})
        self.assertEqual(set(p["fed"]), {"v01", "v04", "v06"})
        self.assertEqual(set(p["unfed"]), {"v02", "v03", "v05"})
        self.assertEqual(state.villager("v06").hunger, 65)  # 90 - 25
        self.assertEqual(state.villager("v04").hunger, 5)

    def test_random_is_seeded_and_feeds_the_same_number(self):
        preset = self.make("random")
        feeds = []
        for _ in range(2):
            state = create_world(preset, seed=SEED)
            state.village.store["food"] = 14
            p = night_resolution(state, preset, day=1)[0].payload
            self.assertEqual(len(p["fed"]), 3)
            feeds.append(p["fed"])
        self.assertEqual(feeds[0], feeds[1])  # same seed -> same villagers eat
        self.assertEqual(len(set(feeds[0])), 3)
        self.assertTrue(set(feeds[0]) <= {f"v{i:02d}" for i in range(1, 7)})

    def test_equal_shares_split_the_shortage_between_everyone(self):
        preset = self.make("equal")
        state = create_world(preset, seed=SEED)
        state.village.store["food"] = 12  # half of the need (24)
        events = night_resolution(state, preset, day=1)
        p = events[0].payload
        self.assertEqual((p["food_used"], p["fed"], p["unfed"]), (12, [], []))
        self.assertEqual(p["sharing"], {"policy": "equal", "fraction": 0.5})
        # delta = round_half_up(0.5 * 50 - 0.5 * 25) = round_half_up(12.5) = 13
        self.assertTrue(all(v.hunger == 13 for v in state.villagers))
        self.assertTrue(all(v.health == 100 for v in state.villagers))
        self.assertEqual(state.village.store["food"], 0)

    def test_equal_policy_accumulates_under_sustained_shortage(self):
        preset = self.make("equal")
        state = create_world(preset, seed=SEED)
        for day in range(1, 9):
            state.village.store["food"] = 12  # half rations every night
            night_resolution(state, preset, day=day)
        v = state.villagers[0]
        # hunger 13, 26, 39, 52 (harm -5), 65, 78, 91, 100 (starvation -15)
        self.assertEqual(v.hunger, 100)
        self.assertEqual(v.health, 65)


class FirewoodTests(unittest.TestCase):
    def setUp(self):
        base = plain()
        self.preset = with_night(base, wood_per_person=2.0, cold_damage=8)
        self.state = create_world(self.preset, seed=SEED)  # wood 24
        self.ids = [v.id for v in self.state.villagers]

    def test_firewood_is_burned_every_night(self):
        events = night_resolution(self.state, self.preset, day=1)
        p = events[0].payload
        self.assertEqual(p["firewood"], {"resource": "wood", "need": 12, "used": 12, "shortfall": False})
        self.assertEqual(self.state.village.store["wood"], 12)
        self.assertTrue(all(v.health == 100 for v in self.state.villagers))
        self.assertEqual(types(events), ["night_resolved"])

    def test_shortfall_costs_everyone_health(self):
        self.state.village.store["wood"] = 5
        events = night_resolution(self.state, self.preset, day=1)
        p = events[0].payload
        self.assertEqual(p["firewood"], {"resource": "wood", "need": 12, "used": 5, "shortfall": True})
        self.assertEqual(self.state.village.store["wood"], 0)
        self.assertTrue(all(v.health == 92 for v in self.state.villagers))
        self.assertEqual(p["health_changes"], {vid: -8 for vid in self.ids})
        changed = [e for e in events if e.type == "health_changed"]
        self.assertEqual(len(changed), 6)
        self.assertTrue(all(e.payload["reason"] == "cold" for e in changed))

    def test_cold_can_kill(self):
        self.state.village.store["wood"] = 0
        v = self.state.villagers[0]
        v.health = 5
        events = night_resolution(self.state, self.preset, day=1)
        self.assertFalse(v.alive)
        died = [e for e in events if e.type == "villager_died"]
        self.assertEqual(len(died), 1)
        self.assertEqual(died[0].payload, {"villager": v.id, "name": v.name, "cause": "cold"})

    def test_cold_respects_the_health_floor_when_death_is_disabled(self):
        preset = with_night(plain(load_preset("gentle")), wood_per_person=2.0, cold_damage=8)
        state = create_world(preset, seed=SEED)
        state.village.store["wood"] = 0
        state.village.store["food"] = 60
        v = state.villagers[0]
        v.health = 12
        night_resolution(state, preset, day=1)
        self.assertTrue(v.alive)
        self.assertEqual(v.health, 10)

    def test_firewood_scales_with_the_living(self):
        self.state.villagers[0].alive = False
        self.state.villagers[1].alive = False
        events = night_resolution(self.state, self.preset, day=1)
        self.assertEqual(events[0].payload["firewood"]["need"], 8)  # 4 villagers x 2


class SpoilageTests(unittest.TestCase):
    def test_default_night_end_to_end(self):
        preset = load_preset("default")
        state = create_world(preset, seed=SEED)  # food 30, wood 24, herbs 8
        events = night_resolution(state, preset, day=1)
        self.assertEqual(types(events), ["night_resolved"])
        p = events[0].payload
        # meal: 30 - 24 = 6; firewood: 24 - 12 = 12; spoilage: food round(6*0.25)=2 -> 4, herbs round(8*0.25)=2 -> 6
        self.assertEqual(p["spoilage"], {"food": 2, "herbs": 2})
        self.assertEqual(p["firewood"], {"resource": "wood", "need": 12, "used": 12, "shortfall": False})
        self.assertEqual(state.village.store, {"food": 4, "wood": 12, "herbs": 6})
        self.assertTrue(all(v.health == 100 and v.hunger == 0 for v in state.villagers))

    def test_zero_spoilage_keeps_the_store(self):
        preset = with_night(plain(), spoilage={"food": 0.0, "herbs": 0.0})
        state = create_world(preset, seed=SEED)
        events = night_resolution(state, preset, day=1)
        self.assertEqual(events[0].payload["spoilage"], {})
        self.assertEqual(state.village.store["food"], 6)

    def test_spoilage_is_rounded_and_never_goes_negative(self):
        preset = with_night(plain(), spoilage={"food": 0.6})
        state = create_world(preset, seed=SEED)  # food 30
        state.village.store["food"] = 25  # meal 24 -> 1 left -> round(0.6) = 1 -> 0
        events = night_resolution(state, preset, day=1)
        self.assertEqual(events[0].payload["spoilage"], {"food": 1})
        self.assertEqual(state.village.store["food"], 0)


class EvaluateOutcomeTests(unittest.TestCase):
    def setUp(self):
        self.preset = load_preset("default")
        self.state = create_world(self.preset, seed=SEED)

    def kill(self, n):
        for v in self.state.villagers[:n]:
            v.alive = False

    def test_prosperous_needs_everyone_and_two_days_of_food(self):
        self.state.village.store["food"] = 54  # 2.25 days of need (24)
        self.assertEqual(evaluate_outcome(self.state, self.preset), "prosperous")
        self.state.village.store["food"] = 47  # < 48 = 2 days
        self.assertEqual(evaluate_outcome(self.state, self.preset), "survived")

    def test_default_start_is_not_prosperous(self):
        self.assertEqual(self.state.village.store["food"], 30)
        self.assertEqual(evaluate_outcome(self.state, self.preset), "survived")

    def test_survived_needs_half_alive(self):
        self.kill(3)
        self.state.village.store["food"] = 0
        self.assertEqual(evaluate_outcome(self.state, self.preset), "survived")
        self.kill(4)  # 2 of 6 left
        self.assertEqual(evaluate_outcome(self.state, self.preset), "collapsed")

    def test_nobody_alive_is_collapsed(self):
        self.kill(6)
        self.assertEqual(evaluate_outcome(self.state, self.preset), "collapsed")

    def test_rules_are_tried_in_order_and_fallback_is_used(self):
        from aiquarium.presets import EndingSpec, OutcomeRule

        ending = EndingSpec(outcomes=[OutcomeRule("strict", 1.0, 100.0), OutcomeRule("lax", 0.0, 0.0)], fallback_label="never")
        preset = replace(self.preset, ending=ending)
        self.assertEqual(evaluate_outcome(self.state, preset), "lax")

        self.kill(5)
        ending2 = EndingSpec(outcomes=[OutcomeRule("impossible", 1.0, 0.0)], fallback_label="quiet_end")
        preset2 = replace(self.preset, ending=ending2)
        self.assertEqual(evaluate_outcome(self.state, preset2), "quiet_end")

    def test_gentle_default_state_is_prosperous(self):
        preset = load_preset("gentle")
        state = create_world(preset, seed=SEED)  # food 45, need 12 -> 3.75 days
        self.assertEqual(evaluate_outcome(state, preset), "prosperous")


if __name__ == "__main__":
    unittest.main()
