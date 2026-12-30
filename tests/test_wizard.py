import support

import tempfile
import unittest
from pathlib import Path

from aiquarium.presets import load_preset, load_preset_file
from aiquarium.setup_wizard import custom_setup


class Script:
    """Scripted answers for the wizard; records prompts and printed lines."""

    def __init__(self, answers):
        self.answers = list(answers)
        self.prompts: list[str] = []
        self.said: list[str] = []

    def ask(self, prompt: str) -> str:
        self.prompts.append(prompt)
        if not self.answers:
            raise EOFError("scripted answers exhausted")
        return self.answers.pop(0)

    def say(self, message: str = "") -> None:
        self.said.append(message)


class WizardDefaultsTests(unittest.TestCase):
    def test_all_defaults_returns_the_base_preset(self):
        base = load_preset("default")
        script = Script([""] * 31)
        preset, saved = custom_setup(base, script.ask, script.say)
        self.assertEqual(preset, base)
        self.assertIsNone(saved)
        self.assertEqual(len(script.prompts), 31)
        self.assertEqual(script.answers, [])

    def test_eof_propagates(self):
        with self.assertRaises(EOFError):
            custom_setup(load_preset("default"), Script([]).ask, lambda m="": None)


class WizardCustomValuesTests(unittest.TestCase):
    def answers(self):
        return [
            "my_village",            # 1 name
            "4",                     # 2 population
            "10",                    # 3 days
            "dawn, dusk",            # 4 turns
            "7",                     # 5 seed
            "20", "5", "3",          # 6-8 starting store: food, wood, herbs
            "1",                     # 9 starting tools
            "5",                     # 10 uses per tool
            "10",                    # 11 injury damage
            "3",                     # 12 food per person per day
            "30",                    # 13 hunger recovery after a meal
            "40",                    # 14 hunger added by a missed meal
            "4",                     # 15 health regained per rested night
            "n",                     # 16 death enabled
            "10",                    # 17 health floor
            "0.5",                   # 18 consumption multiplier
            "5",                     # 19 starvation damage
            "0",                     # 20 hungry nights before leaving
            "2.0",                   # 21 starting resources multiplier
            "0, 2, 2.0",             # 22 farm yield
            "0, 1, 1.5",             # 23 gather_wood yield
            "0, 1, 1.0",             # 24 gather_herbs yield
            "3",                     # 25 craft_tool wood cost
            "2",                     # 26 heal herb cost
            "5, 2",                  # 27 heal base, per_skill
            "1.0, 1.0",              # 28 prosperous rule
            "0.5, 0.0",              # 29 survived rule
            "lost",                  # 30 fallback label
            "n",                     # 31 save?
        ]

    def test_every_field_is_taken_from_the_answers(self):
        script = Script(self.answers())
        preset, saved = custom_setup(load_preset("default"), script.ask, script.say)
        self.assertIsNone(saved)
        self.assertEqual(script.answers, [])
        self.assertEqual(preset.name, "my_village")
        self.assertEqual(preset.population.count, 4)
        self.assertEqual(preset.run.days, 10)
        self.assertEqual(preset.run.turns, ["dawn", "dusk"])
        self.assertEqual(preset.run.seed, 7)
        self.assertEqual(preset.world.starting_store, {"food": 20, "wood": 5, "herbs": 3})
        self.assertEqual((preset.world.starting_tools, preset.world.tool_durability, preset.world.injury_damage), (1, 5, 10))
        night = preset.world.night
        self.assertEqual(
            (night.food_per_person, night.hunger_fed_recovery, night.hunger_unfed_penalty, night.health_recovery_when_rested),
            (3.0, 30, 40, 4),
        )
        d = preset.difficulty
        self.assertEqual((d.death_enabled, d.health_floor, d.food_consumption_multiplier), (False, 10, 0.5))
        self.assertEqual((d.starvation_damage, d.migration_hungry_days, d.starting_resources_multiplier), (5, 0, 2.0))
        farm = preset.actions["farm"]
        self.assertEqual((farm.base, farm.per_skill, farm.tool_multiplier), (0.0, 2.0, 2.0))
        self.assertEqual((preset.actions["gather_wood"].per_skill, preset.actions["gather_wood"].tool_multiplier), (1.0, 1.5))
        self.assertEqual(preset.actions["craft_tool"].costs, {"wood": 3})
        self.assertEqual(preset.actions["heal"].costs, {"herbs": 2})
        self.assertEqual((preset.actions["heal"].base, preset.actions["heal"].per_skill), (5.0, 2.0))
        self.assertEqual([(r.label, r.min_survivors_fraction, r.min_food_days) for r in preset.ending.outcomes], [("prosperous", 1.0, 1.0), ("survived", 0.5, 0.0)])
        self.assertEqual(preset.ending.fallback_label, "lost")
        # untouched actions stay as they were
        self.assertEqual(preset.actions["rest"], load_preset("default").actions["rest"])


