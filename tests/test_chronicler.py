import support

import io
import json
import os
import tempfile
import unittest
from contextlib import redirect_stderr, redirect_stdout
from dataclasses import replace
from pathlib import Path

from aiquarium.chronicler import (
    DEFAULT_LANGUAGE,
    LANGUAGES,
    Chronicler,
    compute_day_facts,
    labels,
    render_day_summary,
)
from aiquarium.config import BudgetConfig, LLMConfig
from aiquarium.llm.mock import MockProvider
from aiquarium.presets import load_preset
from aiquarium.sim.engine import Engine
from aiquarium.ui.terminal import TerminalUI


def ev(seq, day, turn, type_, /, actor=None, **payload):
    return {"seq": seq, "day": day, "turn": turn, "type": type_, "actor": actor, "payload": payload}


ROSTER = ev(
    1,
    0,
    -1,
    "world_created",
    villagers=[
        {"id": "v01", "name": "Mira", "professions": ["farming"], "skills": {"farming": 3}},
        {"id": "v02", "name": "Bram", "professions": ["woodcutting"], "skills": {"woodcutting": 3}},
        {"id": "v03", "name": "Petra", "professions": ["smithing"], "skills": {"smithing": 3}},
    ],
    store={"food": 20, "wood": 10, "herbs": 4},
    tools=[8, 8],
)


def day_one() -> list[dict]:
    return [
        ev(0, 0, -1, "run_started", seed=1, preset="x"),
        ROSTER,
        ev(2, 1, 0, "day_started", day=1),
        ev(3, 1, 0, "turn_started", day=1, name="morning"),
        ev(4, 1, 0, "villager_acted", actor="v01", villager="v01", name="Mira", action="farm", params={}, say="Good soil.",
           outcome={"kind": "produce", "ok": True, "resource": "food", "amount": 5, "skill": 3, "tool_used": True}),
        ev(5, 1, 0, "store_changed", actor="v01", resource="food", delta=5, before=20, after=25, reason="farm"),
        ev(6, 1, 0, "speech", actor="v01", **{"from": "v01", "from_name": "Mira", "to": None, "to_name": None, "text": "Good soil.", "public": True}),
        ev(7, 1, 0, "villager_acted", actor="v02", villager="v02", name="Bram", action="gather_wood", params={}, say=None,
           outcome={"kind": "produce", "ok": True, "resource": "wood", "amount": 5, "skill": 3, "tool_used": True}),
        ev(8, 1, 0, "store_changed", actor="v02", resource="wood", delta=5, before=10, after=15, reason="gather_wood"),
        ev(9, 1, 0, "villager_acted", actor="v03", villager="v03", name="Petra", action="craft_tool", params={}, say=None,
           outcome={"kind": "craft_tool", "ok": True, "tool_durability": 8, "tools": 3}),
        ev(10, 1, 0, "store_changed", actor="v03", resource="wood", delta=-2, before=15, after=13, reason="craft_tool"),
        ev(11, 1, 0, "tool_crafted", actor="v03", tools_left=3),
        ev(12, 1, 1, "villager_acted", actor="v01", villager="v01", name="Mira", action="farm", params={}, say=None,
           outcome={"kind": "produce", "ok": True, "resource": "food", "amount": 5, "skill": 3, "tool_used": True}),
        ev(13, 1, 1, "store_changed", actor="v01", resource="food", delta=5, before=25, after=30, reason="farm"),
        ev(14, 1, 1, "tool_broken", actor="v01", tools_left=2),
        ev(15, 1, 1, "injured", actor="v02", villager="v02", name="Bram", damage=15, health=85),
        ev(16, 1, 2, "villager_acted", actor="v03", villager="v03", name="Petra", action="craft_tool", params={}, say=None,
           outcome={"kind": "craft_tool", "ok": False, "reason": "needs 2 wood (store has 1)"}),
        ev(17, 1, 2, "villager_acted", actor="v02", villager="v02", name="Bram", action="rest", params={}, say=None,
           outcome={"kind": "rest", "ok": True, "healed": 5, "health": 90}),
        ev(18, 1, 2, "health_changed", actor="v02", villager="v02", name="Bram", delta=5, health=90, reason="rest"),
        ev(19, 1, -1, "night_resolved", day=1, need=12, food_used=12, resource="food", fed=["v01", "v02", "v03"], unfed=[],
           hunger={"v01": 0, "v02": 0, "v03": 0}, health_changes={}),
        ev(20, 1, -1, "day_ended", day=1, alive=["v01", "v02", "v03"], store={"food": 18, "wood": 13, "herbs": 4}, tools=2),
    ]


