import support

import tempfile
import unittest
from pathlib import Path

from aiquarium.config import (
    BudgetConfig,
    Config,
    ConfigError,
    LLMConfig,
    load_config,
    resolve_budget,
)


def write_toml(text: str) -> Path:
    tmp = tempfile.NamedTemporaryFile("w", suffix=".toml", delete=False, encoding="utf-8", newline="\n")
    tmp.write(text)
    tmp.close()
    return Path(tmp.name)


class LoadConfigTests(unittest.TestCase):
    def test_repo_config_loads(self):
        cfg = load_config(support.ROOT / "config.toml")
        self.assertEqual(cfg.llm.provider, "mock")
        self.assertEqual(cfg.llm.base_url, "https://evren-llmapi.ssyz.org.tr/v1")
        self.assertEqual(cfg.llm.model, "deepseek-v4.1-flash")
        self.assertEqual(cfg.llm.reasoning_effort, "low")
        self.assertEqual(cfg.llm.request_delay_s, 5.0)
        self.assertEqual(cfg.llm.schema_retries, 1)
        self.assertEqual(cfg.llm.awareness, "unaware")
        # chronicler defaults (D-029)
        self.assertTrue(cfg.chronicler.enabled)
        self.assertEqual(cfg.chronicler.language, "tr")
        self.assertEqual(cfg.chronicler.model, "")
        self.assertIsNone(cfg.budget.max_requests)  # "auto"
        self.assertIsNone(cfg.budget.max_total_tokens)
        self.assertEqual(cfg.preset, "default")
        self.assertEqual(cfg.runs_dir, "runs")

    def test_missing_default_file_gives_builtin_defaults(self):
        with tempfile.TemporaryDirectory() as d:
            old = Path.cwd()
            import os

            os.chdir(d)
            try:
                cfg = load_config(None)
            finally:
                os.chdir(old)
        self.assertEqual(cfg, Config())

    def test_explicit_missing_path_is_an_error(self):
        with self.assertRaises(ConfigError):
            load_config(support.ROOT / "does-not-exist.toml")

    def test_invalid_toml_is_an_error(self):
        p = write_toml("[llm\nprovider = 'mock'")
        with self.assertRaises(ConfigError):
            load_config(p)

    def test_partial_file_keeps_other_defaults(self):
        p = write_toml("[llm]\nprovider = 'evren'\n")
        cfg = load_config(p)
        self.assertEqual(cfg.llm.provider, "evren")
        self.assertEqual(cfg.llm.model, LLMConfig().model)
        self.assertEqual(cfg.llm.awareness, "unaware")
        self.assertEqual(cfg.preset, "default")

    def test_awareness_accepts_aware(self):
        cfg = load_config(write_toml("[llm]\nawareness = 'aware'\n"))
        self.assertEqual(cfg.llm.awareness, "aware")

    def test_chronicler_table(self):
        cfg = load_config(write_toml('[chronicler]\nenabled = false\nlanguage = "en"\nmodel = "cheap-model"\n'))
        self.assertFalse(cfg.chronicler.enabled)
        self.assertEqual(cfg.chronicler.language, "en")
        self.assertEqual(cfg.chronicler.model, "cheap-model")
        self.assertEqual(Config().chronicler.language, "tr")
        self.assertTrue(Config().chronicler.enabled)

    def test_integer_budget_caps(self):
        p = write_toml("[budget]\nmax_requests = 500\nmax_total_tokens = 123456\n")
        cfg = load_config(p)
        self.assertEqual(cfg.budget, BudgetConfig(max_requests=500, max_total_tokens=123456))

    def test_unknown_keys_are_rejected(self):
        p = write_toml("[llm]\nprovider = 'mock'\nmodle = 'x'\n")
        with self.assertRaises(ConfigError) as ctx:
            load_config(p)
        self.assertIn("modle", str(ctx.exception))

    def test_invalid_values_are_rejected(self):
        cases = [
            "[llm]\nprovider = 'other'",
            "[llm]\ntemperature = 3.0",
            "[llm]\nmax_tokens = 0",
            "[llm]\nreasoning_effort = 'max'",
            "[llm]\nawareness = 'curious'",
            '[chronicler]\nlanguage = "fr"',
            '[chronicler]\nenabled = "yes"',
            "[chronicler]\nunknown_key = 1",
            "[llm]\nrequest_delay_s = -1.0",
            "[llm]\nrequest_timeout_s = 0.0",
            "[llm]\nmax_transport_retries = -1",
            "[llm]\nschema_retries = -1",
            "[budget]\nmax_requests = 0",
            '[budget]\nmax_requests = "many"',
            "[budget]\nmax_requests = true",
            "[run]\npreset = ''",
        ]
        for text in cases:
            with self.subTest(text=text):
                with self.assertRaises(ConfigError):
                    load_config(write_toml(text))


class ResolveBudgetTests(unittest.TestCase):
    def test_auto_scales_with_run_shape(self):
        # default preset: 6 villagers, 3 turns, 30 days -> calls = 6*30*4 = 720
        self.assertEqual(resolve_budget(BudgetConfig(), 6, 3, 30), (3 * 720 + 50, 6000 * 720))
        # crowded preset: 12 villagers, 3 turns, 30 days -> calls = 12*30*4 = 1440
        self.assertEqual(resolve_budget(BudgetConfig(), 12, 3, 30), (3 * 1440 + 50, 6000 * 1440))
        # small band: 4 villagers, 2 turns, 20 days -> calls = 4*20*3 = 240
        self.assertEqual(resolve_budget(BudgetConfig(), 4, 2, 20), (3 * 240 + 50, 6000 * 240))

    def test_explicit_caps_win(self):
        b = BudgetConfig(max_requests=10, max_total_tokens=99)
        self.assertEqual(resolve_budget(b, 6, 3, 30), (10, 99))

    def test_auto_is_generous_for_a_normal_run(self):
        # A normal 30-day default run makes at most 540 action calls (+ retries).
        max_requests, max_tokens = resolve_budget(BudgetConfig(), 6, 3, 30)
        self.assertGreater(max_requests, 540 * 3)
        self.assertGreater(max_tokens, 540 * 3000)


if __name__ == "__main__":
    unittest.main()
