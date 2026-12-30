import support

import io
import unittest
from dataclasses import replace

from aiquarium.config import BudgetConfig, LLMConfig
from aiquarium.llm.base import LLMResponse
from aiquarium.llm.budget import UsageTracker
from aiquarium.llm.mock import MockProvider
from aiquarium.presets import load_preset
from aiquarium.sim.engine import Engine
from aiquarium.sim.events import new_event
from aiquarium.ui.terminal import TerminalUI, format_usage_report, print_safe
from aiquarium.world.model import WorldState

ROSTER = {
    "villagers": [
        {"id": "v01", "name": "Mira", "professions": ["farming"], "skills": {"farming": 3}},
        {"id": "v02", "name": "Bram", "professions": ["woodcutting"], "skills": {"woodcutting": 3}},
    ],
    "store": {"food": 54, "wood": 24},
    "tools": [8, 8],
}


class TerminalTestBase(unittest.TestCase):
    def setUp(self):
        self.out = io.StringIO()
        self.ui = TerminalUI(out=self.out, quiet=False)
        self.state = WorldState(seed=1, starting_population=2)
        self.emit(0, -1, "world_created", actor=None, **ROSTER)
        self.lines_before = self.out.getvalue().splitlines()
        self._cursor = len(self.lines_before)

    def emit(self, day, turn, type_, /, actor=None, **payload):
        return self.ui.handle(new_event(self.state, day, turn, type_, actor=actor, **payload))

    def new_lines(self):
        lines = self.out.getvalue().splitlines()
        fresh = lines[self._cursor :]
        self._cursor = len(lines)
        return fresh


class RosterAndStructureTests(TerminalTestBase):
    def test_roster_is_printed(self):
        self.assertEqual(self.lines_before[0], "Villagers: Mira (farming), Bram (woodcutting)")
        self.assertEqual(self.lines_before[1], "Store: food 54, wood 24 | tools: 2")

    def test_day_and_turn_headers(self):
        self.emit(1, 0, "day_started", day=1)
        self.emit(1, 0, "turn_started", day=1, name="morning")
        self.assertEqual(self.new_lines(), ["", "--- Day 1 ---", "[morning]"])

    def test_day_ended_line(self):
        self.emit(1, -1, "day_ended", day=1, alive=["v01", "v02"], store={"food": 30, "wood": 24}, tools=2)
        self.assertEqual(self.new_lines(), ["  End of day 1: 2 alive | food 30, wood 24 | tools 2"])


class ActionLineTests(TerminalTestBase):
    def acted(self, action, outcome, say=None, villager="v01"):
        self.emit(1, 0, "villager_acted", actor=villager, villager=villager, name=self._name(villager), action=action, params={}, say=say, outcome=outcome)
        return self.new_lines()

    def _name(self, vid):
        return {"v01": "Mira", "v02": "Bram"}[vid]

    def test_produce_with_and_without_tool_and_zero_yield(self):
        out = self.acted("farm", {"kind": "produce", "ok": True, "resource": "food", "amount": 5, "skill": 3, "tool_used": True})
        self.assertEqual(out, ["  Mira (farming) farm -> +5 food (tool used)"])
        out = self.acted("farm", {"kind": "produce", "ok": True, "resource": "food", "amount": 3, "skill": 3, "tool_used": False})
        self.assertEqual(out[-1], "  Mira (farming) farm -> +3 food")
        out = self.acted("farm", {"kind": "produce", "ok": True, "resource": "food", "amount": 0, "skill": 0, "tool_used": False})
        self.assertEqual(out[-1], "  Mira (farming) farm -> nothing produced")

    def test_failed_action(self):
        out = self.acted("craft_tool", {"kind": "craft_tool", "ok": False, "reason": "needs 2 wood (store has 0)"})
        self.assertEqual(out, ["  Mira (farming) tries craft_tool but fails: needs 2 wood (store has 0)"])

    def test_craft_heal_rest_idle(self):
        out = self.acted("craft_tool", {"kind": "craft_tool", "ok": True, "tool_durability": 8, "tools": 3})
        self.assertEqual(out, ["  Mira (farming) craft_tool -> crafted a tool (uses: 8); tools in stock: 3"])
        out = self.acted("heal", {"kind": "heal", "ok": True, "target": "v02", "target_name": "Bram", "healed": 34, "health": 94})
        self.assertEqual(out, ["  Mira (farming) heal -> heals Bram (+34 health -> 94)"])
        out = self.acted("rest", {"kind": "rest", "ok": True, "healed": 5, "health": 95})
        self.assertEqual(out, ["  Mira (farming) rests (+5 health -> 95)"])
        out = self.acted("rest", {"kind": "rest", "ok": True, "healed": 0, "health": 100})
        self.assertEqual(out, ["  Mira (farming) rests"])
        out = self.acted("idle", {"kind": "idle", "ok": True})
        self.assertEqual(out, ["  Mira (farming) idles"])

    def test_talk_prints_only_the_speech_line(self):
        self.acted("talk", {"kind": "talk", "ok": True, "target": "v02", "target_name": "Bram"}, say="Hello.")
        self.assertEqual(self.new_lines(), [])
        self.emit(1, 0, "speech", actor="v01", **{"from": "v01", "from_name": "Mira", "to": "v02", "to_name": "Bram", "text": "Hello.", "public": False})
        self.assertEqual(self.new_lines(), ['  Mira -> Bram: "Hello."'])

    def test_public_say(self):
        self.emit(1, 0, "speech", actor="v01", **{"from": "v01", "from_name": "Mira", "to": None, "to_name": None, "text": "Good soil today.", "public": True})
        self.assertEqual(self.new_lines(), ['  Mira: "Good soil today."'])

    def test_injury_tool_break_invalid_and_safe_default(self):
        self.emit(1, 0, "injured", actor="v01", villager="v01", name="Mira", damage=15, health=85)
        self.emit(1, 0, "tool_broken", actor="v01", tools_left=1)
        self.emit(1, 0, "action_invalid", actor="v01", villager="v01", name="Mira", attempt=0, error="no JSON object found in the reply")
        self.emit(1, 0, "safe_default", actor="v01", villager="v01", name="Mira")
        self.assertEqual(
            self.new_lines(),
            [
                "  ! Mira is hurt (-15 health -> 85)",
                "  ! Mira (farming)'s tool breaks. Tools left: 1",
                "  ! Mira: invalid reply (no JSON object found in the reply); asking again",
                "  ! Mira hesitates and rests (safe default)",
            ],
        )

    def test_deaths_and_departures_are_always_printed(self):
        for ui_quiet in (False, True):
            out = io.StringIO()
            ui = TerminalUI(out=out, quiet=ui_quiet)
            ui.handle(new_event(self.state, 0, -1, "world_created", **ROSTER))
            ui.handle(new_event(self.state, 3, -1, "villager_died", villager="v01", name="Mira", cause="starvation"))
            ui.handle(new_event(self.state, 4, -1, "villager_left", villager="v02", name="Bram", reason="hunger"))
            self.assertIn("  Mira has died of starvation.", out.getvalue())
            self.assertIn("  Bram has left the village (hunger).", out.getvalue())


