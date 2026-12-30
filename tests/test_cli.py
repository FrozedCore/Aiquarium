import support

import io
import json
import os
import tempfile
import unittest
from contextlib import redirect_stderr, redirect_stdout
from pathlib import Path
from unittest import mock

from aiquarium import cli
from aiquarium.presets import load_preset_file
from aiquarium.sim import runlog

SHIPPED = ["crowded", "default", "famine", "gentle", "harsh", "small_band"]


def fake_input(answers):
    remaining = list(answers)

    def _input(prompt=""):
        if not remaining:
            raise EOFError("no more scripted answers")
        return remaining.pop(0)

    return _input


def run_cli(argv, answers=None):
    out, err = io.StringIO(), io.StringIO()
    with redirect_stdout(out), redirect_stderr(err):
        if answers is None:
            code = cli.main(argv)
        else:
            with mock.patch("builtins.input", fake_input(answers)):
                code = cli.main(argv)
    return code, out.getvalue(), err.getvalue()


class CliTestCase(unittest.TestCase):
    def setUp(self):
        self._tmp = tempfile.TemporaryDirectory()
        self._old = Path.cwd()
        self.cwd = Path(self._tmp.name)
        os.chdir(self.cwd)  # no config.toml here -> built-in defaults; repo presets still found

    def tearDown(self):
        os.chdir(self._old)
        self._tmp.cleanup()

    def run_dirs(self):
        runs = self.cwd / "runs"
        return sorted(p for p in runs.iterdir() if p.is_dir()) if runs.is_dir() else []

    def run_once(self, *extra):
        code, out, err = run_cli(["run", "--provider", "mock", *extra])
        self.assertEqual(code, 0, msg=err)
        dirs = self.run_dirs()
        self.assertEqual(len(dirs), 1)
        return dirs[0], out, err


class PresetsCommandTests(CliTestCase):
    def test_presets_lists_all_shipped_presets(self):
        code, out, err = run_cli(["presets"])
        self.assertEqual(code, 0)
        self.assertEqual(err, "")
        lines = out.strip().splitlines()
        self.assertTrue(lines[0].startswith("name"))
        names = [line.split()[0] for line in lines[1:]]
        self.assertEqual(names, SHIPPED)
        self.assertIn("blighted harvest", out)  # famine description


class RunCommandTests(CliTestCase):
    def test_quick_quiet_run(self):
        run_dir, out, _ = self.run_once("--days", "1", "--quiet")
        self.assertIn("Aiquarium run | preset default | seed 42 | provider mock (mock-rule-v1) | 6 villagers, 1 days, 3 turns/day", out)
        self.assertIn("Result: completed | outcome: prosperous | days completed: 1/1 | alive: 6/6 | dead: 0 | left: 0", out)
        self.assertIn("--- Usage report ---", out)
        self.assertIn("budget caps: requests", out)
        self.assertIn("Replay:  python -m aiquarium replay", out)
        self.assertNotIn("--- Day 1 ---", out)  # quiet: no per-turn log
        # the default chronicler summary (Turkish) is shown even in quiet mode (D-029)
        self.assertIn("chronicler tr", out)
        self.assertIn("## Olgular", out)
        self.assertIn("## Anlatı", out)
        self.assertTrue((run_dir / "summaries" / "day_01.md").is_file())
        self.assertEqual(
            {p.name for p in run_dir.iterdir() if p.is_file()}, {"meta.json", "events.jsonl", "llm.jsonl", "usage.json"}
        )

    def test_full_log_shows_turns_and_nights(self):
        _, out, _ = self.run_once("--days", "1")
        self.assertIn("--- Day 1 ---", out)
        self.assertIn("[morning]", out)
        self.assertIn("[afternoon]", out)
        self.assertIn("[evening]", out)
        self.assertIn("--- Night 1 ---", out)
        self.assertIn("The village eats 24/24 food; everyone is fed.", out)
        self.assertIn("End of day 1: 6 alive", out)
        self.assertIn("Result: completed", out)

    def test_overrides_are_recorded_in_meta(self):
        run_dir, out, _ = self.run_once("--days", "2", "--seed", "7", "--population", "4", "--quiet")
        meta = json.loads((run_dir / "meta.json").read_text(encoding="utf-8"))
        self.assertEqual(meta["seed"], 7)
        self.assertEqual(meta["preset"]["run"]["days"], 2)
        self.assertEqual(meta["preset"]["run"]["seed"], 7)
        self.assertEqual(meta["preset"]["population"]["count"], 4)
        self.assertIn("-7-mock", run_dir.name)
        self.assertIn("4 villagers, 2 days", out)
        self.assertIn("alive: 4/4", out)

    def test_preset_choice(self):
        _, out, _ = self.run_once("--preset", "gentle", "--days", "1", "--quiet")
        self.assertIn("preset gentle", out)
        self.assertIn("outcome: prosperous", out)

    def test_awareness_override_is_recorded_in_meta(self):
        run_dir, out, _ = self.run_once("--days", "1", "--quiet", "--awareness", "aware")
        meta = json.loads((run_dir / "meta.json").read_text(encoding="utf-8"))
        self.assertEqual(meta["llm"]["awareness"], "aware")
        self.assertIn("awareness aware", out)
        records = runlog.read_jsonl(run_dir / "llm.jsonl")
        self.assertIn("simulation", records[0]["messages"][0]["content"].lower())

    def test_invalid_awareness_value_is_rejected_by_the_argument_parser(self):
        with self.assertRaises(SystemExit) as ctx:
            run_cli(["run", "--awareness", "curious"])
        self.assertEqual(ctx.exception.code, 2)

    def test_evren_provider_is_refused_until_m2(self):
        code, out, err = run_cli(["run", "--provider", "evren"])
        self.assertEqual(code, 2)
        self.assertIn("M2", err)
        self.assertEqual(self.run_dirs(), [])

    def test_invalid_population_and_days(self):
        for flag, value, needle in (("--population", "2", "3..12"), ("--population", "13", "3..12"), ("--days", "0", "--days must be >= 1")):
            with self.subTest(flag=flag, value=value):
                code, _, err = run_cli(["run", flag, value])
                self.assertEqual(code, 2)
                self.assertIn(needle, err)

    def test_unknown_preset_is_reported(self):
        code, _, err = run_cli(["run", "--preset", "atlantis"])
        self.assertEqual(code, 2)
        self.assertIn("preset not found", err)

    def test_missing_config_path_is_reported(self):
        code, _, err = run_cli(["run", "--config", str(self.cwd / "nope.toml")])
        self.assertEqual(code, 2)
        self.assertIn("config file not found", err)

    def test_run_uses_runs_dir_from_config(self):
        (self.cwd / "config.toml").write_text('[run]\nruns_dir = "my_runs"\n', encoding="utf-8")
        code, _, err = run_cli(["run", "--days", "1", "--quiet"])
        self.assertEqual(code, 0, msg=err)
        self.assertEqual(len(list((self.cwd / "my_runs").iterdir())), 1)


