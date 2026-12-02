import unittest

from vesper.calc import (
    ascension_phase,
    can_ascend,
    character_requirements,
    weapon_requirements,
)
from vesper.gamedata import MORA, GameData

GD = GameData.load()


def by_name(gd: GameData, req) -> dict[str, int]:
    return {gd.material(mid).name_en: n for mid, n in req.materials.items()}


class PhaseTest(unittest.TestCase):
    def test_phase(self):
        self.assertEqual(ascension_phase(1, False), 0)
        self.assertEqual(ascension_phase(20, False), 0)
        self.assertEqual(ascension_phase(20, True), 1)
        self.assertEqual(ascension_phase(21, False), 1)
        self.assertEqual(ascension_phase(80, True), 6)
        self.assertEqual(ascension_phase(90, False), 6)
        # оружие 1-2★: 4 возвышения, потолок 70
        self.assertEqual(ascension_phase(70, True, max_phase=4), 4)
        self.assertFalse(can_ascend(70, max_phase=4))
        self.assertTrue(can_ascend(60, max_phase=4))


class CharacterTest(unittest.TestCase):
    def test_ganyu_full_ascension(self):
        req = character_requirements(GD.characters["ganyu"], 1, False, 90, False)
        names = by_name(GD, req)
        self.assertEqual(req.exp, 8_362_650)
        self.assertEqual(req.materials[MORA], 420_000 + 1_672_530)
        self.assertEqual(names["Shivada Jade Sliver"], 1)
        self.assertEqual(names["Shivada Jade Fragment"], 9)
        self.assertEqual(names["Shivada Jade Chunk"], 9)
        self.assertEqual(names["Shivada Jade Gemstone"], 6)
        self.assertEqual(names["Hoarfrost Core"], 46)
        self.assertEqual(names["Qingxin"], 168)
        self.assertEqual(names["Whopperflower Nectar"], 18)
        self.assertEqual(names["Shimmering Nectar"], 30)
        self.assertEqual(names["Energy Nectar"], 36)

    def test_one_talent_1_to_10(self):
        req = character_requirements(GD.characters["ganyu"], 90, False, 90, False, [(1, 10)])
        names = by_name(GD, req)
        self.assertEqual(req.exp, 0)
        self.assertEqual(req.materials[MORA], 1_652_500)
        self.assertEqual(names["Teachings of Diligence"], 3)
        self.assertEqual(names["Guide to Diligence"], 21)
        self.assertEqual(names["Philosophies of Diligence"], 38)
        self.assertEqual(names["Shadow of the Warrior"], 6)
        self.assertEqual(names["Crown of Insight"], 1)

    def test_partial_range(self):
        # 80 возвышен -> 90: только опыт, возвышений нет
        req = character_requirements(GD.characters["ganyu"], 80, True, 90, False)
        self.assertEqual(set(req.materials), {MORA})
        # 80 -> 80 возвышен: только последнее возвышение
        req = character_requirements(GD.characters["ganyu"], 80, False, 80, True)
        self.assertEqual(req.exp, 0)
        self.assertEqual(req.materials[MORA], 120_000)

    def test_target_below_current_is_empty(self):
        req = character_requirements(GD.characters["ganyu"], 90, False, 50, False, [(9, 5)])
        self.assertTrue(req.is_empty())

    def test_all_characters_have_full_costs(self):
        for ch in GD.characters.values():
            self.assertEqual(len(ch.ascension), 6, ch.key)
            self.assertEqual([len(t) for t in ch.talents], [9, 9, 9], ch.key)


class WeaponTest(unittest.TestCase):
    def test_five_star_full(self):
        req = weapon_requirements(GD.weapons["amosbow"], 1, False, 90, False)
        names = by_name(GD, req)
        self.assertEqual(req.exp, 9_064_450)
        self.assertEqual(req.materials[MORA], 225_000 + 906_445)
        self.assertEqual(names["Fetters of the Dandelion Gladiator"], 5)
        self.assertEqual(names["Chains of the Dandelion Gladiator"], 14)
        self.assertEqual(names["Shackles of the Dandelion Gladiator"], 14)
        self.assertEqual(names["Dream of the Dandelion Gladiator"], 6)

    def test_low_rarity_capped_at_70(self):
        req = weapon_requirements(GD.weapons["dullblade"], 1, False, 90, False)
        full = weapon_requirements(GD.weapons["dullblade"], 1, False, 70, False)
        self.assertEqual(req.materials, full.materials)
        self.assertEqual(req.exp, full.exp)


class BetaTest(unittest.TestCase):
    """Бета-контент из data/beta.json (если файл есть)."""

    def setUp(self):
        if not GD.beta_meta:
            self.skipTest("нет data/beta.json")

    def test_beta_characters_merged(self):
        beta = [c for c in GD.characters.values() if c.beta]
        self.assertTrue(beta)
        for ch in beta:
            req = character_requirements(ch, 1, False, 90, False, [(1, 10)] * 3)
            self.assertEqual(req.exp, 8_362_650)
            self.assertEqual(req.materials[MORA], 420_000 + 1_672_530 + 3 * 1_652_500)
            for mid in req.materials:
                self.assertIn(mid, GD.materials, f"{ch.key}: нет материала {mid}")

    def test_release_wins_over_beta(self):
        ids = [c.id for c in GD.characters.values()]
        self.assertEqual(len(ids), len(set(ids)))


class ResolveTest(unittest.TestCase):
    def test_key_fixed_by_id(self):
        from vesper.storage import new_entry, resolve_entry

        entry = new_entry(GD, "character", "ganyu")
        entry.key = "old_beta_key"
        self.assertTrue(resolve_entry(GD, entry))
        self.assertEqual(entry.key, "ganyu")
        entry.key, entry.gid = "nope", -1
        self.assertFalse(resolve_entry(GD, entry))


if __name__ == "__main__":
    unittest.main()