class NightTests(TerminalTestBase):
    def test_night_summary_with_unfed_and_health_changes(self):
        self.emit(2, -1, "night_resolved", day=2, need=24, food_used=12, fed=["v01"], unfed=["v02"], hunger={"v01": 0, "v02": 70}, health_changes={"v02": -15})
        self.emit(2, -1, "health_changed", villager="v02", name="Bram", delta=-15, health=85, reason="starvation")
        self.emit(2, -1, "health_changed", villager="v01", name="Mira", delta=5, health=100, reason="rested")
        self.assertEqual(
            self.new_lines(),
            [
                "",
                "--- Night 2 ---",
                "  The village eats 12/24 food; 1 fed, 1 unfed.",
                "  Unfed: Bram",
                "  Bram is starving (-15 health -> 85)",
                "  Mira recovers (+5 health -> 100)",
            ],
        )

    def test_full_meal_text(self):
        self.emit(1, -1, "night_resolved", day=1, need=24, food_used=24, fed=["v01", "v02"], unfed=[], hunger={}, health_changes={})
        self.assertIn("  The village eats 24/24 food; everyone is fed.", self.new_lines())

    def test_daytime_health_changes_are_not_printed_twice(self):
        self.emit(1, 0, "health_changed", villager="v01", name="Mira", delta=5, health=95, reason="rest")
        self.assertEqual(self.new_lines(), [])

    def test_night_health_words_for_cold_and_hunger(self):
        self.emit(1, -1, "health_changed", villager="v01", name="Mira", delta=-8, health=92, reason="cold")
        self.emit(1, -1, "health_changed", villager="v02", name="Bram", delta=-5, health=95, reason="hunger")
        self.emit(1, -1, "health_changed", villager="v02", name="Bram", delta=-15, health=80, reason="starvation")
        self.assertEqual(
            self.new_lines(),
            [
                "  Mira is suffering from the cold (-8 health -> 92)",
                "  Bram is weakened by hunger (-5 health -> 95)",
                "  Bram is starving (-15 health -> 80)",
            ],
        )


