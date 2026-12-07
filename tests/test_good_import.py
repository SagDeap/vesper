import unittest

from vesper.gamedata import MORA, GameData
from vesper.good_import import apply_good, parse_good, plan_updates
from vesper.storage import UserState, new_entry

GD = GameData.load()


def to_good_key(value: str) -> str:
    """Порт to_good_key из Irminsul (src/good.rs)."""
    out, cap = [], True
    for ch in value:
        if ch.isascii() and ch.isalnum():
            out.append(ch.upper() if cap else ch)
            cap = False
        elif ch == " ":
            cap = True
    return "".join(out)


def mid(name_en: str) -> int:
    return next(m.id for m in GD.materials.values() if m.name_en == name_en)


def good(**overrides) -> dict:
    data = {
        "format": "GOOD",
        "version": 2,
        "source": "Irminsul",
        "characters": [
            {"key": "Ganyu", "level": 80, "constellation": 0, "ascension": 6,
             "talent": {"auto": 6, "skill": 8, "burst": 9}},
            {"key": "TravelerAnemo", "level": 40, "constellation": 0, "ascension": 1,
             "talent": {"auto": 1, "skill": 2, "burst": 2}},
            {"key": "SomeoneUnknown", "level": 1, "ascension": 0, "talent": {}},
        ],
        "weapons": [
            {"key": "AmosBow", "level": 50, "ascension": 2, "refinement": 1, "location": "", "lock": False},
            {"key": "AmosBow", "level": 70, "ascension": 4, "refinement": 1, "location": "Ganyu", "lock": True},
        ],
        "artifacts": [],
        "materials": {
            to_good_key("Hero's Wit"): 120,
            to_good_key("Teachings of Diligence"): 86,
            to_good_key("Guide to Diligence"): 70,
            to_good_key("Philosophies of Diligence"): 3,
            "Mora": 5_000_000,
            "RawMeat": 40,  # продукт для готовки, для прокачки не нужен
        },
    }
    data.update(overrides)
    return data


class GoodImportTest(unittest.TestCase):
    def test_all_names_roundtrip_through_good_keys(self):
        data = good(materials={to_good_key(m.name_en): 1 for m in GD.materials.values() if not m.name_en.startswith("#")})
        imp = parse_good(GD, data)
        self.assertEqual(imp.skipped_materials, [])
        chars = parse_good(GD, good(characters=[{"key": to_good_key(c.name_en), "level": 1} for c in GD.characters.values()]))
        self.assertEqual(len(chars.characters), len(GD.characters))

    def test_parse(self):
        imp = parse_good(GD, good())
        self.assertEqual(imp.source, "Irminsul")
        self.assertEqual(imp.materials[MORA], 5_000_000)
        self.assertEqual(imp.materials[mid("Hero's Wit")], 120)
        self.assertEqual(imp.skipped_materials, ["RawMeat"])
        self.assertEqual(imp.skipped_characters, ["SomeoneUnknown"])
        self.assertEqual(imp.characters["ganyu"].talents, (6, 8, 9))
        self.assertIn("traveler_anemo", imp.characters)
        self.assertEqual({w.location for w in imp.weapons}, {None, "ganyu"})

    def test_rejects_other_json(self):
        with self.assertRaises(ValueError):
            parse_good(GD, {"hello": 1})

    def test_apply_inventory_replace_and_keep_mora(self):
        state = UserState(inventory={mid("Hero's Wit"): 1, mid("Damaged Mask"): 30, MORA: 777})
        data = good()
        del data["materials"]["Mora"]
        report = apply_good(GD, state, parse_good(GD, data))
        self.assertEqual(state.inventory[mid("Hero's Wit")], 120)
        self.assertNotIn(mid("Damaged Mask"), state.inventory)  # не было в экспорте - обнулено
        self.assertEqual(state.inventory[MORA], 777)  # моры в экспорте нет - оставили свою
        self.assertTrue(report.kept_mora)
        self.assertEqual(report.zeroed, 1)

    def test_apply_merge(self):
        state = UserState(inventory={mid("Damaged Mask"): 30})
        apply_good(GD, state, parse_good(GD, good()), replace_inventory=False)
        self.assertEqual(state.inventory[mid("Damaged Mask")], 30)
        self.assertEqual(state.inventory[mid("Guide to Diligence")], 70)

    def test_apply_plan_progress(self):
        state = UserState()
        g = new_entry(GD, "character", "ganyu")
        g.tgt_level, g.talents = 70, [[1, 10], [1, 6], [1, 10]]
        w = new_entry(GD, "weapon", "amosbow")
        w.owner = g.uid
        free = new_entry(GD, "weapon", "amosbow")
        state.plan = [g, w, free]
        self.assertEqual(len(plan_updates(GD, state, parse_good(GD, good()))), 3)
        apply_good(GD, state, parse_good(GD, good()))
        # 80 при 6-й фазе = «80, возвышен»; цель 70 поднята до текущего
        self.assertEqual((g.cur_level, g.cur_ascended), (80, True))
        self.assertEqual((g.tgt_level, g.tgt_ascended), (80, True))
        self.assertEqual(g.talents, [[6, 10], [8, 8], [9, 10]])
        # оружие на Гань Юй - 70 с 4-й фазой (ещё не возвышено); свободная цель берёт самое прокачанное
        self.assertEqual((w.cur_level, w.cur_ascended), (70, False))
        self.assertEqual((free.cur_level, free.cur_ascended), (70, False))

    def test_resin_by_name(self):
        # Irminsul и другие пишут смолу ключами GOOD; чего нет в экспорте - не трогаем
        data = good()
        data["materials"]["FragileResin"] = 4
        imp = parse_good(GD, data)
        self.assertEqual(imp.resin, {"fragile_resin": 4})
        self.assertNotIn("FragileResin", imp.skipped_materials)
        state = UserState(fragile_resin=1, transient_resin=2)
        report = apply_good(GD, state, imp)
        self.assertEqual((state.fragile_resin, state.transient_resin), (4, 2))
        self.assertEqual(report.resin, {"fragile_resin": 4})

    def test_resin_by_id(self):
        # наш помощник выгружает склад целиком: хрупкой нет в списке - значит, её ноль
        data = good(materialIds={str(mid("Hero's Wit")): 5, "107012": 2, "100001": 3})
        imp = parse_good(GD, data)
        self.assertEqual(imp.resin, {"fragile_resin": 0, "transient_resin": 2})
        self.assertEqual(imp.skipped_materials, ["100001"])
        state = UserState(fragile_resin=7)
        apply_good(GD, state, imp, replace_inventory=False)  # и при слиянии: в экспорте то, что в игре сейчас
        self.assertEqual((state.fragile_resin, state.transient_resin), (0, 2))
        self.assertEqual(state.resin_stock, 2 * 60)


if __name__ == "__main__":
    unittest.main()
