"""Offline tests: no keys, no network, standard library only."""

import unittest

from onememory.offline_demo import MemoryStore, apply_discount, run_offline_demo


class OfflineDemoTest(unittest.TestCase):
    def test_full_demo_passes(self):
        report = run_offline_demo()
        self.assertTrue(report["passed"], report["checks"])
        self.assertFalse(report["live_meko"])
        self.assertEqual(report["llm_calls"], 0)
        self.assertEqual(len(report["checks"]), 8)

    def test_discount_rules(self):
        self.assertEqual(apply_discount(1000, "SAVE20"), 800)
        self.assertIsInstance(apply_discount(999, "SAVE10"), int)
        with self.assertRaises(ValueError) as ctx:
            apply_discount(1000, "NOPE")
        self.assertTrue(str(ctx.exception).startswith("cart: "))
        with self.assertRaises(ValueError):
            apply_discount(10.5, "SAVE10")

    def test_stale_write_cannot_overwrite_newer(self):
        store = MemoryStore()
        self.assertTrue(store.write("money", "integer cents", 2, "a"))
        self.assertFalse(store.write("money", "floats ok", 1, "stale"))
        self.assertFalse(store.write("money", "floats ok", 2, "tie"))
        self.assertEqual(store.recall("money"), "integer cents")
        self.assertEqual(len(store.rejected), 2)

    def test_superseded_version_kept_in_history(self):
        store = MemoryStore()
        store.write("size", "under 30 lines", 1, "a")
        store.write("size", "under 20 lines", 2, "b")
        self.assertEqual(store.recall("size"), "under 20 lines")
        self.assertEqual([m.version for m in store.history], [1])


if __name__ == "__main__":
    unittest.main()