class QuietModeTests(TerminalTestBase):
    def setUp(self):
        super().setUp()
        self.out = io.StringIO()
        self.ui = TerminalUI(out=self.out, quiet=True)
        self.emit(0, -1, "world_created", actor=None, **ROSTER)
        self.lines_before = self.out.getvalue().splitlines()
        self._cursor = len(self.lines_before)

    def test_quiet_prints_only_day_summaries_deaths_departures(self):
        self.assertEqual(self.lines_before, [])
        self.emit(1, 0, "day_started", day=1)
        self.emit(1, 0, "turn_started", day=1, name="morning")
        self.emit(1, 0, "villager_acted", actor="v01", villager="v01", name="Mira", action="farm", params={}, say=None, outcome={"kind": "produce", "ok": True, "resource": "food", "amount": 5, "tool_used": True})
        self.emit(1, -1, "night_resolved", day=1, need=24, food_used=24, fed=["v01", "v02"], unfed=[], hunger={}, health_changes={})
        self.emit(1, -1, "day_ended", day=1, alive=["v01", "v02"], store={"food": 30, "wood": 24}, tools=2)
        self.assertEqual(self.new_lines(), ["  End of day 1: 2 alive | food 30, wood 24 | tools 2"])


class IntegrationTests(unittest.TestCase):
    def test_full_mock_run_through_terminal_ui_is_ascii(self):
        base = load_preset("default")
        preset = replace(base, run=replace(base.run, days=1))
        out = io.StringIO()
        Engine(preset, LLMConfig(), BudgetConfig(), MockProvider(), seed=42, runs_dir="unused-not-written", ui=TerminalUI(out=out), write_log=False).run()
        text = out.getvalue()
        self.assertTrue(text.isascii())
        self.assertIn("Villagers: ", text)
        self.assertIn("--- Day 1 ---", text)
        self.assertIn("[morning]", text)
        self.assertIn("--- Night 1 ---", text)
        self.assertIn("The village eats 24/24 food; everyone is fed.", text)
        self.assertIn("End of day 1: 6 alive", text)

    def test_usage_report_format(self):
        t = UsageTracker(max_requests=100, max_total_tokens=1000)
        t.add(LLMResponse("x", 5, 3, "m", estimated=True), "action")
        t.add(LLMResponse("y", 2, 1, "m", estimated=True), "action")
        text = format_usage_report(t.report("mock", "mock-rule-v1"))
        self.assertTrue(text.isascii())
        self.assertIn("--- Usage report ---", text)
        self.assertIn("provider: mock | model: mock-rule-v1", text)
        self.assertIn("requests: 2 | schema retries: 0 | transport retries: 0 | safe defaults: 0", text)
        self.assertIn("tokens: prompt 7 + completion 4 = 11 (estimated token counts)", text)
        self.assertIn("  action: 2 requests, 7+4 tokens", text)
        self.assertIn("budget caps: requests 100, tokens 1000 | exhausted: no", text)

    def test_usage_report_marks_exhausted_budget(self):
        t = UsageTracker(max_requests=1, max_total_tokens=1000)
        t.add(LLMResponse("x", 5, 3, "m"), "action")
        try:
            t.check()
        except Exception:
            pass
        text = format_usage_report(t.report("evren", "deepseek-v4.1-flash"))
        self.assertIn("exhausted: YES", text)
        self.assertNotIn("estimated", text)


class PrintSafeAndSummaryTests(unittest.TestCase):
    def test_print_safe_keeps_text_when_encoding_allows(self):
        buf = io.StringIO()
        print_safe(buf, "gün günlüğü")
        self.assertEqual(buf.getvalue(), "gün günlüğü\n")

    def test_print_safe_folds_turkish_for_a_cp1252_console(self):
        class Cp1252Stream(io.StringIO):
            encoding = "cp1252"

        buf = Cp1252Stream()
        print_safe(buf, "1. gün günlüğü (sağlık/açlık)")
        self.assertEqual(buf.getvalue(), "1. gun gunlugu (saglik/aclik)\n")

    def test_print_safe_folds_on_non_utf8_pipes_even_if_encodable(self):
        class Cp1254Pipe(io.StringIO):
            encoding = "cp1254"

            def isatty(self):
                return False

        buf = Cp1254Pipe()
        print_safe(buf, "1. gün günlüğü")
        self.assertEqual(buf.getvalue(), "1. gun gunlugu\n")

    def test_print_safe_keeps_turkish_for_a_real_profile_console(self):
        class Cp1254Console(io.StringIO):
            encoding = "cp1254"

            def isatty(self):
                return True

        buf = Cp1254Console()
        print_safe(buf, "1. gün günlüğü")
        self.assertEqual(buf.getvalue(), "1. gün günlüğü\n")

    def test_terminal_day_summary_prints_even_in_quiet_mode(self):
        for quiet in (False, True):
            out = io.StringIO()
            ui = TerminalUI(out=out, quiet=quiet)
            ui.day_summary("# 1. gün günlüğü\n\n## Olgular\n- Ambar: yiyecek 54 -> 60 (+6)\n")
            self.assertIn("## Olgular", out.getvalue())
            self.assertIn("gün günlüğü", out.getvalue())
            self.assertTrue(out.getvalue().startswith("\n"))


if __name__ == "__main__":
    unittest.main()
