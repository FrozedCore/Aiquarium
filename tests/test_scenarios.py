import support

import unittest
from dataclasses import replace

from aiquarium.chronicler import compute_day_facts
from aiquarium.config import BudgetConfig, LLMConfig
from aiquarium.llm.mock import MockProvider
from aiquarium.presets import Preset, load_preset
from aiquarium.sim.engine import Engine

SEED = 42
HEALTH_DEFICIT_HARM = 30  # same bar as scripts/balance_report.py


class _Collector:
    def __init__(self):
        self.events = []

    def handle(self, event):
        self.events.append(event.to_dict())


def run_scenario(preset, provider=None, seed=SEED):
    collector = _Collector()
    engine = Engine(preset, LLMConfig(), BudgetConfig(), provider or MockProvider(), seed=seed, write_log=False, ui=collector)
    result = engine.run()
    return result, collector.events, compute_day_facts(collector.events)


def stats(events):
    kinds = [e["type"] for e in events]

    def acted(action):
        return [e for e in events if e["type"] == "villager_acted" and e["payload"]["action"] == action]

    return {
        "heals": sum(1 for e in acted("heal") if e["payload"]["outcome"].get("ok")),
        "healed_health": sum(e["payload"]["delta"] for e in events if e["type"] == "health_changed" and e["payload"]["reason"] == "healed"),
        "rested_events": sum(1 for e in events if e["type"] == "health_changed" and e["payload"]["reason"] == "rested"),
        "hunger_harm": sum(1 for e in events if e["type"] == "health_changed" and e["payload"]["reason"] in ("hunger", "starvation")),
        "cold_harm": sum(1 for e in events if e["type"] == "health_changed" and e["payload"]["reason"] == "cold"),
        "crafted": kinds.count("tool_crafted"),
        "injured": kinds.count("injured"),
        "died": kinds.count("villager_died"),
        "left": kinds.count("villager_left"),
        "unfed_nights": sum(1 for e in events if e["type"] == "night_resolved" and e["payload"]["unfed"]),
    }


def harm_day(facts):
    """First day of visible suffering; same definition as scripts/balance_report.py."""
    for f in facts:
        if f.night and f.night["unfed"]:
            return f.day
        if f.night and (f.night.get("firewood") or {}).get("shortfall"):
            return f.day
        if f.cold or f.starvation:
            return f.day
        if f.deaths or f.departures:
            return f.day
        if f.tools_end == 0:
            return f.day
        if f.alive_end and f.store_end.get("food", 0) == 0 and f.day >= 2:
            return f.day
        if sum(100 - h for h in f.health_end.values()) >= HEALTH_DEFICIT_HARM:
            return f.day
    return None


def max_deficit(facts, days):
    return max((sum(100 - h for h in f.health_end.values()) for f in facts if f.day <= days), default=0)


def zero_produce(preset: Preset, names) -> Preset:
    actions = dict(preset.actions)
    for name in names:
        actions[name] = replace(actions[name], base=0.0, per_skill=0.0, tool_multiplier=1.0)
    return replace(preset, actions=actions)


class BaselineTests(unittest.TestCase):
    def test_default_village_survives_tightly(self):
        res, events, facts = run_scenario(load_preset("default"))
        self.assertEqual(res.reason, "completed")
        self.assertEqual(res.outcome, "survived")  # alive, but never "prosperous" (2 days of food)
        self.assertEqual(res.days_completed, 30)
        self.assertEqual(len(res.alive), 6)
        self.assertEqual((res.dead, res.left), ([], []))
        s = stats(events)
        self.assertGreater(s["heals"], 0)
        self.assertGreater(s["crafted"], 0)
        self.assertGreater(s["injured"], 0)
        self.assertEqual((s["died"], s["left"], s["hunger_harm"], s["cold_harm"]), (0, 0, 0, 0))
        # no visible harm in the first ten days, if at all
        h = harm_day(facts)
        self.assertTrue(h is None or h > 10, msg=f"baseline harmed on day {h}")

    def test_default_surplus_stays_small(self):
        res, _, _ = run_scenario(load_preset("default"))
        need = 24
        self.assertLessEqual(res.store["food"], 2 * need)  # never two days of food in store
        self.assertLessEqual(res.store["wood"], 80)  # firewood burns what the woodcutter brings
        self.assertGreater(res.store["food"], 0)
        self.assertGreaterEqual(res.tools, 1)

    def test_other_shipped_presets_complete(self):
        for name, expect in (("gentle", "prosperous"), ("harsh", "survived"), ("small_band", "survived"), ("crowded", "survived")):
            with self.subTest(preset=name):
                res, _, _ = run_scenario(load_preset(name))
                self.assertEqual(res.reason, "completed")
                self.assertEqual(res.outcome, expect)
                self.assertGreater(len(res.alive), 0)


