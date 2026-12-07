import unittest

from vesper.storage import PlanEntry, UserState


class StateTest(unittest.TestCase):
    def test_roundtrip(self):
        state = UserState(inventory={202: 1000, 104301: 5}, plan=[PlanEntry(kind="character", key="Ganyu")],
                          allow_craft=False, onboarded=True, server="asia", resin_per_day=240,
                          resin_now=150, fragile_resin=12, transient_resin=2, auto_import=True)
        loaded = UserState.from_json(state.to_json())
        self.assertEqual(loaded.inventory, {202: 1000, 104301: 5})
        self.assertEqual([e.key for e in loaded.plan], ["Ganyu"])
        self.assertFalse(loaded.allow_craft)
        self.assertTrue(loaded.onboarded)
        self.assertEqual((loaded.server, loaded.resin_per_day), ("asia", 240))
        self.assertEqual((loaded.resin_now, loaded.fragile_resin, loaded.transient_resin), (150, 12, 2))
        self.assertEqual(loaded.resin_stock, 150 + 14 * 60)
        self.assertTrue(loaded.auto_import)

    def test_old_file_not_onboarded(self):
        # файлы 1.0 без поля onboarded: знакомство решает показывать по пустому плану и складу
        loaded = UserState.from_json({"version": 1, "inventory": {"202": 10}, "plan": []})
        self.assertFalse(loaded.onboarded)
        self.assertTrue(loaded.allow_craft)
        self.assertEqual((loaded.server, loaded.resin_per_day), ("eu", 200))
        self.assertFalse(loaded.auto_import)  # автоимпорт сам не включается

    def test_old_condensed_resin_kept(self):
        # до 2.1 густую вводили руками, теперь её считает план: сделанная не теряется, а идёт в запас по 60
        loaded = UserState.from_json({"version": 1, "plan": [], "resin_now": 100, "condensed_resin": 3,
                                      "fragile_resin": 2})
        self.assertEqual((loaded.resin_now, loaded.fragile_resin, loaded.transient_resin), (280, 2, 0))
        self.assertEqual(loaded.resin_stock, 400)
        self.assertNotIn("condensed_resin", loaded.to_json())
        self.assertEqual(UserState.from_json(loaded.to_json()).resin_now, 280)  # второй раз не прибавляется


if __name__ == "__main__":
    unittest.main()
