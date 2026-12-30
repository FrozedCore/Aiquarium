import support

import unittest
from dataclasses import replace

from aiquarium.presets import load_preset
from aiquarium.world.population import create_world
from aiquarium.world.rules import compute_damage, daily_need, evaluate_outcome, night_resolution

SEED = 42


def types(events):
    return [e.type for e in events]


class DailyNeedTests(unittest.TestCase):
    def test_default_preset_values(self):
        preset = load_preset("default")
        self.assertEqual(daily_need(6, preset), 24)
        self.assertEqual(daily_need(5, preset), 20)
        self.assertEqual(daily_need(1, preset), 4)
        self.assertEqual(daily_need(0, preset), 0)

    def test_difficulty_multipliers(self):
        self.assertEqual(daily_need(6, load_preset("gentle")), 12)  # ceil(6*4*0.5)
        self.assertEqual(daily_need(6, load_preset("harsh")), 30)  # ceil(6*4*1.25)
        self.assertEqual(daily_need(6, load_preset("famine")), 24)  # famine bites through yields, not consumption

    def test_fractional_settings_round_up_and_never_drop_below_one(self):
        preset = load_preset("default")
        preset = replace(preset, world=replace(preset.world, night=replace(preset.world.night, food_per_person=0.3)))
        self.assertEqual(daily_need(6, preset), 2)  # ceil(1.8)
        self.assertEqual(daily_need(1, preset), 1)  # max(1, ceil(0.3))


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
    def setUp(self):
        self.preset = load_preset("default")
        self.state = create_world(self.preset, seed=SEED)
        self.ids = [v.id for v in self.state.villagers]

    def test_full_meal(self):
        events = night_resolution(self.state, self.preset, day=1)
        self.assertEqual(types(events), ["night_resolved"])
        p = events[0].payload
        self.assertEqual((p["need"], p["food_used"], p["fed"], p["unfed"]), (24, 24, self.ids, []))
        self.assertEqual(p["hunger"], {vid: 0 for vid in self.ids})
        self.assertEqual(self.state.village.store["food"], 54 - 24)
        self.assertTrue(all(v.health == 100 and v.hunger == 0 for v in self.state.villagers))

    def test_fed_villager_recovers_hunger(self):
        self.state.villagers[0].hunger = 70
        night_resolution(self.state, self.preset, day=1)
        self.assertEqual(self.state.villagers[0].hunger, 30)

    def test_rested_and_full_recovers_health(self):
        v = self.state.villagers[0]
        v.health = 90
        events = night_resolution(self.state, self.preset, day=1)
        self.assertEqual(v.health, 95)
        self.assertEqual(events[0].payload["health_changes"], {v.id: 5})
        self.assertEqual(types(events), ["night_resolved", "health_changed"])
        self.assertEqual(events[1].payload["reason"], "rested")
        self.assertEqual(events[1].payload["delta"], 5)

    def test_no_health_recovery_while_hunger_above_zero(self):
        v = self.state.villagers[0]
        v.health = 90
        v.hunger = 50
        night_resolution(self.state, self.preset, day=1)
        self.assertEqual(v.hunger, 10)
        self.assertEqual(v.health, 90)

    def test_unfed_when_store_is_empty(self):
        self.state.village.store["food"] = 0
        events = night_resolution(self.state, self.preset, day=1)
        p = events[0].payload
        self.assertEqual((p["food_used"], p["fed"], len(p["unfed"])), (0, [], 6))
        self.assertTrue(all(v.hunger == 35 for v in self.state.villagers))
        self.assertTrue(all(v.health == 100 for v in self.state.villagers))
        self.assertEqual(types(events), ["night_resolved"])

    def test_partial_feed_gives_full_shares_in_seeded_order(self):
        # share = need/alive = 24/6 = 4 units. 14 units cover 3 villagers (12 units); 2 stay in store.
        feeds = []
        for _ in range(2):
            state = create_world(self.preset, seed=SEED)
            state.village.store["food"] = 14
            events = night_resolution(state, self.preset, day=1)
            p = events[0].payload
            self.assertEqual((p["need"], p["food_used"], len(p["fed"]), len(p["unfed"])), (24, 12, 3, 3))
            self.assertEqual(state.village.store["food"], 2)
            feeds.append(p["fed"])
        self.assertEqual(feeds[0], feeds[1])
        self.assertEqual(sorted(feeds[0]), sorted(set(feeds[0])))

    def test_food_below_one_share_feeds_nobody_and_stays_in_store(self):
        # 3 units < one share (4): nobody eats, the 3 units stay in the store for tomorrow.
        self.state.village.store["food"] = 3
        events = night_resolution(self.state, self.preset, day=1)
        p = events[0].payload
        self.assertEqual((p["food_used"], p["fed"], len(p["unfed"])), (0, [], 6))
        self.assertEqual(self.state.village.store["food"], 3)
        self.assertTrue(all(v.hunger == 35 for v in self.state.villagers))

    def test_starvation_damage_and_counter(self):
        v = self.state.villagers[0]
        v.hunger = 90
        self.state.village.store["food"] = 0
        events = night_resolution(self.state, self.preset, day=1)
        self.assertEqual(v.hunger, 100)
        self.assertEqual(v.health, 85)
        self.assertEqual(v.hungry_days, 1)
        self.assertEqual(events[0].payload["health_changes"][v.id], -15)
        changed = [e for e in events if e.type == "health_changed" and e.payload["villager"] == v.id]
        self.assertEqual(len(changed), 1)
        self.assertEqual(changed[0].payload["reason"], "starvation")

    def test_migration_after_configured_hungry_nights(self):
        self.state.village.store["food"] = 0
        all_left = False
        for day in range(1, 8):
            events = night_resolution(self.state, self.preset, day=day)
            if day < 6:
                self.assertNotIn("villager_left", types(events), msg=f"day {day}")
                self.assertTrue(all(v.is_present() for v in self.state.villagers))
            if day == 6:
                self.assertEqual(types(events).count("villager_left"), 6)
                all_left = True
                self.assertEqual(events[-1].payload["reason"], "hunger")
        self.assertTrue(all_left)
        self.assertEqual(self.state.living(), [])
        self.assertTrue(all(v.left and v.alive for v in self.state.villagers))

    def test_migration_counter_resets_when_fed(self):
        v = self.state.villagers[0]
        self.state.village.store["food"] = 0
        night_resolution(self.state, self.preset, day=1)
        night_resolution(self.state, self.preset, day=2)
        night_resolution(self.state, self.preset, day=3)
        self.assertEqual((v.hunger, v.hungry_days), (100, 1))
        self.state.village.store["food"] = 24
        night_resolution(self.state, self.preset, day=4)
        self.assertEqual((v.hunger, v.hungry_days, v.left), (60, 0, False))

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
        self.assertEqual(died_on, 9)  # hunger hits 100 on night 3, then 7 nights of 15 damage
        self.assertTrue(all(not v.alive and v.health == 0 for v in state.villagers))
        self.assertEqual(state.living(), [])

    def test_gentle_floors_health_and_nobody_dies_or_leaves(self):
        preset = load_preset("gentle")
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
        self.assertEqual(self.state.village.store["food"], 54 - 16)