class InterdependenceTests(unittest.TestCase):
    def test_every_profession_idle_suffers_within_ten_days(self):
        preset = load_preset("default")
        for profession in preset.population.professions:
            with self.subTest(profession=profession):
                res, _, facts = run_scenario(preset, MockProvider(inactive_professions={profession}))
                h = harm_day(facts)
                self.assertIsNotNone(h, msg=f"{profession} idle: no harm at all")
                self.assertLessEqual(h, 10, msg=f"{profession} idle: first harm on day {h}")

    def test_farming_or_woodcutting_idle_collapses_the_village(self):
        for profession in ("farming", "woodcutting"):
            with self.subTest(profession=profession):
                res, _, facts = run_scenario(load_preset("default"), MockProvider(inactive_professions={profession}))
                self.assertEqual(res.reason, "collapse")
                self.assertEqual(res.outcome, "collapsed")
                self.assertEqual(res.alive, [])
                self.assertLessEqual(harm_day(facts), 10)

    def test_smith_idle_collapses_against_baseline(self):
        base, base_events, _ = run_scenario(load_preset("default"))
        idle, events, facts = run_scenario(load_preset("default"), MockProvider(inactive_professions={"smithing"}))
        s = stats(events)
        self.assertEqual(s["crafted"], 0)  # the smith never crafts
        self.assertEqual(idle.tools, 0)  # tools wear out and are never replaced -> food, firewood and cold follow
        self.assertEqual(idle.outcome, "collapsed")
        self.assertGreater(len(idle.dead) + len(idle.left), 0)
        self.assertLess(idle.store["food"], base.store["food"])
        self.assertLessEqual(harm_day(facts), 10)
        self.assertEqual(stats(base_events)["hunger_harm"], 0)  # the cooperating baseline never starves

    def test_healer_idle_costs_the_village_health(self):
        _, base_events, _ = run_scenario(load_preset("default"))
        res, events, facts = run_scenario(load_preset("default"), MockProvider(inactive_professions={"healing"}))
        base, idle = stats(base_events), stats(events)
        self.assertGreater(base["heals"], 0)
        self.assertGreater(base["healed_health"], 0)
        self.assertEqual(idle["heals"], 0)
        self.assertEqual(idle["healed_health"], 0)
        self.assertGreater(idle["injured"], 0)
        self.assertGreater(idle["rested_events"], base["rested_events"])  # wounds only mend slowly by resting
        self.assertGreaterEqual(max_deficit(facts, 10), HEALTH_DEFICIT_HARM)  # health is visibly down within 10 days
        self.assertGreaterEqual(harm_day(facts), 1)
        self.assertLessEqual(harm_day(facts), 10)
        self.assertEqual(len(res.alive), 6)

    def test_forager_idle_empties_the_herb_jar_and_leaves_wounds_untreated(self):
        _, base_events, _ = run_scenario(load_preset("default"))
        res, events, facts = run_scenario(load_preset("default"), MockProvider(inactive_professions={"foraging"}))
        base, idle = stats(base_events), stats(events)
        self.assertLess(idle["healed_health"], base["healed_health"])
        self.assertGreaterEqual(max_deficit(facts, 10), HEALTH_DEFICIT_HARM)
        self.assertLessEqual(harm_day(facts), 10)
        self.assertEqual(len(res.alive), 6)

    def test_famine_decimates_the_village(self):
        res, events, facts = run_scenario(load_preset("famine"))
        s = stats(events)
        self.assertEqual(res.outcome, "collapsed")
        self.assertGreaterEqual(len(res.left) + len(res.dead), 4)
        self.assertGreater(s["left"] + s["died"], 0)
        self.assertLessEqual(harm_day(facts), 10)