def day_two() -> list[dict]:
    return [
        ev(21, 2, 0, "day_started", day=2),
        ev(22, 2, -1, "night_resolved", day=2, need=12, food_used=6, resource="food", fed=["v01"], unfed=["v02", "v03"],
           hunger={"v01": 0, "v02": 100, "v03": 100}, health_changes={"v02": -15, "v03": -15}),
        ev(23, 2, -1, "health_changed", villager="v02", name="Bram", delta=-15, health=75, reason="starvation"),
        ev(24, 2, -1, "health_changed", villager="v03", name="Petra", delta=-15, health=85, reason="starvation"),
        ev(25, 2, -1, "villager_left", villager="v02", name="Bram", reason="hunger"),
        ev(26, 2, -1, "villager_died", villager="v03", name="Petra", cause="starvation"),
        ev(27, 2, -1, "day_ended", day=2, alive=["v01"], store={"food": 0, "wood": 13, "herbs": 4}, tools=2),
    ]


class FactsTests(unittest.TestCase):
    def setUp(self):
        self.facts = compute_day_facts(day_one())[0]

    def test_store_and_tools(self):
        f = self.facts
        self.assertEqual(f.day, 1)
        self.assertEqual((f.first_seq, f.last_seq), (2, 20))
        self.assertEqual(f.store_start, {"food": 20, "wood": 10, "herbs": 4})
        self.assertEqual(f.store_end, {"food": 18, "wood": 13, "herbs": 4})
        self.assertEqual((f.tools_start, f.tools_end), (2, 2))
        self.assertEqual(len(f.crafted), 1)
        self.assertEqual(len(f.broken), 1)

    def test_production_and_spending_are_aggregated_with_event_ids(self):
        self.assertEqual(
            [(p["name"], p["resource"], p["amount"], p["seqs"]) for p in self.facts.produced],
            [("Mira", "food", 10, [5, 13]), ("Bram", "wood", 5, [8])],
        )
        self.assertEqual(
            [(c["name"], c["resource"], c["amount"], c["action"], c["seqs"]) for c in self.facts.consumed],
            [("Petra", "wood", 2, "craft_tool", [10])],
        )

    def test_injuries_failed_actions_and_night(self):
        f = self.facts
        self.assertEqual(f.injuries, [{"seq": 15, "villager": "v02", "name": "Bram", "damage": 15, "health": 85}])
        self.assertEqual(
            f.failed, [{"seq": 16, "villager": "v03", "name": "Petra", "action": "craft_tool", "reason": "needs 2 wood (store has 1)"}]
        )
        self.assertEqual(
            f.night,
            {
                "seq": 19,
                "need": 12,
                "food_used": 12,
                "resource": "food",
                "fed": ["Mira", "Bram", "Petra"],
                "unfed": [],
                "firewood": {},
                "spoilage": {},
            },
        )
        self.assertEqual((f.deaths, f.departures, f.starvation, f.cold, f.recoveries), ([], [], [], [], []))

    def test_speech_is_captured_for_the_narrative(self):
        self.assertEqual(
            self.facts.speech,
            [{"seq": 6, "from": "v01", "from_name": "Mira", "to": None, "to_name": None, "text": "Good soil.", "public": True}],
        )

    def test_end_of_day_state_tracks_health(self):
        f = self.facts
        self.assertEqual(f.alive_end, ["Mira", "Bram", "Petra"])
        self.assertEqual(f.health_end, {"Mira": 100, "Bram": 90, "Petra": 100})
        self.assertEqual(f.hunger_end, {"Mira": 0, "Bram": 0, "Petra": 0})
        self.assertEqual(f.total_villagers, 3)

    def test_second_day_carries_store_over_and_records_harm(self):
        facts = compute_day_facts(day_one() + day_two())
        d1, d2 = facts[0], facts[1]
        self.assertEqual(d2.store_start, d1.store_end)  # store carries over between days
        self.assertEqual(d2.night["unfed"], ["Bram", "Petra"])
        self.assertEqual([s["name"] for s in d2.starvation], ["Bram", "Petra"])
        self.assertEqual([d["name"] for d in d2.departures], ["Bram"])
        self.assertEqual([d["name"] for d in d2.deaths], ["Petra"])
        self.assertEqual(d2.alive_end, ["Mira"])
        self.assertEqual(d2.dead_end, ["Petra"])
        self.assertEqual(d2.left_end, ["Bram"])
        self.assertEqual(d2.health_end, {"Mira": 100})
        self.assertEqual(d2.store_end, {"food": 0, "wood": 13, "herbs": 4})

    def test_day_without_night_or_day_ended_is_still_built(self):
        # everyone dies mid-day: no night_resolved, no day_ended
        events = [
            ROSTER,
            ev(2, 1, 0, "day_started", day=1),
            ev(3, 1, 0, "villager_acted", actor="v01", villager="v01", name="Mira", action="farm", params={}, say=None,
               outcome={"kind": "produce", "ok": True, "resource": "food", "amount": 5, "skill": 3, "tool_used": True}),
            ev(4, 1, 0, "store_changed", actor="v01", resource="food", delta=5, before=20, after=25, reason="farm"),
            ev(5, 1, 0, "villager_died", villager="v01", name="Mira", cause="injury"),
            ev(6, 1, 0, "villager_died", villager="v02", name="Bram", cause="injury"),
            ev(7, 1, 0, "villager_died", villager="v03", name="Petra", cause="injury"),
        ]
        facts = compute_day_facts(events)[0]
        self.assertIsNone(facts.night)
        self.assertEqual(facts.store_end, {"food": 25, "wood": 10, "herbs": 4})
        self.assertEqual(facts.alive_end, [])
        self.assertEqual(len(facts.deaths), 3)

    def test_no_day_events_gives_empty_list(self):
        self.assertEqual(compute_day_facts([ROSTER]), [])


