import support

import copy
import os
import tempfile
import tomllib
import unittest
from dataclasses import replace
from pathlib import Path

from aiquarium.presets import (
    ActionSpec,
    Preset,
    PresetError,
    dump_preset,
    list_presets,
    load_preset,
    load_preset_file,
    preset_from_dict,
    preset_to_dict,
    save_preset,
    validate_preset,
)

SHIPPED = ["crowded", "default", "famine", "gentle", "harsh", "small_band"]


def base_dict() -> dict:
    return copy.deepcopy(preset_to_dict(Preset()))


class ShippedPresetsTests(unittest.TestCase):
    def test_all_shipped_presets_load(self):
        names = sorted(p.name for p in list_presets())
        self.assertEqual(names, SHIPPED)

    def test_default_matches_d030_numbers(self):
        p = load_preset("default")
        self.assertEqual(p.run.days, 30)
        self.assertEqual(p.run.seed, 42)
        self.assertEqual(p.run.turns, ["morning", "afternoon", "evening"])
        self.assertEqual(p.population.count, 6)
        self.assertEqual(p.population.primary_skill, 3)
        self.assertEqual(p.population.secondary_skill, 2)
        self.assertEqual(p.population.repeat_order[:2], ["farming", "woodcutting"])
        self.assertEqual(p.population.repeat_order[2], "healing")
        self.assertEqual(p.world.starting_store, {"food": 30, "wood": 24, "herbs": 8})
        self.assertEqual((p.world.starting_tools, p.world.tool_durability, p.world.injury_damage), (2, 8, 15))
        self.assertEqual(p.world.hunger_work_penalty, 1.0)
        night = p.world.night
        self.assertEqual((night.food_resource, night.food_per_person), ("food", 4.0))
        self.assertEqual((night.hunger_fed_recovery, night.hunger_unfed_penalty, night.health_recovery_when_rested), (25, 50, 3))
        self.assertEqual((night.wood_resource, night.wood_per_person, night.cold_damage), ("wood", 2.0, 8))
        self.assertEqual(night.spoilage, {"food": 0.25, "herbs": 0.25})
        self.assertEqual((night.hunger_harm_at, night.hunger_harm_damage, night.sharing), (50, 5, "roll_order"))
        self.assertTrue(p.difficulty.death_enabled)
        self.assertEqual(p.difficulty.food_consumption_multiplier, 1.0)
        self.assertEqual(p.difficulty.starvation_damage, 15)
        self.assertEqual(p.difficulty.migration_hungry_days, 4)
        self.assertEqual(p.difficulty.crisis_chance_per_day, 0.08)
        self.assertEqual(p.difficulty.starting_resources_multiplier, 1.0)
        self.assertEqual(
            sorted(p.actions), ["craft_tool", "farm", "forage", "gather_herbs", "gather_wood", "heal", "idle", "rest", "talk"]
        )
        farm = p.actions["farm"]
        self.assertEqual(farm.kind, "produce")
        self.assertEqual((farm.skill, farm.resource, farm.base, farm.per_skill, farm.tool_multiplier), ("farming", "food", 0.0, 0.75, 2.0))
        self.assertEqual(farm.injury_chance, 0.12)
        self.assertEqual(p.actions["gather_wood"].per_skill, 0.75)
        self.assertEqual(p.actions["gather_wood"].tool_multiplier, 2.0)
        forge = p.actions["forage"]
        self.assertEqual((forge.kind, forge.resource, forge.base, forge.per_skill, forge.tool_multiplier, forge.injury_chance), ("produce", "food", 1.0, 0.0, 1.0, 0.0))
        self.assertEqual(p.actions["craft_tool"].costs, {"wood": 2})
        self.assertEqual(p.actions["craft_tool"].injury_chance, 0.12)
        self.assertEqual(p.actions["heal"].costs, {"herbs": 1})
        self.assertEqual((p.actions["heal"].base, p.actions["heal"].per_skill), (10.0, 8.0))
        self.assertEqual([o.label for o in p.ending.outcomes], ["prosperous", "survived"])
        self.assertEqual(p.ending.fallback_label, "collapsed")

    def test_gentle_never_kills_or_leaves(self):
        p = load_preset("gentle")
        self.assertFalse(p.difficulty.death_enabled)
        self.assertEqual(p.difficulty.health_floor, 10)
        self.assertEqual(p.difficulty.food_consumption_multiplier, 0.5)
        self.assertEqual(p.difficulty.migration_hungry_days, 0)
        self.assertEqual(p.difficulty.crisis_chance_per_day, 0.0)
        self.assertEqual(p.difficulty.starting_resources_multiplier, 1.5)

    def test_harsh_famine_and_size_variants(self):
        harsh = load_preset("harsh")
        self.assertEqual(harsh.difficulty.food_consumption_multiplier, 1.2)
        self.assertEqual(harsh.difficulty.starvation_damage, 25)
        self.assertEqual(harsh.difficulty.migration_hungry_days, 2)
        self.assertEqual(harsh.difficulty.crisis_chance_per_day, 0.2)
        self.assertEqual(harsh.difficulty.crisis_severity_multiplier, 1.5)
        self.assertEqual(harsh.difficulty.starting_resources_multiplier, 0.75)

        famine = load_preset("famine")
        self.assertEqual(famine.difficulty.migration_hungry_days, 3)
        self.assertEqual(famine.difficulty.starting_resources_multiplier, 0.5)
        self.assertEqual(famine.actions["farm"].per_skill, 0.25)  # blighted harvest
        self.assertEqual(famine.actions["farm"].tool_multiplier, 1.0)

        self.assertEqual(load_preset("small_band").population.count, 4)
        self.assertEqual(load_preset("small_band").run.days, 20)
        self.assertEqual(load_preset("crowded").population.count, 12)

    def test_dump_round_trip_is_stable(self):
        for p in list_presets():
            with self.subTest(preset=p.name):
                text = dump_preset(p)
                again = preset_from_dict(tomllib.loads(text))
                self.assertEqual(again, p)
                self.assertEqual(dump_preset(again), text)

    def test_preset_to_dict_round_trip(self):
        p = load_preset("gentle")
        self.assertEqual(preset_from_dict(preset_to_dict(p)), p)

    def test_dump_round_trip_with_non_default_values(self):
        # every tunable moved away from its dataclass default must survive dump -> load
        p = load_preset("default")
        tuned = replace(
            p,
            name="tuned",
            world=replace(
                p.world,
                starting_store={"food": 40, "wood": 20, "herbs": 6},
                starting_tools=3,
                tool_durability=5,
                injury_damage=9,
                hunger_work_penalty=0.3,
                night=replace(
                    p.world.night,
                    food_resource="food",
                    food_per_person=3.0,
                    hunger_fed_recovery=20,
                    hunger_unfed_penalty=45,
                    health_recovery_when_rested=2,
                    wood_resource="wood",
                    wood_per_person=0.5,
                    cold_damage=3,
                    spoilage={"food": 0.1, "herbs": 0.05},
                    hunger_harm_at=70,
                    hunger_harm_damage=2,
                    sharing="equal",
                ),
            ),
        )
        text = dump_preset(tuned)
        again = preset_from_dict(tomllib.loads(text))
        self.assertEqual(again, tuned)
        self.assertEqual(again.world.hunger_work_penalty, 0.3)
        self.assertEqual(again.world.night.sharing, "equal")
        self.assertEqual(again.world.night.spoilage, {"food": 0.1, "herbs": 0.05})

    def test_save_and_load_by_path(self):
        p = load_preset("default")
        with tempfile.TemporaryDirectory() as d:
            path = save_preset(replace(p, name="my_village", description="saved by test"), Path(d) / "my_village.toml")
            back = load_preset(str(path))
        self.assertEqual(back.name, "my_village")
        self.assertEqual(back.actions, p.actions)
        self.assertEqual(back.difficulty, p.difficulty)

    def test_load_by_name_from_other_directory_and_cwd_shadowing(self):
        old = Path.cwd()
        with tempfile.TemporaryDirectory() as d:
            os.chdir(d)
            try:
                self.assertEqual(load_preset("default").run.days, 30)  # found in repo presets/
                local = Path(d) / "presets"
                local.mkdir()
                save_preset(replace(load_preset("default"), run=replace(Preset().run, days=5)), local / "default.toml")
                self.assertEqual(load_preset("default").run.days, 5)  # ./presets shadows
            finally:
                os.chdir(old)

    def test_unknown_preset_is_reported_with_available_names(self):
        with self.assertRaises(PresetError) as ctx:
            load_preset("no_such_preset")
        self.assertIn("default", str(ctx.exception))


