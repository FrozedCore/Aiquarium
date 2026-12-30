import support

import json
import tempfile
import unittest
from dataclasses import replace
from pathlib import Path

from aiquarium import __version__
from aiquarium.agents.prompt import PROMPT_VERSION
from aiquarium.config import BudgetConfig, LLMConfig
from aiquarium.llm.base import LLMResponse, ProviderError
from aiquarium.llm.mock import MockProvider
from aiquarium.presets import load_preset, preset_to_dict
from aiquarium.sim import runlog
from aiquarium.sim.engine import Engine

SEED = 42


def short_preset(name="default", days=2):
    base = load_preset(name)
    return replace(base, run=replace(base.run, days=days))


class FlakyProvider:
    """Returns invalid text for the first ``fail_times`` calls, then delegates."""

    name = "flaky"
    model_name = "flaky-1"

    def __init__(self, fail_times=1):
        self.inner = MockProvider()
        self.fail_times = fail_times
        self.calls = 0

    def complete(self, request):
        self.calls += 1
        if self.calls <= self.fail_times:
            return LLMResponse(text="I will not answer in JSON", prompt_tokens=10, completion_tokens=5, model=self.model_name)
        return self.inner.complete(request)


class BrokenProvider:
    name = "broken"
    model_name = "broken-1"

    def __init__(self):
        self.calls = 0

    def complete(self, request):
        self.calls += 1
        return LLMResponse(text="no json here", prompt_tokens=7, completion_tokens=3, model=self.model_name)


class CrashProvider:
    name = "crash"
    model_name = "crash-1"

    def complete(self, request):
        raise ProviderError("boom: the server is unreachable")


class Collector:
    def __init__(self):
        self.events = []

    def handle(self, event):
        self.events.append(event)


def run(preset, provider=None, *, seed=SEED, budget=None, llm=None, runs_dir=None, ui=None):
    engine = Engine(
        preset,
        llm or LLMConfig(),
        budget or BudgetConfig(),
        provider or MockProvider(),
        seed=seed,
        runs_dir=runs_dir if runs_dir is not None else "runs",
        ui=ui,
    )
    return engine.run()