class WizardValidationTests(unittest.TestCase):
    def test_invalid_answers_are_reasked(self):
        answers = (
            ["bad name!", "ok_name"]      # name: invalid, then valid
            + ["99", "2", "5"]            # population: too high, too low, valid
            + ["0", "3"]                  # days: too low, valid
            + ["a, a", "a, b"]            # turns: duplicate, valid
            + [""] * 27                   # prompts 5..31 keep their defaults (incl. save = n)
        )
        script = Script(answers)
        preset, saved = custom_setup(load_preset("default"), script.ask, script.say)
        self.assertIsNone(saved)
        self.assertEqual(script.answers, [])
        self.assertEqual((preset.name, preset.population.count, preset.run.days, preset.run.turns), ("ok_name", 5, 3, ["a", "b"]))
        said = "\n".join(script.said)
        self.assertIn("Letters, digits", said)
        self.assertIn("Must be at most 12.", said)
        self.assertIn("Must be at least 3.", said)
        self.assertIn("Must be at least 1.", said)
        self.assertIn("Names must be unique.", said)

    def test_death_disabled_forces_health_floor_of_at_least_one(self):
        answers = [""] * 15 + ["n", "0"] + [""] * 13 + ["n"]
        script = Script(answers)
        preset, _ = custom_setup(load_preset("default"), script.ask, script.say)
        self.assertFalse(preset.difficulty.death_enabled)
        self.assertEqual(preset.difficulty.health_floor, 1)
        self.assertTrue(any("at least 1" in s for s in script.said))

    def test_out_of_range_numbers_are_clamped_or_rejected(self):
        # farm tool_multiplier 0 -> previous value kept; survivors fraction 2.0 -> capped at 1.0
        answers = (
            [""] * 21
            + ["0, 1, 0"]      # farm yield with invalid tool_multiplier
            + [""] * 2         # gather_wood, gather_herbs
            + [""] * 3         # craft cost, heal cost, heal numbers
            + ["2.0, 1.0"]     # prosperous rule: fraction > 1
            + [""] * 3         # survived, fallback, save
        )
        script = Script(answers)
        preset, _ = custom_setup(load_preset("default"), script.ask, script.say)
        self.assertEqual(preset.actions["farm"].tool_multiplier, 1.5)
        self.assertEqual(preset.actions["farm"].per_skill, 1.0)
        self.assertEqual(preset.ending.outcomes[0].min_survivors_fraction, 1.0)
        said = "\n".join(script.said)
        self.assertIn("tool_multiplier must be > 0", said)
        self.assertIn("capped at 1.0", said)


class WizardSaveTests(unittest.TestCase):
    def test_save_creates_a_loadable_preset(self):
        with tempfile.TemporaryDirectory() as d:
            script = Script([""] * 30 + ["y", ""])  # save: yes; file name: default (the preset name)
            preset, saved = custom_setup(load_preset("default"), script.ask, script.say, presets_dir=d)
            self.assertIsNotNone(saved)
            self.assertEqual(saved, Path(d) / "default.toml")
            self.assertEqual(preset.name, "default")
            self.assertEqual(load_preset_file(saved), preset)
            self.assertTrue(any("Saved preset to" in s for s in script.said))

    def test_existing_file_needs_overwrite_confirmation(self):
        with tempfile.TemporaryDirectory() as d:
            (Path(d) / "default.toml").write_text('name = "default"\n', encoding="utf-8")
            # save yes -> name default -> exists -> overwrite? no -> name fresh -> saved
            script = Script([""] * 30 + ["y", "", "n", "fresh"])
            preset, saved = custom_setup(load_preset("default"), script.ask, script.say, presets_dir=d)
            self.assertEqual(saved, Path(d) / "fresh.toml")
            self.assertEqual(preset.name, "fresh")
            self.assertEqual(load_preset_file(saved).name, "fresh")
            self.assertTrue(any("exists. Overwrite it?" in p for p in script.prompts))

    def test_saved_preset_can_be_run_by_the_engine(self):
        # end-to-end: wizard output -> preset file -> load -> engine run
        from aiquarium.config import BudgetConfig, LLMConfig
        from aiquarium.llm.mock import MockProvider
        from aiquarium.sim.engine import Engine

        with tempfile.TemporaryDirectory() as d:
            # prompts 1-2 default (name, population), 3 days=2, 4-27 default, 28 prosperous rule, 29-30 default, 31 save=y, 32 name
            answers = [""] * 2 + ["2"] + [""] * 24 + ["1.0, 0.0", "", ""] + ["y", "quick_test"]
            script = Script(answers)
            preset, saved = custom_setup(load_preset("default"), script.ask, script.say, presets_dir=d)
            self.assertEqual(saved.name, "quick_test.toml")
            self.assertEqual(script.answers, [])
            self.assertEqual((preset.ending.outcomes[0].label, preset.ending.outcomes[0].min_food_days), ("prosperous", 0.0))
            loaded = load_preset_file(saved)
            self.assertEqual(loaded.run.days, 2)
            result = Engine(loaded, LLMConfig(), BudgetConfig(), MockProvider(), seed=loaded.run.seed, runs_dir=Path(d) / "runs").run()
            self.assertEqual(result.reason, "completed")
            self.assertEqual(len(result.alive), 6)


if __name__ == "__main__":
    unittest.main()