class ReplayCommandTests(CliTestCase):
    def test_replay_by_run_id_and_tamper_detection(self):
        run_dir, out, _ = self.run_once("--days", "1")
        run_id = run_dir.name

        code, out, err = run_cli(["replay", run_id, "--quiet"])
        self.assertEqual(code, 0, msg=out + err)
        self.assertIn("REPLAY OK", out)
        self.assertIn("Replayed result: completed | outcome: prosperous | days completed: 1", out)
        self.assertNotIn("--- Day 1 ---", out)

        code, out, _ = run_cli(["replay", run_id])
        self.assertEqual(code, 0)
        self.assertIn("--- Day 1 ---", out)  # non-quiet replays the log
        self.assertIn("REPLAY OK", out)

        # tamper with the recording -> replay must fail
        llm_path = run_dir / "llm.jsonl"
        records = runlog.read_jsonl(llm_path)
        records[0]["response"]["text"] = '{"action": "idle"}'
        with open(llm_path, "w", encoding="utf-8", newline="\n") as fh:
            for r in records:
                fh.write(json.dumps(r, separators=(",", ":")) + "\n")
        code, out, _ = run_cli(["replay", run_id, "--quiet"])
        self.assertEqual(code, 1)
        self.assertIn("MISMATCH", out)

    def test_replay_by_path_and_missing_run(self):
        run_dir, _, _ = self.run_once("--days", "1", "--quiet")
        code, out, _ = run_cli(["replay", str(run_dir), "--quiet"])
        self.assertEqual(code, 0)
        self.assertIn("REPLAY OK", out)
        code, _, err = run_cli(["replay", "no-such-run"])
        self.assertEqual(code, 2)
        self.assertIn("run not found", err)


class CustomSetupCliTests(CliTestCase):
    def test_custom_setup_saves_preset_and_runs_it(self):
        answers = [""] * 30 + ["y", "cli_custom"]
        code, out, err = run_cli(["run", "--custom", "--days", "1", "--quiet"], answers=answers)
        self.assertEqual(code, 0, msg=err)
        saved = self.cwd / "presets" / "cli_custom.toml"
        self.assertTrue(saved.is_file())
        self.assertEqual(load_preset_file(saved).name, "cli_custom")
        self.assertIn("Saved preset:", out)
        self.assertIn("preset cli_custom", out)
        self.assertIn("Result: completed", out)

    def test_custom_setup_without_saving(self):
        code, out, err = run_cli(["run", "--custom", "--days", "1", "--quiet"], answers=[""] * 31)
        self.assertEqual(code, 0, msg=err)
        self.assertFalse((self.cwd / "presets").exists())
        self.assertNotIn("Saved preset:", out)

    def test_custom_setup_cancelled_on_eof(self):
        code, out, err = run_cli(["run", "--custom"], answers=[])
        self.assertEqual(code, 2)
        self.assertIn("cancelled", err)
        self.assertEqual(self.run_dirs(), [])


if __name__ == "__main__":
    unittest.main()