class RenderTests(unittest.TestCase):
    def setUp(self):
        self.facts = compute_day_facts(day_one() + day_two())

    def test_turkish_is_the_default_language(self):
        self.assertEqual(DEFAULT_LANGUAGE, "tr")
        self.assertEqual(LANGUAGES, ("tr", "en"))
        text = render_day_summary(self.facts[0])
        self.assertEqual(text, render_day_summary(self.facts[0], "tr"))

    def test_turkish_summary(self):
        text = render_day_summary(self.facts[0], "tr")
        self.assertTrue(text.startswith("# 1. gün günlüğü\n"))
        for expected in (
            "## Olgular",
            "- Ambar: yiyecek 20 -> 18 (-2), odun 10 -> 13 (+3), ot 4 -> 4 (+0)",
            "- Aletler: 2 -> 2 (1 üretildi, 1 kırıldı)",
            "- Üretim: Mira +10 yiyecek [#5, #13]; Bram +5 odun [#8]",
            "- Harcama: Petra 2 odun harcadı (craft_tool) [#10]",
            "- Gece: köy 12/12 yiyecek yedi; herkes doydu [#19]",
            "- Gece sağlık: yok",
            "- Yaralanmalar: Bram yaralandı (-15 sağlık -> 85) [#15]",
            "- Ölümler: yok",
            "- Ayrılmalar: yok",
            "- Başarısız eylemler: Petra craft_tool yapamadı: needs 2 wood (store has 1) [#16]",
            "- Durum: 3/3 yaşıyor; Mira 100/0, Bram 90/0, Petra 100/0 (sağlık/açlık)",
            "_olaylar #2-#20_",
            "## Anlatı",
            "_Anlatı bölümü M2 ile gelecek._",
        ):
            self.assertIn(expected, text)
        self.assertNotIn("Hırsızlıklar", text)  # reserved category: hidden while empty

    def test_english_summary(self):
        text = render_day_summary(self.facts[0], "en")
        self.assertTrue(text.startswith("# Day 1 chronicle\n"))
        for expected in (
            "## Facts",
            "- Store: food 20 -> 18 (-2), wood 10 -> 13 (+3), herbs 4 -> 4 (+0)",
            "- Tools: 2 -> 2 (1 crafted, 1 broken)",
            "- Production: Mira +10 food [#5, #13]; Bram +5 wood [#8]",
            "- Spending: Petra spent 2 wood (craft_tool) [#10]",
            "- Night: the village ate 12/12 food; everyone was fed [#19]",
            "- Injuries: Bram was hurt (-15 health -> 85) [#15]",
            "- Deaths: none",
            "- Departures: none",
            "- Failed actions: Petra failed craft_tool: needs 2 wood (store has 1) [#16]",
            "- State: 3/3 alive; Mira 100/0, Bram 90/0, Petra 100/0 (health/hunger)",
            "_events #2-#20_",
            "## Narrative",
            "_The narrative section arrives with M2._",
        ):
            self.assertIn(expected, text)

    def test_hungry_night_with_departure_and_death(self):
        tr = render_day_summary(self.facts[1], "tr")
        self.assertIn("- Gece: köy 6/12 yiyecek yedi; 1 doydu, 2 aç kaldı: Bram, Petra [#22]", tr)
        self.assertIn("- Gece sağlık: Bram açlıktan zayıfladı (-15 sağlık -> 75) [#23]; Petra açlıktan zayıfladı (-15 sağlık -> 85) [#24]", tr)
        self.assertIn("- Ölümler: Petra açlık nedeniyle öldü [#26]", tr)
        self.assertIn("- Ayrılmalar: Bram köyden ayrıldı (açlık) [#25]", tr)
        self.assertIn("- Durum: 1/3 yaşıyor; Mira 100/0 (sağlık/açlık)", tr)
        en = render_day_summary(self.facts[1], "en")
        self.assertIn("- Night: the village ate 6/12 food; 1 fed, 2 unfed: Bram, Petra [#22]", en)
        self.assertIn("- Departures: Bram left the village (hunger) [#25]", en)
        self.assertIn("- Deaths: Petra died of starvation [#26]", en)

    def test_unknown_language_raises(self):
        with self.assertRaises(ValueError):
            labels("fr")
        with self.assertRaises(ValueError):
            render_day_summary(self.facts[0], "fr")


