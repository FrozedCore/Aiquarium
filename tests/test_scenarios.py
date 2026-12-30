import support

import tempfile
import unittest
from dataclasses import replace
from pathlib import Path

from aiquarium.config import BudgetConfig, LLMConfig
from aiquarium.llm.mock import MockProvider
from aiquarium.presets import load_preset
from aiquarium.sim import runlog
from aiquarium.sim.engine import Engine

SEED = 42
OUTCOME_RANK = {"collapsed": 0, "survived": 1, "prosperous": 2}


def run_scenario(preset, provider=None, seed=SEED):
    with tempfile.TemporaryDirectory() as d:
        res = Engine(preset, LLMConfig(), BudgetConfig(), provider or MockProvider(), seed=seed, runs_dir=d).run()
        events = runlog.read_jsonl(Path(res.run_dir) / "events.jsonl")
    return res, events


def stats(events):
    kinds = [e["type"] for e in events]

    def acted(action):
        return [e for e in events if e["type"] == "villager_acted" and e["payload"]["action"] == action]

    return {
        "heals": sum(1 for e in acted("heal") if e["payload"]["outcome"].get("ok")),
        "healed_health": sum(e["payload"]["delta"] for e in events if e["type"] == "health_changed" and e["payload"]["reason"] == "healed"),
        "rested_events": sum(1 for e in events if e["type"] == "health_changed" and e["payload"]["reason"] == "rested"),
        "crafted": kinds.count("tool_crafted"),
        "broken": kinds.count("tool_broken"),
        "injured": kinds.count("injured"),
        "died": kinds.count("villager_died"),
        "left": kinds.count("villager_left"),
    }


class BaselineTests(unittest.TestCase):
    def test_default_village_survives_and_prospers(self):
        res, events = run_scenario(load_preset("default"))
        self.assertEqual(res.reason, "completed")
        self.assertEqual(res.outcome, "prosperous")
        self.assertEqual(res.days_completed, 30)
        self.assertEqual(len(res.alive), 6)
        self.assertEqual((res.dead, res.left), ([], []))
        self.assertGreater(res.store["food"], 54)  # grew its food stock over the month
        s = stats(events)
        self.assertGreater(s["heals"], 0)
        self.assertGreater(s["crafted"], 0)
        self.assertGreater(s["injured"], 0)

    def test_other_shipped_presets_load_and_run(self):
        for name, expect in (("gentle", "prosperous"), ("harsh", "survived"), ("small_band", "prosperous"), ("crowded", "survived")):
            with self.subTest(preset=name):
                res, _ = run_scenario(load_preset(name))
                self.assertEqual(res.reason, "completed")
                self.assertEqual(res.outcome, expect)
                self.assertGreater(len(res.alive), 0)


class InterdependenceTests(unittest.TestCase):
    def test_smith_idle_declines_against_baseline(self):
        base, _ = run_scenario(load_preset("default"))
        idle, events = run_scenario(load_preset("default"), MockProvider(inactive_professions={"smithing"}))
        s = stats(events)
        self.assertEqual(s["crafted"], 0)  # the smith never crafts
        self.assertEqual(idle.tools, 0)  # the starting tools wear out and are never replaced
        self.assertLess(idle.store["food"], base.store["food"])
        self.assertLess(OUTCOME_RANK[idle.outcome], OUTCOME_RANK[base.outcome])
        self.assertGreater(base.tools, idle.tools)

    def test_healer_idle_costs_the_village_health(self):
        _, base_events = run_scenario(load_preset("default"))
        _, events = run_scenario(load_preset("default"), MockProvider(inactive_professions={"healing"}))
        base, idle = stats(base_events), stats(events)
        self.assertGreater(base["heals"], 0)
        self.assertGreater(base["healed_health"], 0)
        self.assertEqual(idle["heals"], 0)
        self.assertEqual(idle["healed_health"], 0)
        self.assertGreater(idle["injured"], 0)
        # without a healer, injuries heal only slowly through nightly rest
        self.assertGreater(idle["rested_events"], base["rested_events"])

    def test_famine_decimates_the_village(self):
        res, events = run_scenario(load_preset("famine"))
        s = stats(events)
        self.assertEqual(res.outcome, "collapsed")
        self.assertGreaterEqual(len(res.left) + len(res.dead), 4)
        self.assertGreater(s["left"] + s["died"], 0)


class GentleScarcityTests(unittest.TestCase):
    def test_gentle_with_total_scarcity_never_kills_or_loses_anyone(self):
        gentle = load_preset("gentle")
        actions = dict(gentle.actions)
        for name in ("farm", "gather_wood", "gather_herbs"):
            actions[name] = replace(actions[name], base=0.0, per_skill=0.0, tool_multiplier=1.0)
        scarcity = replace(
            gentle,
            world=replace(gentle.world, starting_store={"food": 0, "wood": 0, "herbs": 0}, starting_tools=0),
            actions=actions,
        )
        res, events = run_scenario(scarcity)
        s = stats(events)
        self.assertEqual(res.reason, "completed")
        self.assertEqual(res.days_completed, 30)
        self.assertEqual((s["died"], s["left"]), (0, 0))
        self.assertEqual(len(res.alive), 6)
        # health never dropped below the gentle floor (10) at any point of the month
        observed = [e["payload"]["health"] for e in events if "health" in e["payload"]]
        self.assertTrue(observed)
        self.assertGreaterEqual(min(observed), 10)
        self.assertTrue(all(v.hunger == 100 for v in res.state.villagers))
        self.assertEqual(res.outcome, "survived")  # alive, but no food: not prosperous

    def test_same_scarcity_with_death_enabled_is_lethal(self):
        preset = load_preset("default")
        actions = dict(preset.actions)
        for name in ("farm", "gather_wood", "gather_herbs"):
            actions[name] = replace(actions[name], base=0.0, per_skill=0.0, tool_multiplier=1.0)
        preset = replace(
            preset,
            world=replace(preset.world, starting_store={"food": 0, "wood": 0, "herbs": 0}, starting_tools=0),
            actions=actions,
        )
        res, events = run_scenario(preset)
        s = stats(events)
        self.assertEqual(res.outcome, "collapsed")
        self.assertGreaterEqual(s["died"] + s["left"], 1)


if __name__ == "__main__":
    unittest.main()