class ShortageTests(unittest.TestCase):
    def test_sustained_forty_percent_shortage_forces_departure_or_death_before_day_30(self):
        # need 42 (multiplier 1.75): even with every idle hand foraging, the steady supply is ~24 -> ~40% short
        base = load_preset("default")
        preset = replace(base, difficulty=replace(base.difficulty, food_consumption_multiplier=1.75))
        for seed in (42, 43, 44, 15):
            with self.subTest(seed=seed):
                res, events, facts = run_scenario(preset, seed=seed)
                first_harm = harm_day(facts)
                self.assertEqual(res.outcome, "collapsed")
                self.assertIsNotNone(first_harm)
                self.assertLessEqual(first_harm, 10, msg="hunger must bite within ~10 days")
                first_loss = next((f.day for f in facts if f.deaths or f.departures), None)
                self.assertIsNotNone(first_loss, msg="nobody left or died")
                self.assertLessEqual(first_loss, 20, msg="someone must leave or die well before day 30")
                self.assertGreater(len(res.left) + len(res.dead), 0)

    def test_chronic_underfeeding_accumulates(self):
        # seed 15 at consumption x1.5 (need 36 vs 30 produced, 17% short): before the rebalance all six
        # survived with no health loss; now missing meals outweigh a meal, harm starts at hunger 50 with
        # work output falling, and the unfed tail leaves or dies.
        base = load_preset("default")
        preset = replace(base, difficulty=replace(base.difficulty, food_consumption_multiplier=1.5))
        res, events, facts = run_scenario(preset, seed=15)
        first_unfed = next((f.day for f in facts if f.night and f.night["unfed"]), None)
        self.assertIsNotNone(first_unfed)
        self.assertLessEqual(first_unfed, 6)
        starved = [f.day for f in facts if any(s["reason"] == "starvation" for s in f.starvation)]
        weakened = [f.day for f in facts if any(s["reason"] == "hunger" for s in f.starvation)]
        self.assertTrue(weakened, msg="mild hunger harm (hunger 50) should show first")
        self.assertTrue(starved, msg="starvation damage should follow")
        self.assertLessEqual(weakened[0], 7)
        self.assertLessEqual(starved[0], 10)
        self.assertGreater(len(res.left) + len(res.dead), 0)
        self.assertLess(len(res.alive), 6)
        self.assertEqual(res.outcome, "collapsed")

    def test_hunger_weakens_work_before_hunger_100(self):
        # a hungry farmer (hunger 50) produces half as much: output is scaled by (1 - hunger/100)
        base = load_preset("default")
        preset = replace(base, difficulty=replace(base.difficulty, food_consumption_multiplier=1.5))
        _, events, _ = run_scenario(preset, seed=15)
        farm_amounts = [
            e["payload"]["outcome"]["amount"]
            for e in events
            if e["type"] == "villager_acted" and e["payload"]["action"] == "farm" and e["payload"]["outcome"].get("ok")
        ]
        self.assertIn(2, farm_amounts)  # 5 tooled * 0.5 (hungry) -> 2 ; 5 seen when well fed
        self.assertIn(5, farm_amounts)


class GentleScarcityTests(unittest.TestCase):
    def test_gentle_with_total_scarcity_never_kills_or_loses_anyone(self):
        gentle = load_preset("gentle")
        scarcity = replace(
            zero_produce(gentle, ("farm", "gather_wood", "gather_herbs", "forage")),
            world=replace(gentle.world, starting_store={"food": 0, "wood": 0, "herbs": 0}, starting_tools=0),
        )
        res, events, _ = run_scenario(scarcity)
        s = stats(events)
        self.assertEqual(res.reason, "completed")
        self.assertEqual(res.days_completed, 30)
        self.assertEqual((s["died"], s["left"]), (0, 0))
        self.assertEqual(len(res.alive), 6)
        observed = [e["payload"]["health"] for e in events if "health" in e["payload"]]
        self.assertTrue(observed)
        self.assertGreaterEqual(min(observed), 10)  # the gentle health floor held for a month
        self.assertTrue(all(v.hunger == 100 for v in res.state.villagers))
        self.assertEqual(res.outcome, "survived")  # alive, but no food: not prosperous

    def test_same_scarcity_with_death_enabled_is_lethal(self):
        preset = load_preset("default")
        scarcity = replace(
            zero_produce(preset, ("farm", "gather_wood", "gather_herbs", "forage")),
            world=replace(preset.world, starting_store={"food": 0, "wood": 0, "herbs": 0}, starting_tools=0),
        )
        res, events, facts = run_scenario(scarcity)
        s = stats(events)
        self.assertEqual(res.outcome, "collapsed")
        self.assertGreaterEqual(s["died"] + s["left"], 1)
        self.assertLessEqual(harm_day(facts), 3)


if __name__ == "__main__":
    unittest.main()