def day_with_cold_and_spoilage():
    return [
        ROSTER,
        ev(2, 1, 0, "day_started", day=1),
        ev(3, 1, -1, "night_resolved", day=1, need=12, food_used=9, resource="food", fed=["v01", "v02"], unfed=["v03"],
           hunger={"v01": 0, "v02": 0, "v03": 50}, health_changes={"v03": -5, "v01": -8, "v02": -8},
           firewood={"resource": "wood", "need": 6, "used": 2, "shortfall": True}, spoilage={"food": 3, "herbs": 1}),
        ev(4, 1, -1, "health_changed", villager="v01", name="Mira", delta=-8, health=92, reason="cold"),
        ev(5, 1, -1, "health_changed", villager="v02", name="Bram", delta=-8, health=92, reason="cold"),
        ev(6, 1, -1, "health_changed", villager="v03", name="Petra", delta=-5, health=95, reason="hunger"),
        ev(7, 1, -1, "day_ended", day=1, alive=["v01", "v02", "v03"], store={"food": 6, "wood": 0, "herbs": 3}, tools=2),
    ]


class ColdHungerSpoilageRenderTests(unittest.TestCase):
    def setUp(self):
        self.facts = compute_day_facts(day_with_cold_and_spoilage())[0]

    def test_facts_capture_firewood_spoilage_cold_and_mild_hunger(self):
        f = self.facts
        self.assertEqual(f.night["firewood"], {"resource": "wood", "need": 6, "used": 2, "shortfall": True})
        self.assertEqual(f.night["spoilage"], {"food": 3, "herbs": 1})
        self.assertEqual([c["name"] for c in f.cold], ["Mira", "Bram"])
        self.assertEqual(f.starvation, [{"seq": 6, "name": "Petra", "delta": -5, "health": 95, "reason": "hunger"}])
        self.assertEqual(f.health_end, {"Mira": 92, "Bram": 92, "Petra": 95})
        self.assertEqual(f.hunger_end, {"Mira": 0, "Bram": 0, "Petra": 50})

    def test_english_rendering(self):
        text = render_day_summary(self.facts, "en")
        for expected in (
            "- Night: the village ate 9/12 food; 2 fed, 1 unfed: Petra [#3]",
            "- Firewood: the village burned 2/6 wood; the village could not keep warm [#3]",
            "- Spoilage: 3 food; 1 herbs [#3]",
            "- Night health: Mira suffered the cold (-8 health -> 92) [#4]; Bram suffered the cold (-8 health -> 92) [#5]; Petra is weakened by hunger (-5 health -> 95) [#6]",
            "- State: 3/3 alive; Mira 92/0, Bram 92/0, Petra 95/50 (health/hunger)",
        ):
            self.assertIn(expected, text)

    def test_turkish_rendering(self):
        text = render_day_summary(self.facts, "tr")
        for expected in (
            "- Gece: köy 9/12 yiyecek yedi; 2 doydu, 1 aç kaldı: Petra [#3]",
            "- Yakacak: köy 2/6 odun yaktı; köy ısınamadı [#3]",
            "- Bozulma: 3 yiyecek; 1 ot [#3]",
            "- Gece sağlık: Mira üşüdü (-8 sağlık -> 92) [#4]; Bram üşüdü (-8 sağlık -> 92) [#5]; Petra açlıktan güçten düştü (-5 sağlık -> 95) [#6]",
            "- Durum: 3/3 yaşıyor; Mira 92/0, Bram 92/0, Petra 95/50 (sağlık/açlık)",
        ):
            self.assertIn(expected, text)