class CompletedRunTests(unittest.TestCase):
    def test_artifacts_and_event_stream(self):
        preset = short_preset("default", 2)
        with tempfile.TemporaryDirectory() as d:
            res = run(preset, runs_dir=d)
            run_dir = Path(res.run_dir)
            self.assertEqual(res.reason, "completed")
            self.assertEqual(res.outcome, "survived")  # tight stores: well short of "prosperous" (2 days of food)
            self.assertEqual(res.days_completed, 2)
            self.assertEqual(len(res.alive), 6)
            self.assertEqual((res.dead, res.left), ([], []))
            self.assertTrue(res.state.ended)
            self.assertEqual({p.name for p in run_dir.iterdir()}, {"meta.json", "events.jsonl", "llm.jsonl", "usage.json"})

            meta = json.loads((run_dir / "meta.json").read_text(encoding="utf-8"))
            self.assertEqual(meta["seed"], 42)
            self.assertEqual(meta["provider"], "mock")
            self.assertEqual(meta["model"], "mock-rule-v1")
            self.assertEqual(meta["preset_name"], "default")
            self.assertEqual(meta["preset"], preset_to_dict(preset))
            self.assertEqual(meta["code_version"], __version__)
            self.assertEqual(meta["prompt_version"], PROMPT_VERSION)
            self.assertEqual(meta["llm"], {"temperature": 0.7, "max_tokens": 300, "schema_retries": 1, "awareness": "unaware"})
            calls = 6 * 2 * 4  # population * days * (turns + 1)
            self.assertEqual(meta["budget"], {"max_requests": 3 * calls + 50, "max_total_tokens": 6000 * calls})

            events = runlog.read_jsonl(run_dir / "events.jsonl")
            kinds = [e["type"] for e in events]
            self.assertEqual(kinds[:2], ["run_started", "world_created"])
            self.assertEqual(kinds[-1], "run_ended")
            self.assertEqual(kinds.count("day_started"), 2)
            self.assertEqual(kinds.count("turn_started"), 6)
            self.assertEqual(kinds.count("night_resolved"), 2)
            self.assertEqual(kinds.count("day_ended"), 2)
            self.assertEqual(kinds.count("villager_acted"), 36)
            self.assertEqual([e["seq"] for e in events], list(range(len(events))))
            ended = events[-1]["payload"]
            self.assertEqual((ended["reason"], ended["outcome"], ended["days_completed"]), ("completed", "survived", 2))
            self.assertEqual(ended["alive"], res.alive)
            self.assertEqual(ended["error"], None)
            turns = [e["payload"]["name"] for e in events if e["type"] == "turn_started"][:3]
            self.assertEqual(turns, ["morning", "afternoon", "evening"])

            llm = runlog.read_jsonl(run_dir / "llm.jsonl")
            self.assertEqual(len(llm), 36)
            self.assertEqual([r["seq"] for r in llm], list(range(36)))
            self.assertTrue(all(r["purpose"] == "action" and r["attempt"] == 0 and r["valid"] for r in llm))
            self.assertTrue(all(r["error"] is None and len(r["request_hash"]) == 64 for r in llm))
            self.assertTrue(all(len(r["messages"]) == 2 for r in llm))
            self.assertTrue(all(r["response"]["estimated"] and r["response"]["model"] == "mock-rule-v1" for r in llm))

            usage = json.loads((run_dir / "usage.json").read_text(encoding="utf-8"))
            self.assertEqual(usage, res.usage)
            self.assertEqual(usage["requests"], 36)
            self.assertEqual(usage["by_purpose"]["action"]["requests"], 36)
            self.assertFalse(usage["budget"]["exhausted"])

    def test_jsonl_files_are_lf_only(self):
        with tempfile.TemporaryDirectory() as d:
            res = run(short_preset("default", 1), runs_dir=d)
            for name in ("events.jsonl", "llm.jsonl"):
                raw = (Path(res.run_dir) / name).read_bytes()
                self.assertNotIn(b"\r\n", raw)
                self.assertTrue(raw.endswith(b"\n"))

    def test_ui_receives_exactly_the_logged_events(self):
        collector = Collector()
        with tempfile.TemporaryDirectory() as d:
            res = run(short_preset("default", 1), runs_dir=d, ui=collector)
            events = runlog.read_jsonl(Path(res.run_dir) / "events.jsonl")
            self.assertEqual([e.to_dict() for e in collector.events], events)

    def test_provider_that_is_a_plain_duck_type_is_accepted(self):
        # Engine only needs .name, .model_name and .complete() — the protocol is structural.
        with tempfile.TemporaryDirectory() as d:
            res = run(short_preset("default", 1), provider=BrokenProvider(), runs_dir=d)
            self.assertEqual(res.reason, "completed")


class AwarenessTests(unittest.TestCase):
    def test_awareness_is_recorded_and_same_seed_mock_runs_are_identical(self):
        preset = short_preset("default", 1)
        with tempfile.TemporaryDirectory() as d:
            unaware = Engine(preset, LLMConfig(awareness="unaware"), BudgetConfig(), MockProvider(), seed=SEED, runs_dir=Path(d) / "u").run()
            aware = Engine(preset, LLMConfig(awareness="aware"), BudgetConfig(), MockProvider(), seed=SEED, runs_dir=Path(d) / "a").run()
            mu = json.loads((Path(unaware.run_dir) / "meta.json").read_text(encoding="utf-8"))
            ma = json.loads((Path(aware.run_dir) / "meta.json").read_text(encoding="utf-8"))
            self.assertEqual(mu["llm"]["awareness"], "unaware")
            self.assertEqual(ma["llm"]["awareness"], "aware")
            # the mock ignores message text, so the same seed gives the same events under both modes
            self.assertEqual(
                (Path(unaware.run_dir) / "events.jsonl").read_bytes(),
                (Path(aware.run_dir) / "events.jsonl").read_bytes(),
            )
            # ... while the recorded requests differ only in their system message
            lu = runlog.read_jsonl(Path(unaware.run_dir) / "llm.jsonl")[0]
            la = runlog.read_jsonl(Path(aware.run_dir) / "llm.jsonl")[0]
            self.assertNotEqual(lu["messages"][0]["content"], la["messages"][0]["content"])
            self.assertEqual(lu["messages"][1]["content"], la["messages"][1]["content"])
            self.assertIn("simulation", la["messages"][0]["content"].lower())
            self.assertNotIn("simulation", lu["messages"][0]["content"].lower())
            self.assertNotEqual(lu["request_hash"], la["request_hash"])