class PresetValidationTests(unittest.TestCase):
    def assert_invalid(self, mutate, needle=None):
        d = base_dict()
        mutate(d)
        with self.assertRaises(PresetError) as ctx:
            preset_from_dict(d)
        if needle:
            self.assertIn(needle, str(ctx.exception))

    def test_valid_base_dict_round_trips(self):
        self.assertEqual(preset_from_dict(base_dict()), Preset())

    def test_structural_errors(self):
        self.assert_invalid(lambda d: d.update(extra=1), "unknown key")
        self.assert_invalid(lambda d: d["run"].update(days=0), "run.days")
        self.assert_invalid(lambda d: d["run"].update(turns=[]), "run.turns")
        self.assert_invalid(lambda d: d["run"].update(turns=["morning", "morning"]), "unique")
        self.assert_invalid(lambda d: d["run"].update(seed="x"), "run.seed")
        self.assert_invalid(lambda d: d["population"].update(count=2), "population.count")
        self.assert_invalid(lambda d: d["population"].update(count=13), "population.count")
        self.assert_invalid(lambda d: d["population"].update(professions=[]), "professions")
        self.assert_invalid(lambda d: d["population"].update(professions=["farming", "farming"]), "unique")
        self.assert_invalid(lambda d: d["population"].update(repeat_order=["farming", "magic"]), "repeat_order")
        self.assert_invalid(lambda d: d["population"].update(secondary_skill=4), "secondary_skill")
        self.assert_invalid(lambda d: d["world"].update(starting_store={"wood": 1, "herbs": 1}), "food_resource")
        self.assert_invalid(lambda d: d["world"].update(starting_store={"food": -1, "wood": 1, "herbs": 1}), "starting_store")
        self.assert_invalid(lambda d: d["world"].update(tool_durability=0), "tool_durability")
        self.assert_invalid(lambda d: d["world"]["night"].update(food_per_person=0), "food_per_person")
        self.assert_invalid(lambda d: d["difficulty"].update(death_enabled=False, health_floor=0), "health_floor")
        self.assert_invalid(lambda d: d["difficulty"].update(starvation_damage=-1), "starvation_damage")
        self.assert_invalid(lambda d: d["difficulty"].update(migration_hungry_days=-1), "migration_hungry_days")
        self.assert_invalid(lambda d: d["difficulty"].update(crisis_chance_per_day=1.5), "crisis_chance_per_day")

    def test_night_rebalance_fields_are_validated(self):
        self.assert_invalid(lambda d: d["world"]["night"].update(sharing="lottery"), "sharing")
        self.assert_invalid(lambda d: d["world"]["night"].update(spoilage={"gold": 0.2}), "spoilage")
        self.assert_invalid(lambda d: d["world"]["night"].update(spoilage={"food": 1.0}), "spoilage.food")
        self.assert_invalid(lambda d: d["world"]["night"].update(spoilage={"food": -0.1}), "spoilage.food")
        self.assert_invalid(lambda d: d["world"]["night"].update(wood_per_person=-1), "wood_per_person")
        self.assert_invalid(lambda d: d["world"]["night"].update(wood_resource="peat", wood_per_person=1.0), "wood_resource")
        self.assert_invalid(lambda d: d["world"]["night"].update(cold_damage=-1), "cold_damage")
        self.assert_invalid(lambda d: d["world"]["night"].update(hunger_harm_at=0), "hunger_harm_at")
        self.assert_invalid(lambda d: d["world"]["night"].update(hunger_harm_at=101), "hunger_harm_at")
        self.assert_invalid(lambda d: d["world"]["night"].update(hunger_harm_damage=-1), "hunger_harm_damage")
        self.assert_invalid(lambda d: d["world"].update(hunger_work_penalty=1.5), "hunger_work_penalty")
        # a preset without firewood does not need a wood resource in its store
        d = base_dict()
        d["world"]["night"].update(wood_per_person=0.0, wood_resource="peat")
        self.assertEqual(preset_from_dict(d).world.night.wood_per_person, 0.0)
        # every sharing policy is accepted
        for policy in ("roll_order", "equal", "hungriest_first", "random"):
            d = base_dict()
            d["world"]["night"]["sharing"] = policy
            self.assertEqual(preset_from_dict(d).world.night.sharing, policy)

    def test_action_errors(self):
        self.assert_invalid(lambda d: d["actions"].pop("rest"), "rest")
        self.assert_invalid(lambda d: d["actions"]["farm"].update(kind="cast_spell"), "kind")
        self.assert_invalid(lambda d: d["actions"]["farm"].update(resource=None), "resource")
        self.assert_invalid(lambda d: d["actions"]["farm"].update(skill="alchemy"), "skill")
        self.assert_invalid(lambda d: d["actions"]["farm"].update(health_gain=1.0), "health_gain")
        self.assert_invalid(lambda d: d["actions"]["farm"].update(tool_multiplier=0.0), "tool_multiplier")
        self.assert_invalid(lambda d: d["actions"]["farm"].update(injury_chance=1.5), "injury_chance")
        self.assert_invalid(lambda d: d["actions"]["craft_tool"].update(costs={"gold": 1}), "gold")
        self.assert_invalid(lambda d: d["actions"]["craft_tool"].update(costs={"wood": 0}), ">= 1")
        self.assert_invalid(lambda d: d["actions"]["heal"].update(costs={}), "costs")
        self.assert_invalid(lambda d: d["actions"].update({"bad name": {"kind": "idle"}}), "action names")
        def drop_all_produce(d):
            for name in ("farm", "gather_wood", "gather_herbs", "forage"):
                d["actions"].pop(name)

        self.assert_invalid(drop_all_produce, "produce")

    def test_ending_errors(self):
        self.assert_invalid(lambda d: d["ending"].update(outcomes=[]), "outcomes")
        self.assert_invalid(lambda d: d["ending"]["outcomes"][1].update(label="prosperous"), "duplicate")
        self.assert_invalid(lambda d: d["ending"]["outcomes"][0].update(min_survivors_fraction=1.5), "min_survivors_fraction")
        self.assert_invalid(lambda d: d["ending"]["outcomes"][0].update(min_food_days=-1), "min_food_days")
        self.assert_invalid(lambda d: d["ending"].update(fallback_label=""), "fallback_label")

    def test_bad_names(self):
        self.assert_invalid(lambda d: d.update(name="bad name!"), "name")
        ok = base_dict()
        ok["name"] = "my-village_2"
        self.assertEqual(preset_from_dict(ok).name, "my-village_2")

    def test_validate_flags_irrelevant_fields_on_in_memory_preset(self):
        p = Preset()
        p.actions["heal"] = ActionSpec("heal", skill="healing", min_skill=1, costs={"herbs": 1}, base=10.0, per_skill=8.0, injury_chance=0.05)
        with self.assertRaises(PresetError):
            validate_preset(p)

    def test_permissive_int_for_float_and_empty_repeat_order_defaults(self):
        d = base_dict()
        d["world"]["night"]["food_per_person"] = 3  # int where float expected
        d["population"]["repeat_order"] = []
        p = preset_from_dict(d)
        self.assertEqual(p.world.night.food_per_person, 3.0)
        self.assertEqual(p.population.repeat_order, p.population.professions)


class PresetFileErrorTests(unittest.TestCase):
    def test_invalid_toml_file(self):
        with tempfile.TemporaryDirectory() as d:
            path = Path(d) / "broken.toml"
            path.write_text("[run\ndays = 3", encoding="utf-8")
            with self.assertRaises(PresetError) as ctx:
                load_preset_file(path)
            self.assertIn("invalid TOML", str(ctx.exception))

    def test_unknown_action_key_in_file(self):
        with tempfile.TemporaryDirectory() as d:
            path = Path(d) / "typo.toml"
            path.write_text(
                'name = "typo"\n[actions.farm]\nkind = "produce"\nskill = "farming"\nresource = "food"\nfoo = 1\n',
                encoding="utf-8",
            )
            with self.assertRaises(PresetError) as ctx:
                load_preset_file(path)
            self.assertIn("foo", str(ctx.exception))

    def test_missing_file(self):
        with self.assertRaises(PresetError):
            load_preset_file(Path(tempfile.gettempdir()) / "definitely_missing_preset.toml")


if __name__ == "__main__":
    unittest.main()
