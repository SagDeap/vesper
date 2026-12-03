import unittest

from vesper.storage import PlanEntry, UserState


class StateTest(unittest.TestCase):
    def test_roundtrip(self):
        state = UserState(inventory={202: 1000, 104301: 5}, plan=[PlanEntry(kind="character", key="Ganyu")],
                          allow_craft=False, onboarded=True)
        loaded = UserState.from_json(state.to_json())
        self.assertEqual(loaded.inventory, {202: 1000, 104301: 5})
        self.assertEqual([e.key for e in loaded.plan], ["Ganyu"])
        self.assertFalse(loaded.allow_craft)
        self.assertTrue(loaded.onboarded)

    def test_old_file_not_onboarded(self):
        # файлы 1.0 без поля onboarded: знакомство решает показывать по пустому плану и складу
        loaded = UserState.from_json({"version": 1, "inventory": {"202": 10}, "plan": []})
        self.assertFalse(loaded.onboarded)
        self.assertTrue(loaded.allow_craft)


if __name__ == "__main__":
    unittest.main()
