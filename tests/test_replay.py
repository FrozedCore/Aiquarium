import support

import json
import tempfile
import unittest
from dataclasses import replace
from pathlib import Path

from aiquarium.config import BudgetConfig, LLMConfig
from aiquarium.llm.base import LLMRequest, LLMMessage, LLMResponse
from aiquarium.llm.mock import MockProvider
from aiquarium.llm.replay import ReplayMismatch, ReplayProvider, request_hash
from aiquarium.presets import load_preset
from aiquarium.sim import runlog
from aiquarium.sim.engine import Engine
from aiquarium.sim.replay import replay_run

SEED = 42


def short_preset(name="default", days=3):
    base = load_preset(name)
    return replace(base, run=replace(base.run, days=days))


def record(preset=None, provider=None, *, seed=SEED, budget=None, runs_dir="runs"):
    preset = preset or short_preset("default", 3)
    engine = Engine(
        preset,
        LLMConfig(),
        budget or BudgetConfig(),
        provider or MockProvider(),
        seed=seed,
        runs_dir=runs_dir,
    )
    return engine.run()


def rewrite_llm(run_dir, mutate):
    path = Path(run_dir) / "llm.jsonl"
    records = runlog.read_jsonl(path)
    mutate(records)
    with open(path, "w", encoding="utf-8", newline="\n") as fh:
        for r in records:
            fh.write(json.dumps(r, ensure_ascii=False, separators=(",", ":")) + "\n")


class ReplayProviderUnitTests(unittest.TestCase):
    def make_request(self, text="hello", max_tokens=300, temperature=0.7):
        return LLMRequest(messages=[LLMMessage("user", text)], max_tokens=max_tokens, temperature=temperature, purpose="action", villager_id="v01")

    def test_request_hash_is_stable_and_sensitive(self):
        r = self.make_request()
        self.assertEqual(request_hash(r), request_hash(self.make_request()))
        self.assertNotEqual(request_hash(r), request_hash(self.make_request(text="hello!")))
        self.assertNotEqual(request_hash(r), request_hash(self.make_request(max_tokens=301)))
        self.assertNotEqual(request_hash(r), request_hash(self.make_request(temperature=0.8)))
        self.assertEqual(len(request_hash(r)), 64)

    def test_request_hash_ignores_meta_and_purpose(self):
        r = self.make_request()
        r2 = LLMRequest(messages=list(r.messages), max_tokens=r.max_tokens, temperature=r.temperature, purpose="other", villager_id=None, meta={"x": 1})
        self.assertEqual(request_hash(r), request_hash(r2))

    def test_serves_recorded_response_and_counts_remaining(self):
        req = self.make_request()
        records = [
            {
                "request_hash": request_hash(req),
                "response": {"text": '{"action": "rest"}', "prompt_tokens": 3, "completion_tokens": 2, "model": "m", "finish_reason": "stop", "latency_ms": 5, "estimated": False},
            }
        ]
        provider = ReplayProvider(records, model_name="m")
        self.assertEqual(provider.remaining, 1)
        resp = provider.complete(req)
        self.assertEqual(resp, LLMResponse(text='{"action": "rest"}', prompt_tokens=3, completion_tokens=2, model="m", finish_reason="stop", latency_ms=5, estimated=False))
        self.assertEqual(provider.remaining, 0)
        with self.assertRaises(ReplayMismatch):
            provider.complete(req)  # ran out

    def test_mismatching_request_raises_without_consuming(self):
        req = self.make_request()
        records = [{"request_hash": "0" * 64, "response": {"text": "x"}}]
        provider = ReplayProvider(records)
        with self.assertRaises(ReplayMismatch):
            provider.complete(req)
        self.assertEqual(provider.remaining, 1)

    def test_live_request_that_differs_from_a_real_recording_raises(self):
        with tempfile.TemporaryDirectory() as d:
            res = record(preset=short_preset("default", 1), runs_dir=d)
            records = runlog.read_jsonl(Path(res.run_dir) / "llm.jsonl")
            provider = ReplayProvider(records)
            first = records[0]
            changed = LLMRequest(
                messages=[LLMMessage(m["role"], m["content"] + " changed") for m in first["messages"]],
                max_tokens=first["max_tokens"],
                temperature=first["temperature"],
                purpose="action",
            )
            with self.assertRaises(ReplayMismatch) as ctx:
                provider.complete(changed)
            self.assertIn("differs from the recording", str(ctx.exception))
            self.assertEqual(provider.remaining, len(records))

    def test_inconsistent_recording_is_rejected_at_load(self):
        req = self.make_request()
        record = {
            "request_hash": request_hash(req),
            "messages": [{"role": "user", "content": "tampered"}],
            "max_tokens": 300,
            "temperature": 0.7,
            "response": {"text": "x"},
        }
        with self.assertRaises(ReplayMismatch) as ctx:
            ReplayProvider([record])
        self.assertIn("inconsistent", str(ctx.exception))
        with self.assertRaises(ReplayMismatch):
            ReplayProvider([{"response": {"text": "x"}}])  # no request_hash at all


