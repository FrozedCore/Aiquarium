import support  # noqa: F401

import unittest

from aiquarium.rng import derive_rng


class DeriveRngTests(unittest.TestCase):
    def test_same_seed_and_labels_are_reproducible(self):
        a = [derive_rng(42, "turn-order", 1, 0).random() for _ in range(3)]
        b = [derive_rng(42, "turn-order", 1, 0).random() for _ in range(3)]
        self.assertEqual(a, b)

    def test_different_labels_give_independent_streams(self):
        self.assertNotEqual(derive_rng(42, "world").random(), derive_rng(42, "night-meal", 1).random())
        self.assertNotEqual(derive_rng(42, "injury", 1, 0, "v01").random(), derive_rng(42, "injury", 1, 0, "v02").random())

    def test_different_seeds_differ(self):
        self.assertNotEqual(derive_rng(1, "world").random(), derive_rng(2, "world").random())

    def test_shuffle_is_deterministic_and_pure(self):
        items = [f"v{i:02d}" for i in range(1, 13)]
        one = list(items)
        two = list(items)
        derive_rng(7, "turn-order", 3, 1).shuffle(one)
        derive_rng(7, "turn-order", 3, 1).shuffle(two)
        self.assertEqual(one, two)
        self.assertEqual(sorted(one), items)
        self.assertNotEqual(one, items)

    def test_stream_is_isolated_from_other_streams_being_consumed(self):
        r1 = derive_rng(5, "night-meal", 2)
        derive_rng(5, "injury", 2, 0, "v01").random()  # draw from an unrelated stream in between
        r2 = derive_rng(5, "night-meal", 2)
        self.assertEqual([r1.random() for _ in range(4)], [r2.random() for _ in range(4)])


if __name__ == "__main__":
    unittest.main()