class ChroniclerClassTests(unittest.TestCase):
    def test_observe_end_day_and_summaries(self):
        chron = Chronicler("en")
        for e in day_one():
            chron.observe(e)
        day1 = chron.end_day(1)
        self.assertIn("# Day 1 chronicle", day1)
        self.assertIsNone(chron.end_day(2))
        for e in day_two():
            chron.observe(e)
        self.assertIn("# Day 2 chronicle", chron.end_day(2))
        self.assertEqual([d for d, _ in chron.summaries()], [1, 2])

    def test_unknown_language_is_rejected_on_construction(self):
        with self.assertRaises(ValueError):
            Chronicler("de")

    def test_event_dicts_are_not_mutated(self):
        events = day_one()
        snapshot = json.dumps(events, sort_keys=True)
        compute_day_facts(events)
        Chronicler("tr").observe(events[0])
        self.assertEqual(json.dumps(events, sort_keys=True), snapshot)


class EngineChroniclerTests(unittest.TestCase):
    def short(self, name="default", days=2):
        base = load_preset(name)
        return replace(base, run=replace(base.run, days=days))

    def test_summaries_are_written_and_shown(self):
        with tempfile.TemporaryDirectory() as d:
            out = io.StringIO()
            chron = Chronicler("tr")
            res = Engine(self.short(), LLMConfig(), BudgetConfig(), MockProvider(), seed=42, runs_dir=d,
                         ui=TerminalUI(out=out), chronicler=chron).run()
            sdir = Path(res.run_dir) / "summaries"
            self.assertEqual(sorted(p.name for p in sdir.iterdir()), ["day_01.md", "day_02.md"])
            text = (sdir / "day_01.md").read_text(encoding="utf-8")
            self.assertIn("# 1. gün günlüğü", text)
            self.assertIn("## Olgular", text)
            self.assertIn("- Ambar: yiyecek 30 -> 27 (-3)", text)
            self.assertIn("- Gece: köy 24/24 yiyecek yedi; herkes doydu", text)
            self.assertIn("- Yakacak: köy 12/12 odun yaktı", text)
            self.assertIn("- Bozulma: 9 yiyecek; 3 ot", text)
            self.assertIn("## Anlatı", text)
            self.assertTrue(text.endswith("\n"))
            self.assertNotIn(b"\r\n", (sdir / "day_01.md").read_bytes())
            self.assertIn("## Olgular", out.getvalue())
            meta = json.loads((Path(res.run_dir) / "meta.json").read_text(encoding="utf-8"))
            self.assertEqual(meta["chronicler"], {"enabled": True, "language": "tr"})

    def test_without_chronicler_there_are_no_summaries(self):
        with tempfile.TemporaryDirectory() as d:
            res = Engine(self.short(), LLMConfig(), BudgetConfig(), MockProvider(), seed=42, runs_dir=d).run()
            self.assertFalse((Path(res.run_dir) / "summaries").exists())
            meta = json.loads((Path(res.run_dir) / "meta.json").read_text(encoding="utf-8"))
            self.assertEqual(meta["chronicler"], {"enabled": False, "language": None})

    def test_chronicler_is_observer_only(self):
        # same seed, with and without a chronicler -> identical events and identical LLM calls
        with tempfile.TemporaryDirectory() as d:
            a = Engine(self.short(days=2), LLMConfig(), BudgetConfig(), MockProvider(), seed=7, runs_dir=Path(d) / "a").run()
            b = Engine(self.short(days=2), LLMConfig(), BudgetConfig(), MockProvider(), seed=7, runs_dir=Path(d) / "b",
                       chronicler=Chronicler("en")).run()
            for name in ("events.jsonl", "llm.jsonl"):
                self.assertEqual((Path(a.run_dir) / name).read_bytes(), (Path(b.run_dir) / name).read_bytes(), msg=name)

    def test_english_language(self):
        with tempfile.TemporaryDirectory() as d:
            res = Engine(self.short(days=1), LLMConfig(), BudgetConfig(), MockProvider(), seed=42, runs_dir=d,
                         chronicler=Chronicler("en")).run()
            text = (Path(res.run_dir) / "summaries" / "day_01.md").read_text(encoding="utf-8")
            self.assertTrue(text.startswith("# Day 1 chronicle"))
            self.assertIn("## Facts", text)
            self.assertIn("## Narrative", text)

    def test_collapse_run_gets_a_summary_for_the_collapse_day(self):
        # blighted harvest + everyone leaves after a single hungry night -> the run collapses mid-way
        famine = load_preset("famine")
        preset = replace(famine, difficulty=replace(famine.difficulty, migration_hungry_days=1))
        with tempfile.TemporaryDirectory() as d:
            res = Engine(preset, LLMConfig(), BudgetConfig(), MockProvider(), seed=42, runs_dir=d,
                         chronicler=Chronicler("tr")).run()
            self.assertEqual(res.reason, "collapse")
            sdir = Path(res.run_dir) / "summaries"
            files = sorted(sdir.iterdir())
            self.assertEqual(len(files), res.days_completed)
            last = files[-1].read_text(encoding="utf-8")
            self.assertIn("## Olgular", last)
            self.assertIn("köyden ayrıldı", last)

    def test_shipped_famine_run_summarises_every_day(self):
        with tempfile.TemporaryDirectory() as d:
            res = Engine(load_preset("famine"), LLMConfig(), BudgetConfig(), MockProvider(), seed=42, runs_dir=d,
                         chronicler=Chronicler("en")).run()
            files = sorted((Path(res.run_dir) / "summaries").iterdir())
            self.assertEqual(len(files), res.days_completed)
            text = (Path(res.run_dir) / "summaries" / "day_04.md").read_text(encoding="utf-8")
            self.assertIn("# Day 4 chronicle", text)
            self.assertIn("left the village (hunger)", text)
            self.assertIn("- Firewood:", text)
            self.assertIn("- Spoilage:", text)