class EvaluateOutcomeTests(unittest.TestCase):
    def setUp(self):
        self.preset = load_preset("default")
        self.state = create_world(self.preset, seed=SEED)

    def kill(self, n):
        for v in self.state.villagers[:n]:
            v.alive = False

    def test_prosperous_needs_everyone_and_two_days_of_food(self):
        self.assertEqual(evaluate_outcome(self.state, self.preset), "prosperous")  # 54 food = 2.25 days
        self.state.village.store["food"] = 47  # < 48 = 2 days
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

        ending = EndingSpec(
            outcomes=[OutcomeRule("strict", 1.0, 100.0), OutcomeRule("lax", 0.0, 0.0)],
            fallback_label="never",
        )
        preset = replace(self.preset, ending=ending)
        self.assertEqual(evaluate_outcome(self.state, preset), "lax")

        self.kill(5)
        ending2 = EndingSpec(outcomes=[OutcomeRule("impossible", 1.0, 0.0)], fallback_label="quiet_end")
        preset2 = replace(self.preset, ending=ending2)
        self.assertEqual(evaluate_outcome(self.state, preset2), "quiet_end")

    def test_gentle_default_state_is_prosperous(self):
        preset = load_preset("gentle")
        state = create_world(preset, seed=SEED)
        self.assertEqual(evaluate_outcome(state, preset), "prosperous")


if __name__ == "__main__":
    unittest.main()