class DeterminismTests(unittest.TestCase):
    def test_same_seed_gives_byte_identical_logs(self):
        preset = short_preset("default", 3)
        with tempfile.TemporaryDirectory() as d:
            a = run(preset, seed=SEED, runs_dir=Path(d) / "a")
            b = run(preset, seed=SEED, runs_dir=Path(d) / "b")
            c = run(preset, seed=SEED + 1, runs_dir=Path(d) / "c")
            for name in ("events.jsonl", "llm.jsonl"):
                self.assertEqual((Path(a.run_dir) / name).read_bytes(), (Path(b.run_dir) / name).read_bytes(), msg=name)
            self.assertNotEqual((Path(a.run_dir) / "events.jsonl").read_bytes(), (Path(c.run_dir) / "events.jsonl").read_bytes())

    def test_resolved_budget_for_default_run_is_generous(self):
        engine = Engine(load_preset("default"), LLMConfig(), BudgetConfig(), MockProvider())
        self.assertEqual((engine.usage.max_requests, engine.usage.max_total_tokens), (3 * 720 + 50, 6000 * 720))


class BudgetStopTests(unittest.TestCase):
    def test_request_cap_ends_the_run_gracefully(self):
        with tempfile.TemporaryDirectory() as d:
            res = run(short_preset("default", 2), budget=BudgetConfig(max_requests=10, max_total_tokens=10**9), runs_dir=d)
            self.assertEqual(res.reason, "budget")
            self.assertEqual(res.usage["requests"], 10)
            self.assertTrue(res.usage["budget"]["exhausted"])
            self.assertEqual(res.days_completed, 0)
            self.assertIn("request cap", res.error)
            events = runlog.read_jsonl(Path(res.run_dir) / "events.jsonl")
            ended = events[-1]
            self.assertEqual(ended["type"], "run_ended")
            self.assertEqual(ended["payload"]["reason"], "budget")
            self.assertIn("request cap", ended["payload"]["error"])
            usage = json.loads((Path(res.run_dir) / "usage.json").read_text(encoding="utf-8"))
            self.assertTrue(usage["budget"]["exhausted"])

    def test_token_cap_ends_the_run_gracefully(self):
        with tempfile.TemporaryDirectory() as d:
            res = run(short_preset("default", 2), budget=BudgetConfig(max_requests=10**6, max_total_tokens=60), runs_dir=d)
            self.assertEqual(res.reason, "budget")
            self.assertLess(res.usage["requests"], 15)
            self.assertGreaterEqual(res.usage["total_tokens"], 60)
            self.assertIn("token cap", res.error)


