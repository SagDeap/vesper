import unittest
from collections import Counter

from vesper.allocate import allocate
from vesper.calc import Requirements
from vesper.gamedata import MORA, GameData

A1, A2, A3, B = 1, 2, 3, 4
HERO, ADV, WAND = 104003, 104002, 104001


def make_gd() -> GameData:
    mats = {
        A1: ("A1", 1, A1, 0),
        A2: ("A2", 2, A1, 1),
        A3: ("A3", 3, A1, 2),
        B: ("B", 1, B, 0),
        MORA: ("Mora", 3, MORA, 0),
        HERO: ("Hero", 4, HERO, 0),
        ADV: ("Adv", 3, ADV, 0),
        WAND: ("Wand", 2, WAND, 0),
    }
    return GameData({
        "materials": {
            str(mid): {"name": n, "name_en": n, "rarity": r, "icon": "", "group": "other", "sort": [fam, tier]}
            for mid, (n, r, fam, tier) in mats.items()
        },
        "crafts": {
            str(A2): {"from": A1, "count": 3, "mora": 10},
            str(A3): {"from": A2, "count": 3, "mora": 100},
        },
        "characters": [],
        "weapons": [],
    })


def req(exp: int = 0, **materials) -> Requirements:
    ids = {"A1": A1, "A2": A2, "A3": A3, "B": B, "MORA": MORA}
    return Requirements(Counter({ids[k]: v for k, v in materials.items()}), exp=exp)


class AllocateTest(unittest.TestCase):
    def setUp(self):
        self.gd = make_gd()

    def test_priority_order(self):
        res = allocate(self.gd, {B: 200}, [("p1", req(B=180)), ("p2", req(B=50))])
        self.assertEqual(res.entries[0].line(B).from_stock, 180)
        self.assertTrue(res.entries[0].complete)
        self.assertEqual(res.entries[1].line(B).from_stock, 20)
        self.assertEqual(res.entries[1].line(B).missing, 30)
        self.assertEqual(res.missing, {B: 30})

    def test_simple_craft(self):
        res = allocate(self.gd, {A1: 18, MORA: 1000}, [("p", req(A2=6))])
        line = res.entries[0].line(A2)
        self.assertEqual((line.from_stock, line.crafted, line.missing), (0, 6, 0))
        self.assertEqual(res.entries[0].craft_mora, 60)
        self.assertEqual(res.entries[0].line(MORA).need, 60)
        self.assertEqual(res.leftover, {MORA: 940})

    def test_recursive_craft_order(self):
        res = allocate(self.gd, {A1: 27}, [("p", req(A3=3))])
        steps = [(s.source, s.result, s.count) for s in res.entries[0].crafts]
        self.assertEqual(steps, [(A1, A2, 9), (A2, A3, 3)])
        self.assertEqual(res.entries[0].line(A3).crafted, 3)

    def test_no_overcraft(self):
        res = allocate(self.gd, {A1: 14}, [("p", req(A3=2))])
        self.assertEqual(res.entries[0].line(A3).crafted, 1)
        self.assertEqual(res.entries[0].line(A3).missing, 1)
        self.assertEqual(res.leftover, {A1: 5})

    def test_lower_tier_filled_first(self):
        res = allocate(self.gd, {A1: 30, A2: 5}, [("p", req(A2=20, A3=10))])
        a2, a3 = res.entries[0].line(A2), res.entries[0].line(A3)
        self.assertEqual((a2.from_stock, a2.crafted, a2.missing), (5, 10, 5))
        self.assertEqual((a3.crafted, a3.missing), (0, 10))

    def test_higher_priority_crafts_before_lower_uses(self):
        res = allocate(self.gd, {A1: 6}, [("p1", req(A2=2)), ("p2", req(A1=6))])
        self.assertEqual(res.entries[0].line(A2).crafted, 2)
        self.assertEqual(res.entries[1].line(A1).missing, 6)

    def test_direct_stock_used_before_crafting(self):
        res = allocate(self.gd, {A1: 9, A2: 1}, [("p", req(A1=3, A2=3))])
        a1, a2 = res.entries[0].line(A1), res.entries[0].line(A2)
        self.assertEqual(a1.from_stock, 3)
        self.assertEqual((a2.from_stock, a2.crafted), (1, 2))
        self.assertEqual(res.leftover, {})

    def test_craft_disabled(self):
        res = allocate(self.gd, {A1: 18}, [("p", req(A2=6))], allow_craft=False)
        self.assertEqual(res.entries[0].line(A2).missing, 6)
        self.assertEqual(res.crafts, [])

    def test_exp_books(self):
        inv = {HERO: 2, ADV: 3, WAND: 5}
        res = allocate(self.gd, inv, [("p", req(exp=47_500))])
        exp = res.entries[0].exp
        self.assertEqual(exp.items_used, {HERO: 2, ADV: 1, WAND: 3})
        self.assertEqual(exp.covered, 48_000)
        self.assertEqual(exp.missing, 0)

    def test_exp_shortage(self):
        res = allocate(self.gd, {HERO: 1}, [("p1", req(exp=30_000)), ("p2", req(exp=1000))])
        self.assertEqual(res.entries[0].exp.missing, 10_000)
        self.assertEqual(res.entries[1].exp.missing, 1000)
        self.assertEqual(res.missing_exp, {"character": 11_000})

    def test_aggregated_crafts(self):
        res = allocate(self.gd, {A1: 18}, [("p1", req(A2=3)), ("p2", req(A2=3))])
        self.assertEqual([(s.source, s.result, s.count, s.source_used) for s in res.crafts], [(A1, A2, 6, 18)])


if __name__ == "__main__":
    unittest.main()
