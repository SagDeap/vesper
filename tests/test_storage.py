import unittest

from vesper.storage import PlanEntry, UserState


class StateTest(unittest.TestCase):
    def test_roundtrip(self):
        state = UserState(inventory={202: 1000, 104301: 5}, plan=[PlanEntry(kind="character", key="Ganyu")],
                          allow_craft=False, onboarded=True, server="asia", resin_per_day=240,
                          resin_now=150, condensed_resin=3, fragile_resin=12, auto_import=True)
        loaded = UserState.from_json(state.to_json())
        self.assertEqual(loaded.inventory, {202: 1000, 104301: 5})
        self.assertEqual([e.key for e in loaded.plan], ["Ganyu"])
        self.assertFalse(loaded.allow_craft)
        self.assertTrue(loaded.onboarded)
        self.assertEqual((loaded.server, loaded.resin_per_day), ("asia", 240))
        self.assertEqual((loaded.resin_now, loaded.condensed_resin, loaded.fragile_resin), (150, 3, 12))
        self.assertTrue(loaded.auto_import)

    def test_old_file_not_onboarded(self):
        # файлы 1.0 без поля onboarded: знакомство решает показывать по пустому плану и складу
        loaded = UserState.from_json({"version": 1, "inventory": {"202": 10}, "plan": []})
        self.assertFalse(loaded.onboarded)
        self.assertTrue(loaded.allow_craft)
        self.assertEqual((loaded.server, loaded.resin_per_day), ("eu", 200))
        self.assertFalse(loaded.auto_import)  # автоимпорт сам не включается


if __name__ == "__main__":
    unittest.main()