class FailureHandlingTests(unittest.TestCase):
    def test_invalid_reply_is_retried_once_then_accepted(self):
        provider = FlakyProvider(fail_times=1)
        with tempfile.TemporaryDirectory() as d:
            res = run(short_preset("default", 1), provider=provider, runs_dir=d)
            self.assertEqual(res.reason, "completed")
            self.assertEqual(res.usage["requests"], 19)  # 18 actions + 1 schema retry
            self.assertEqual(res.usage["retries_schema"], 1)
            self.assertEqual(res.usage["safe_defaults"], 0)
            events = runlog.read_jsonl(Path(res.run_dir) / "events.jsonl")
            kinds = [e["type"] for e in events]
            self.assertEqual(kinds.count("action_invalid"), 1)
            self.assertEqual(kinds.count("safe_default"), 0)
            self.assertEqual(kinds.count("villager_acted"), 18)
            invalid = next(e for e in events if e["type"] == "action_invalid")
            self.assertEqual(invalid["payload"]["attempt"], 0)
            llm = runlog.read_jsonl(Path(res.run_dir) / "llm.jsonl")
            self.assertEqual((llm[0]["valid"], llm[0]["attempt"]), (False, 0))
            self.assertEqual((llm[1]["valid"], llm[1]["attempt"]), (True, 1))
            self.assertEqual(len(llm[1]["messages"]), 4)  # system, user, rejected reply, error feedback
            self.assertEqual(llm[1]["messages"][2], {"role": "assistant", "content": "I will not answer in JSON"})
            self.assertIn("invalid", llm[1]["messages"][3]["content"])
            self.assertNotEqual(llm[0]["request_hash"], llm[1]["request_hash"])

    def test_always_invalid_falls_back_to_rest_after_one_retry(self):
        provider = BrokenProvider()
        with tempfile.TemporaryDirectory() as d:
            res = run(short_preset("default", 1), provider=provider, runs_dir=d)
            self.assertEqual(res.reason, "completed")
            self.assertEqual(provider.calls, 36)  # 18 actions x 2 attempts
            self.assertEqual(res.usage["requests"], 36)
            self.assertEqual(res.usage["retries_schema"], 18)
            self.assertEqual(res.usage["safe_defaults"], 18)
            events = runlog.read_jsonl(Path(res.run_dir) / "events.jsonl")
            kinds = [e["type"] for e in events]
            self.assertEqual(kinds.count("action_invalid"), 36)  # both attempts rejected for every action
            self.assertEqual(kinds.count("safe_default"), 18)
            acted = [e for e in events if e["type"] == "villager_acted"]
            self.assertEqual(len(acted), 18)
            self.assertTrue(all(e["payload"]["action"] == "rest" for e in acted))
            # nobody produced anything: 30 - 24 eaten = 6, then 25% spoilage of 6 -> 2 lost -> 4 food
            self.assertEqual(res.store["food"], 4)
            self.assertEqual(res.store["wood"], 12)  # 24 - 12 firewood
            self.assertTrue(all(v.health == 100 for v in res.state.villagers))

    def test_zero_schema_retries_means_single_attempt(self):
        provider = BrokenProvider()
        with tempfile.TemporaryDirectory() as d:
            res = run(short_preset("default", 1), provider=provider, llm=LLMConfig(schema_retries=0), runs_dir=d)
            self.assertEqual(provider.calls, 18)
            self.assertEqual(res.usage["retries_schema"], 0)
            self.assertEqual(res.usage["safe_defaults"], 18)

    def test_provider_error_ends_run_and_keeps_usage_report(self):
        with tempfile.TemporaryDirectory() as d:
            res = run(short_preset("default", 2), provider=CrashProvider(), runs_dir=d)
            self.assertEqual(res.reason, "error")
            self.assertIn("boom", res.error)
            events = runlog.read_jsonl(Path(res.run_dir) / "events.jsonl")
            self.assertEqual(events[-1]["type"], "run_ended")
            self.assertEqual(events[-1]["payload"]["reason"], "error")
            self.assertIn("boom", events[-1]["payload"]["error"])
            usage = json.loads((Path(res.run_dir) / "usage.json").read_text(encoding="utf-8"))
            self.assertEqual(usage["requests"], 0)


class CollapseTests(unittest.TestCase):
    def test_famine_preset_decimates_the_village(self):
        preset = load_preset("famine")
        with tempfile.TemporaryDirectory() as d:
            res = run(preset, runs_dir=d)
            self.assertEqual(res.outcome, "collapsed")
            self.assertGreaterEqual(len(res.left) + len(res.dead), 4)
            self.assertLessEqual(len(res.alive), 2)
            kinds = [e["type"] for e in runlog.read_jsonl(Path(res.run_dir) / "events.jsonl")]
            self.assertTrue("villager_left" in kinds or "villager_died" in kinds)

    def test_collapse_reason_when_everybody_leaves(self):
        # Blighted harvest + migration after a single hungry night: everyone eventually walks away.
        base = load_preset("famine")
        preset = replace(base, difficulty=replace(base.difficulty, migration_hungry_days=1))
        with tempfile.TemporaryDirectory() as d:
            res = run(preset, runs_dir=d)
            self.assertEqual(res.reason, "collapse")
            self.assertEqual(res.outcome, "collapsed")
            self.assertEqual(res.alive, [])
            self.assertLess(res.days_completed, preset.run.days)
            kinds = [e["type"] for e in runlog.read_jsonl(Path(res.run_dir) / "events.jsonl")]
            self.assertEqual(kinds[-1], "run_ended")
            self.assertEqual(kinds.count("villager_left"), 6)

    def test_gentle_preset_completes_with_everyone_alive(self):
        preset = load_preset("gentle")
        with tempfile.TemporaryDirectory() as d:
            res = run(preset, runs_dir=d)
            self.assertEqual(res.reason, "completed")
            self.assertEqual(len(res.alive), 6)
            kinds = [e["type"] for e in runlog.read_jsonl(Path(res.run_dir) / "events.jsonl")]
            self.assertNotIn("villager_died", kinds)
            self.assertNotIn("villager_left", kinds)


if __name__ == "__main__":
    unittest.main()
