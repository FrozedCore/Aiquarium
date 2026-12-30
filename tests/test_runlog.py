import support

import json
import tempfile
import unittest
from datetime import datetime, timezone
from pathlib import Path

from aiquarium.sim import runlog
from aiquarium.sim.events import Event
from aiquarium.world.model import WorldState


class MakeRunIdTests(unittest.TestCase):
    def test_format_and_collision_suffix(self):
        now = datetime(2026, 12, 30, 15, 4, 5, tzinfo=timezone.utc)
        with tempfile.TemporaryDirectory() as d:
            first = runlog.make_run_id(42, "mock", d, now=now)
            self.assertEqual(first, "20261230-150405-42-mock")
            (Path(d) / first).mkdir()
            second = runlog.make_run_id(42, "mock", d, now=now)
            self.assertEqual(second, "20261230-150405-42-mock-2")
            (Path(d) / second).mkdir()
            self.assertEqual(runlog.make_run_id(42, "mock", d, now=now), "20261230-150405-42-mock-3")


class RunLogTests(unittest.TestCase):
    def test_write_and_load_round_trip(self):
        with tempfile.TemporaryDirectory() as d:
            run_dir = Path(d) / "r1"
            meta = {"run_id": "r1", "seed": 42, "note": "caf\u00e9"}
            ev = Event(seq=0, day=1, turn=0, type="demarrage", actor=None, payload={"text": "\u00e9v\u00e9nement", "n": 1})
            log = runlog.RunLog(run_dir, meta)
            log.event(ev)
            log.llm({"seq": 0, "valid": True})
            log.write_usage({"requests": 1})
            log.close()
            log.close()  # idempotent

            loaded = runlog.load_run(run_dir)
            self.assertEqual(loaded.meta, meta)
            self.assertEqual(loaded.events, [ev.to_dict()])
            self.assertEqual(loaded.llm_records, [{"seq": 0, "valid": True}])
            self.assertEqual(loaded.usage, {"requests": 1})

    def test_jsonl_files_use_lf_and_utf8(self):
        with tempfile.TemporaryDirectory() as d:
            run_dir = Path(d) / "r2"
            log = runlog.RunLog(run_dir, {"run_id": "r2"})
            log.event(Event(seq=0, day=0, turn=-1, type="x", actor=None, payload={"word": "\u00e9t\u00e9"}))
            log.llm({"seq": 0})
            log.close()
            for name in ("events.jsonl", "llm.jsonl"):
                raw = (run_dir / name).read_bytes()
                self.assertNotIn(b"\r\n", raw, msg=name)
                self.assertTrue(raw.endswith(b"\n"), msg=name)
                raw.decode("utf-8")  # must be valid UTF-8
            self.assertIn("\u00e9t\u00e9", (run_dir / "events.jsonl").read_text(encoding="utf-8"))

    def test_usage_is_missing_until_written(self):
        with tempfile.TemporaryDirectory() as d:
            run_dir = Path(d) / "r3"
            log = runlog.RunLog(run_dir, {"run_id": "r3"})
            log.close()
            self.assertIsNone(runlog.load_run(run_dir).usage)


class ReadHelpersTests(unittest.TestCase):
    def test_read_jsonl_skips_blank_lines_and_missing_file(self):
        with tempfile.TemporaryDirectory() as d:
            self.assertEqual(runlog.read_jsonl(Path(d) / "nope.jsonl"), [])
            p = Path(d) / "x.jsonl"
            p.write_text('{"a": 1}\n\n  \n{"b": 2}\n', encoding="utf-8")
            self.assertEqual(runlog.read_jsonl(p), [{"a": 1}, {"b": 2}])

    def test_load_run_requires_meta(self):
        with tempfile.TemporaryDirectory() as d:
            with self.assertRaises(FileNotFoundError):
                runlog.load_run(d)

    def test_resolve_run_dir_by_path_or_id(self):
        with tempfile.TemporaryDirectory() as d:
            run_dir = Path(d) / "runs" / "20261230-150405-42-mock"
            run_dir.mkdir(parents=True)
            self.assertEqual(runlog.resolve_run_dir(str(run_dir)), run_dir)
            self.assertEqual(runlog.resolve_run_dir("20261230-150405-42-mock", Path(d) / "runs"), run_dir)
            with self.assertRaises(FileNotFoundError):
                runlog.resolve_run_dir("missing-run", Path(d) / "runs")

    def test_new_event_payload_may_reuse_day_and_type_names(self):
        from aiquarium.sim.events import new_event

        state = WorldState(seed=1, starting_population=3)
        ev = new_event(state, 2, -1, "night_resolved", day=2, need=7)
        self.assertEqual(ev.payload, {"day": 2, "need": 7})
        self.assertEqual(ev.seq, 0)
        self.assertEqual(state.events_count, 1)
        self.assertEqual(json.loads(json.dumps(ev.to_dict()))["payload"]["day"], 2)


if __name__ == "__main__":
    unittest.main()