class ReplayRunTests(unittest.TestCase):
    def test_replay_reproduces_events_without_new_artifacts(self):
        with tempfile.TemporaryDirectory() as d:
            res = record(runs_dir=d)
            recorded = runlog.read_jsonl(Path(res.run_dir) / "events.jsonl")
            rr = replay_run(res.run_dir)
            self.assertTrue(rr.ok, msg=rr.message)
            self.assertIn("REPLAY OK", rr.message)
            self.assertEqual(rr.events_checked, len(recorded))
            self.assertEqual(rr.result.reason, "completed")
            # everything in the usage report matches except the provider label ("replay" vs "mock")
            strip = lambda u: {k: v for k, v in u.items() if k != "provider"}
            self.assertEqual(strip(rr.result.usage), strip(res.usage))
            self.assertEqual([p.name for p in Path(d).iterdir()], [Path(res.run_dir).name])  # nothing new written

    def test_replay_with_ui_handler_gets_events(self):
        class Collector:
            def __init__(self):
                self.events = []

            def handle(self, ev):
                self.events.append(ev.to_dict())

        with tempfile.TemporaryDirectory() as d:
            res = record(runs_dir=d)
            collector = Collector()
            rr = replay_run(res.run_dir, ui=collector)
            self.assertTrue(rr.ok, msg=rr.message)
            self.assertEqual(collector.events, runlog.read_jsonl(Path(res.run_dir) / "events.jsonl"))

    def test_replay_of_budget_stopped_run(self):
        with tempfile.TemporaryDirectory() as d:
            res = record(budget=BudgetConfig(max_requests=10, max_total_tokens=10**9), runs_dir=d)
            self.assertEqual(res.reason, "budget")
            rr = replay_run(res.run_dir)
            self.assertTrue(rr.ok, msg=rr.message)
            self.assertEqual(rr.result.reason, "budget")

    def test_replay_of_run_with_schema_retry(self):
        class FlakyOnce:
            name = "flaky"
            model_name = "flaky-1"

            def __init__(self):
                self.inner = MockProvider()
                self.calls = 0

            def complete(self, request):
                self.calls += 1
                if self.calls == 1:
                    return LLMResponse(text="not json", prompt_tokens=5, completion_tokens=2, model="flaky-1")
                return self.inner.complete(request)

        with tempfile.TemporaryDirectory() as d:
            res = record(preset=short_preset("default", 1), provider=FlakyOnce(), runs_dir=d)
            self.assertEqual(res.usage["retries_schema"], 1)
            rr = replay_run(res.run_dir)
            self.assertTrue(rr.ok, msg=rr.message)

    def test_tampered_response_is_detected(self):
        with tempfile.TemporaryDirectory() as d:
            res = record(runs_dir=d)
            rewrite_llm(res.run_dir, lambda recs: recs[0]["response"].__setitem__("text", '{"action": "idle"}'))
            rr = replay_run(res.run_dir)
            self.assertFalse(rr.ok)
            self.assertIn("MISMATCH", rr.message)

    def test_tampered_request_is_detected_by_hash(self):
        with tempfile.TemporaryDirectory() as d:
            res = record(runs_dir=d)
            rewrite_llm(res.run_dir, lambda recs: recs[0]["messages"][0].__setitem__("content", "tampered system prompt"))
            rr = replay_run(res.run_dir)
            self.assertFalse(rr.ok)
            self.assertIn("MISMATCH", rr.message)
            self.assertIn("inconsistent", rr.message)

    def test_truncated_llm_log_is_detected(self):
        with tempfile.TemporaryDirectory() as d:
            res = record(runs_dir=d)
            rewrite_llm(res.run_dir, lambda recs: recs.__delitem__(slice(-3, None)))
            rr = replay_run(res.run_dir)
            self.assertFalse(rr.ok)
            self.assertIn("ran out of recorded responses", rr.message)

    def test_extra_recorded_response_is_detected(self):
        with tempfile.TemporaryDirectory() as d:
            res = record(runs_dir=d)
            rewrite_llm(res.run_dir, lambda recs: recs.append(recs[-1]))
            rr = replay_run(res.run_dir)
            self.assertFalse(rr.ok)
            self.assertIn("never requested", rr.message)

    def test_recorded_preset_is_used_not_the_preset_file(self):
        # Change nothing on disk except a copy of meta.json's preset: replay must follow meta.json.
        with tempfile.TemporaryDirectory() as d:
            res = record(runs_dir=d)
            meta_path = Path(res.run_dir) / "meta.json"
            meta = json.loads(meta_path.read_text(encoding="utf-8"))
            meta["preset"]["run"]["days"] = 1  # replay would stop after day 1 -> recorded has 3 days
            meta_path.write_text(json.dumps(meta), encoding="utf-8")
            rr = replay_run(res.run_dir)
            self.assertFalse(rr.ok)

    def test_replay_of_aware_run_uses_the_recorded_awareness(self):
        with tempfile.TemporaryDirectory() as d:
            preset = short_preset("default", 1)
            res = Engine(preset, LLMConfig(awareness="aware"), BudgetConfig(), MockProvider(), seed=SEED, runs_dir=d).run()
            meta = json.loads((Path(res.run_dir) / "meta.json").read_text(encoding="utf-8"))
            self.assertEqual(meta["llm"]["awareness"], "aware")
            rr = replay_run(res.run_dir)
            self.assertTrue(rr.ok, msg=rr.message)

    def test_changing_recorded_awareness_breaks_the_replay_hashes(self):
        with tempfile.TemporaryDirectory() as d:
            res = record(preset=short_preset("default", 1), runs_dir=d)
            meta_path = Path(res.run_dir) / "meta.json"
            meta = json.loads(meta_path.read_text(encoding="utf-8"))
            meta["llm"]["awareness"] = "aware"  # the recording was made with "unaware"
            meta_path.write_text(json.dumps(meta), encoding="utf-8")
            rr = replay_run(res.run_dir)
            self.assertFalse(rr.ok)
            self.assertIn("differs from the recording", rr.message)

    def test_replay_of_famine_run_with_departures(self):
        with tempfile.TemporaryDirectory() as d:
            res = record(preset=load_preset("famine"), runs_dir=d)
            self.assertEqual(res.outcome, "collapsed")
            self.assertGreaterEqual(len(res.left), 4)
            rr = replay_run(res.run_dir)
            self.assertTrue(rr.ok, msg=rr.message)
            self.assertEqual((rr.result.reason, rr.result.outcome), (res.reason, res.outcome))

    def test_replay_of_collapsed_run(self):
        base = load_preset("famine")
        preset = replace(base, difficulty=replace(base.difficulty, migration_hungry_days=1))
        with tempfile.TemporaryDirectory() as d:
            res = record(preset=preset, runs_dir=d)
            self.assertEqual(res.reason, "collapse")
            rr = replay_run(res.run_dir)
            self.assertTrue(rr.ok, msg=rr.message)
            self.assertEqual(rr.result.reason, "collapse")


if __name__ == "__main__":
    unittest.main()