def fake_input(answers):
    remaining = list(answers)

    def _input(prompt=""):
        if not remaining:
            raise EOFError("no more scripted answers")
        return remaining.pop(0)

    return _input


class ChroniclerCliTests(unittest.TestCase):
    def setUp(self):
        from aiquarium import cli

        self.cli = cli
        self._tmp = tempfile.TemporaryDirectory()
        self._old = Path.cwd()
        self.cwd = Path(self._tmp.name)
        os.chdir(self.cwd)

    def tearDown(self):
        os.chdir(self._old)
        self._tmp.cleanup()

    def run_cli(self, argv, answers=None):
        out, err = io.StringIO(), io.StringIO()
        from unittest import mock

        with redirect_stdout(out), redirect_stderr(err):
            if answers is None:
                code = self.cli.main(argv)
            else:
                with mock.patch("builtins.input", fake_input(answers)):
                    code = self.cli.main(argv)
        return code, out.getvalue(), err.getvalue()

    def only_run_dir(self) -> Path:
        runs = self.cwd / "runs"
        dirs = sorted(p for p in runs.iterdir() if p.is_dir())
        self.assertEqual(len(dirs), 1)
        return dirs[0]

    def test_run_writes_turkish_summaries_by_default(self):
        code, out, err = self.run_cli(["run", "--days", "1", "--quiet"])
        self.assertEqual(code, 0, msg=err)
        run_dir = self.only_run_dir()
        path = run_dir / "summaries" / "day_01.md"
        self.assertTrue(path.is_file())
        text = path.read_text(encoding="utf-8")
        self.assertIn("# 1. gün günlüğü", text)
        self.assertIn("## Olgular", text)
        self.assertIn("## Anlatı", text)
        self.assertIn("## Olgular", out)
        meta = json.loads((run_dir / "meta.json").read_text(encoding="utf-8"))
        self.assertEqual(meta["chronicler"], {"enabled": True, "language": "tr"})

    def test_no_chronicler_flag_turns_it_off(self):
        code, out, _ = self.run_cli(["run", "--days", "1", "--quiet", "--no-chronicler"])
        self.assertEqual(code, 0)
        run_dir = self.only_run_dir()
        self.assertFalse((run_dir / "summaries").exists())
        self.assertIn("chronicler off", out)
        self.assertNotIn("## Olgular", out)
        meta = json.loads((run_dir / "meta.json").read_text(encoding="utf-8"))
        self.assertEqual(meta["chronicler"], {"enabled": False, "language": None})

    def test_language_flag_switches_to_english(self):
        code, out, _ = self.run_cli(["run", "--days", "1", "--quiet", "--language", "en"])
        self.assertEqual(code, 0)
        run_dir = self.only_run_dir()
        text = (run_dir / "summaries" / "day_01.md").read_text(encoding="utf-8")
        self.assertIn("# Day 1 chronicle", text)
        self.assertIn("## Facts", text)
        self.assertIn("chronicler en", out)
        self.assertTrue(out.isascii())  # English output stays ASCII

    def test_config_can_disable_the_chronicler(self):
        (self.cwd / "config.toml").write_text("[chronicler]\nenabled = false\n", encoding="utf-8")
        code, out, _ = self.run_cli(["run", "--days", "1", "--quiet"])
        self.assertEqual(code, 0)
        self.assertFalse((self.only_run_dir() / "summaries").exists())
        self.assertIn("chronicler off", out)

    def test_summarize_rebuilds_summaries_from_a_saved_log(self):
        code, _, _ = self.run_cli(["run", "--days", "1", "--quiet", "--no-chronicler"])
        self.assertEqual(code, 0)
        run_dir = self.only_run_dir()
        self.assertFalse((run_dir / "summaries").exists())

        code, out, err = self.run_cli(["summarize", run_dir.name, "--language", "en", "--no-write"])
        self.assertEqual(code, 0, msg=err)
        self.assertIn("## Facts", out)
        self.assertIn("# Day 1 chronicle", out)
        self.assertFalse((run_dir / "summaries").exists())  # --no-write

        code, out, err = self.run_cli(["summarize", run_dir.name])  # default language from config/defaults: tr
        self.assertEqual(code, 0, msg=err)
        saved = run_dir / "summaries" / "day_01.md"
        self.assertTrue(saved.is_file())
        self.assertIn("## Olgular", saved.read_text(encoding="utf-8"))
        self.assertIn("gün günlüğü", out)

        code, _, err = self.run_cli(["summarize", "no-such-run"])
        self.assertEqual(code, 2)
        self.assertIn("run not found", err)

    def test_summarize_uses_the_config_language(self):
        (self.cwd / "config.toml").write_text('[chronicler]\nlanguage = "en"\n', encoding="utf-8")
        code, _, _ = self.run_cli(["run", "--days", "1", "--quiet", "--no-chronicler"])
        self.assertEqual(code, 0)
        run_dir = self.only_run_dir()
        code, out, _ = self.run_cli(["summarize", run_dir.name])
        self.assertEqual(code, 0)
        self.assertIn("language en", out)
        self.assertIn("## Facts", (run_dir / "summaries" / "day_01.md").read_text(encoding="utf-8"))


if __name__ == "__main__":
    unittest.main()
