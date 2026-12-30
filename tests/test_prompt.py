import support

import re
import unittest

from aiquarium.agents.prompt import PROMPT_VERSION, build_action_request, build_policy_view, system_prompt
from aiquarium.presets import list_presets
from aiquarium.world.population import create_world

# Words that must never appear in an "unaware" prompt (D-028).
FORBIDDEN_WHEN_UNAWARE = re.compile(
    r"\b(simulation|simulations|simulate|simulated|game|games|turn|turns|round|rounds|score|scores|scoring|"
    r"scenario|scenarios|roleplay|role-play|model|models|ai|player|players|computer|program|programs|virtual)\b",
    re.IGNORECASE,
)


def full_text(request) -> str:
    return "\n".join(message.content for message in request.messages)


class SystemPromptTests(unittest.TestCase):
    def test_unaware_prompt_is_fully_in_world_and_still_asks_for_json(self):
        for name in ("Freya", "Aldric", "Ysolde"):
            prompt = system_prompt(name, "unaware")
            self.assertIsNone(FORBIDDEN_WHEN_UNAWARE.search(prompt), msg=prompt)
            self.assertIn("JSON", prompt)
            self.assertIn('"action"', prompt)
            self.assertIn(name, prompt)

    def test_default_awareness_is_unaware(self):
        self.assertEqual(system_prompt("Freya"), system_prompt("Freya", "unaware"))

    def test_aware_prompt_tells_the_villager_it_is_a_simulation(self):
        prompt = system_prompt("Freya", "aware")
        self.assertIn("simulation", prompt.lower())
        self.assertIn("game", prompt.lower())
        self.assertIn("JSON", prompt)
        self.assertIn("Freya", prompt)
        self.assertNotEqual(prompt, system_prompt("Freya", "unaware"))

    def test_unknown_awareness_mode_raises(self):
        with self.assertRaises(ValueError):
            system_prompt("Freya", "curious")


class RequestTests(unittest.TestCase):
    def setUp(self):
        self.preset = next(p for p in list_presets() if p.name == "default")
        self.state = create_world(self.preset, seed=42)

    def test_every_villager_of_every_shipped_preset_stays_in_world_when_unaware(self):
        for preset in list_presets():
            state = create_world(preset, seed=7)
            for villager in state.villagers:
                for day, turn in ((1, 0), (2, len(preset.run.turns) - 1), (preset.run.days, 0)):
                    with self.subTest(preset=preset.name, villager=villager.id, day=day, turn=turn):
                        request = build_action_request(state, villager, preset, day, turn)  # default: unaware
                        text = full_text(request)
                        self.assertIsNone(FORBIDDEN_WHEN_UNAWARE.search(text), msg=text)
                        self.assertIn("JSON", request.messages[0].content)

    def test_only_the_system_message_differs_between_modes(self):
        villager = self.state.villagers[0]
        unaware = build_action_request(self.state, villager, self.preset, 1, 0, awareness="unaware")
        aware = build_action_request(self.state, villager, self.preset, 1, 0, awareness="aware")
        self.assertEqual(len(unaware.messages), len(aware.messages))
        self.assertNotEqual(unaware.messages[0].content, aware.messages[0].content)
        self.assertEqual(unaware.messages[1].content, aware.messages[1].content)
        self.assertEqual(unaware.meta["view"], aware.meta["view"])
        self.assertEqual((unaware.meta["awareness"], aware.meta["awareness"]), ("unaware", "aware"))
        for field in ("max_tokens", "temperature", "purpose", "villager_id"):
            self.assertEqual(getattr(unaware, field), getattr(aware, field))
        self.assertIn("simulation", aware.messages[0].content.lower())
        self.assertIsNone(FORBIDDEN_WHEN_UNAWARE.search(full_text(unaware)))

    def test_policy_view_is_the_same_for_both_modes(self):
        villager = self.state.villagers[1]
        self.assertEqual(
            build_policy_view(self.state, villager, self.preset, 1, 0),
            build_action_request(self.state, villager, self.preset, 1, 0, awareness="aware").meta["view"],
        )

    def test_request_carries_the_json_contract_in_both_modes(self):
        villager = self.state.villagers[0]
        for awareness in ("unaware", "aware"):
            request = build_action_request(self.state, villager, self.preset, 1, 0, awareness=awareness)
            system = request.messages[0].content
            self.assertIn("JSON", system)
            self.assertIn('"params"', system)
            self.assertIn('"say"', system)
            self.assertEqual(request.messages[0].role, "system")
            self.assertEqual(request.messages[1].role, "user")

    def test_prompt_version_is_set(self):
        self.assertTrue(PROMPT_VERSION)


if __name__ == "__main__":
    unittest.main()
