import unittest

from vesper.gamedata import GameData
from vesper.storage import PlanEntry, UserState, add_to_plan, planned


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


class AddToPlanTest(unittest.TestCase):
    def setUp(self):
        hero = {"key": "Testia", "id": 1, "name": "Тестия", "name_en": "Testia", "rarity": 5, "element": "Гидро",
                "element_en": "Hydro", "weapon": "Одноручное", "icon": "", "ascension": [[]] * 6, "talents": [],
                "talent_names": ["", "", ""], "talent_icons": ["", "", ""]}
        blade = {"key": "Dawn", "id": 2, "name": "Клинок", "name_en": "Dawn", "rarity": 5, "weapon": "Одноручное",
                 "icon": "", "ascension": [[]] * 6}
        self.gd = GameData({"characters": [hero], "weapons": [blade]}, None, "ru")

    def test_defaults_and_no_duplicates(self):
        state = UserState(plan=[PlanEntry(kind="weapon", key="Other")])
        entry, added = add_to_plan(self.gd, state, "character", "Testia")
        self.assertTrue(added)
        self.assertEqual(state.plan[-1], entry)  # в конец: приоритет у тех, кто уже был в плане
        self.assertEqual((entry.tgt_level, entry.talents, entry.gid), (90, [[1, 10], [1, 10], [1, 10]], 1))
        again, added = add_to_plan(self.gd, state, "character", "Testia")
        self.assertFalse(added)
        self.assertIs(again, entry)
        self.assertEqual(len(state.plan), 2)
        weapon, _ = add_to_plan(self.gd, state, "weapon", "Dawn")
        self.assertEqual((weapon.tgt_level, weapon.talents, weapon.owner), (90, [], None))
        self.assertIs(planned(state, "weapon", "Dawn"), weapon)
        self.assertIsNone(planned(state, "character", "Dawn"))


if __name__ == "__main__":
    unittest.main()
