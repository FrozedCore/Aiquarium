import support

import unittest

from aiquarium.config import BudgetConfig
from aiquarium.llm.base import LLMResponse
from aiquarium.llm.budget import BudgetExceeded, UsageTracker, tracker_for_run


def resp(prompt=1, completion=1, text="x"):
    return LLMResponse(text=text, prompt_tokens=prompt, completion_tokens=completion, model="m")


class UsageTrackerTests(unittest.TestCase):
    def test_request_cap_raises_before_exceeding(self):
        t = UsageTracker(max_requests=2, max_total_tokens=10**9)
        t.check()
        t.add(resp(), "action")
        t.check()
        t.add(resp(), "action")
        with self.assertRaises(BudgetExceeded):
            t.check()
        self.assertTrue(t.exhausted)
        self.assertEqual(t.requests, 2)

    def test_token_cap_raises_once_reached(self):
        t = UsageTracker(max_requests=100, max_total_tokens=10)
        t.add(resp(prompt=6, completion=4), "action")
        with self.assertRaises(BudgetExceeded):
            t.check()
        self.assertTrue(t.exhausted)

    def test_enforcement_can_be_disabled_for_replay(self):
        t = UsageTracker(max_requests=0, max_total_tokens=0, enforce=False)
        t.check()  # no raise
        self.assertFalse(t.exhausted)

    def test_add_counts_by_purpose(self):
        t = UsageTracker(max_requests=100, max_total_tokens=1000)
        t.add(resp(prompt=5, completion=3), "action")
        t.add(resp(prompt=2, completion=1), "action")
        t.add(resp(prompt=4, completion=4), "memory_summary")
        self.assertEqual((t.requests, t.prompt_tokens, t.completion_tokens, t.total_tokens), (3, 11, 8, 19))
        self.assertEqual(t.by_purpose["action"], {"requests": 2, "prompt_tokens": 7, "completion_tokens": 4})
        self.assertEqual(t.by_purpose["memory_summary"], {"requests": 1, "prompt_tokens": 4, "completion_tokens": 4})

    def test_report_structure(self):
        t = UsageTracker(max_requests=100, max_total_tokens=1000)
        t.add(resp(prompt=5, completion=3), "action")
        t.add(resp(prompt=4, completion=4), "memory_summary")
        t.add(resp(prompt=1, completion=1), "action")
        t.retries_schema = 1
        t.safe_defaults = 1
        t.retries_transport = 2
        r = t.report("mock", "mock-rule-v1")
        self.assertEqual(r["provider"], "mock")
        self.assertEqual(r["model"], "mock-rule-v1")
        self.assertEqual((r["requests"], r["prompt_tokens"], r["completion_tokens"], r["total_tokens"]), (3, 10, 8, 18))
        self.assertEqual((r["retries_schema"], r["safe_defaults"], r["retries_transport"]), (1, 1, 2))
        self.assertEqual(list(r["by_purpose"]), ["action", "memory_summary"])  # sorted
        self.assertEqual(r["budget"], {"max_requests": 100, "max_total_tokens": 1000, "exhausted": False})


class TrackerForRunTests(unittest.TestCase):
    def test_auto_caps_from_run_shape(self):
        t = tracker_for_run(BudgetConfig(), 6, 3, 30)
        self.assertEqual((t.max_requests, t.max_total_tokens), (3 * 720 + 50, 6000 * 720))
        self.assertTrue(t.enforce)

    def test_explicit_caps(self):
        t = tracker_for_run(BudgetConfig(max_requests=5, max_total_tokens=7), 6, 3, 30)
        self.assertEqual((t.max_requests, t.max_total_tokens), (5, 7))


if __name__ == "__main__":
    unittest.main()
