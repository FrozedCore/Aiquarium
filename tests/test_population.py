import support

import unittest
from dataclasses import asdict, replace

from aiquarium.presets import Preset, load_preset
from aiquarium.world.model import round_half_up
from aiquarium.world.population import (
    FEARS,
    HIDDEN_GOALS,
    TEMPERAMENTS,
    VALUES,
    assign_professions,
    create_world,
)


def with_population(preset: Preset, count: int) -> Preset:
    return replace(preset, population=replace(preset.population, count=count))


class RoundHalfUpTests(unittest.TestCase):
    def test_rounds_halves_upwards(self):
        cases = {0.5: 1, 1.5: 2, 2.5: 3, 40.5: 41, 4.49: 4, 4.5: 5, 0.0: 0, 1.49: 1}
        for value, expected in cases.items():
            self.assertEqual(round_half_up(value), expected, msg=str(value))


class AssignProfessionsTests(unittest.TestCase):
    def setUp(self):
        self.professions = ["farming", "woodcutting", "smithing", "healing", "foraging"]
        self.repeat = ["farming", "woodcutting", "healing", "smithing", "foraging", "farming", "woodcutting"]

    def test_three_villagers_hold_two_professions_each_some(self):
        a = assign_professions(3, self.professions, self.repeat)
        self.assertEqual(a, [["farming", "healing"], ["woodcutting", "foraging"], ["smithing"]])

    def test_four_villagers(self):
        a = assign_professions(4, self.professions, self.repeat)
        self.assertEqual(a[0], ["farming", "foraging"])
        self.assertEqual([a[1], a[2], a[3]], [["woodcutting"], ["smithing"], ["healing"]])

    def test_six_and_twelve_use_repeat_order(self):
        a6 = assign_professions(6, self.professions, self.repeat)
        self.assertEqual(a6[5], ["farming"])
        a12 = assign_professions(12, self.professions, self.repeat)
        flat = [p for group in a12 for p in group]
        self.assertEqual(flat.count("farming"), 3)
        self.assertEqual(flat.count("woodcutting"), 3)
        self.assertEqual(flat.count("healing"), 2)
        self.assertEqual(flat.count("smithing"), 2)
        self.assertEqual(flat.count("foraging"), 2)
        self.assertTrue(all(len(g) == 1 for g in a12))


class CreateWorldTests(unittest.TestCase):
    def test_every_population_size_from_3_to_12(self):
        base = load_preset("default")
        for count in range(3, 13):
            with self.subTest(count=count):
                state = create_world(with_population(base, count), seed=42)
                self.assertEqual(len(state.villagers), count)
                self.assertEqual(state.starting_population, count)
                self.assertEqual([v.id for v in state.villagers], [f"v{i:02d}" for i in range(1, count + 1)])
                # every profession is represented
                covered = {p for v in state.villagers for p in v.professions}
                self.assertEqual(covered, set(base.population.professions))
                # everyone has at most two professions, first at primary skill, further at secondary
                for v in state.villagers:
                    self.assertIn(len(v.professions), (1, 2))
                    self.assertEqual(v.skills[v.professions[0]], base.population.primary_skill)
                    for extra in v.professions[1:]:
                        self.assertEqual(v.skills[extra], base.population.secondary_skill)
                    self.assertEqual(set(v.skills), set(v.professions))
                # names unique, personalities complete
                self.assertEqual(len({v.name for v in state.villagers}), count)
                for v in state.villagers:
                    self.assertEqual(len(v.personality.temperament), 2)
                    self.assertTrue(set(v.personality.temperament) <= set(TEMPERAMENTS))
                    self.assertEqual(len(v.personality.values), 2)
                    self.assertTrue(set(v.personality.values) <= set(VALUES))
                    self.assertIn(v.personality.fear, FEARS)
                    self.assertIn(v.personality.hidden_goal, HIDDEN_GOALS)
                # directed relationships to every other villager start at zero
                for v in state.villagers:
                    self.assertEqual(len(v.relationships), count - 1)
                    self.assertNotIn(v.id, v.relationships)
                    self.assertTrue(all(r.trust == 0 and r.resentment == 0 for r in v.relationships.values()))

    def test_default_population_has_two_farmers_and_one_of_the_rest(self):
        state = create_world(load_preset("default"))
        flat = [p for v in state.villagers for p in v.professions]
        self.assertEqual(flat.count("farming"), 2)
        for prof in ("woodcutting", "smithing", "healing", "foraging"):
            self.assertEqual(flat.count(prof), 1)
        self.assertEqual(state.villagers[5].professions, ["farming"])  # 6th villager: repeat_order[0]

    def test_small_band_generalist_and_crowded_repeats(self):
        small = create_world(load_preset("small_band"))
        self.assertEqual(small.villagers[0].professions, ["farming", "foraging"])
        self.assertEqual(small.villagers[0].skills, {"farming": 3, "foraging": 2})
        self.assertEqual(small.villagers[1].professions, ["woodcutting"])
        crowded = create_world(load_preset("crowded"))
        self.assertEqual(len(crowded.villagers), 12)
        self.assertTrue(all(len(v.professions) == 1 for v in crowded.villagers))

    def test_same_seed_is_reproducible_and_seed_changes_people(self):
        preset = load_preset("default")
        a = create_world(preset, seed=7)
        b = create_world(preset, seed=7)
        c = create_world(preset, seed=8)
        self.assertEqual(asdict(a), asdict(b))
        self.assertNotEqual([v.name for v in a.villagers], [v.name for v in c.villagers])

    def test_preset_seed_is_used_when_no_seed_is_given(self):
        preset = load_preset("default")
        self.assertEqual(asdict(create_world(preset)), asdict(create_world(preset, preset.run.seed)))

    def test_starting_resources_follow_preset_and_multiplier(self):
        default = create_world(load_preset("default"))
        self.assertEqual(default.village.store, {"food": 30, "wood": 24, "herbs": 8})
        self.assertEqual(default.village.tools, [8, 8])

        gentle = create_world(load_preset("gentle"))
        self.assertEqual(gentle.village.store, {"food": 45, "wood": 36, "herbs": 12})
        self.assertEqual(gentle.village.tools, [8, 8, 8])

        harsh = create_world(load_preset("harsh"))
        self.assertEqual(harsh.village.store, {"food": 23, "wood": 18, "herbs": 6})  # 22.5 rounds half up
        self.assertEqual(harsh.village.tools, [8, 8])

        famine = create_world(load_preset("famine"))
        self.assertEqual(famine.village.store, {"food": 15, "wood": 12, "herbs": 4})
        self.assertEqual(famine.village.tools, [8])

    def test_positive_starting_tools_never_round_to_zero(self):
        preset = load_preset("default")
        tiny = replace(preset, difficulty=replace(preset.difficulty, starting_resources_multiplier=0.1))
        state = create_world(tiny)
        self.assertEqual(len(state.village.tools), 1)

    def test_zero_starting_tools_stays_zero(self):
        preset = load_preset("default")
        no_tools = replace(preset, world=replace(preset.world, starting_tools=0))
        self.assertEqual(create_world(no_tools).village.tools, [])

    def test_living_excludes_dead_and_left(self):
        state = create_world(load_preset("default"))
        state.villagers[0].alive = False
        state.villagers[1].left = True
        self.assertEqual([v.id for v in state.living()], ["v03", "v04", "v05", "v06"])
        self.assertEqual(state.villager("v02").id, "v02")
        with self.assertRaises(KeyError):
            state.villager("v99")


if __name__ == "__main__":
    unittest.main()
