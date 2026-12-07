import unittest

from vesper import i18n
from vesper.enemies import drop_rate, enemy_names, farm_enemies, main_family
from vesper.gamedata import EN, GameData
from vesper.i18n import RU
from vesper.updater import build_enemies

MASK1, MASK2, MASK3 = 112005, 112006, 112007  # маски хиличурлов: 1★, 2★, 3★
SCROLL1 = 112008
HORN1, HORN2, HORN3 = 112014, 112015, 112016  # рога митачурлов: 2★, 3★, 4★
BUD = 112116  # бутон мимифлоры: у неё в genshin-db нет наград
MORA, ARTIFACT = 202, 400023


def reward(mid: int, count: float | None = None) -> dict:
    return {"id": mid} if count is None else {"id": mid, "count": count}


def masks(k: float) -> list[dict]:
    return [reward(MASK3, 0.028 * k), reward(MASK2, 0.112 * k), reward(MASK1, 0.42 * k)]


def enemy(eid: int, name: str, kind: str, inv: dict | None, rewards: list[dict]) -> dict:
    e = {"id": eid, "name": name, "enemyType": kind, "categoryText": "Hilichurls",
         "rewardPreview": [reward(MORA), *rewards, reward(ARTIFACT)]}
    if inv:
        e["investigation"] = inv
    return e


HILI = {"investigationId": 18, "name": "Hilichurl", "categoryType": "Common"}
SAMA = {"investigationId": 19, "name": "Samachurl", "categoryType": "Common"}
MITA = {"investigationId": 4, "name": "Mitachurl", "categoryType": "Elite"}
LAVA = {"investigationId": 22, "name": "Hilichurl Chieftain", "categoryType": "Elite"}
MAGE = {"investigationId": 2, "name": "Abyss Mage", "categoryType": "Elite"}

EN_DATA = {"enemies": {
    "hilichurl": enemy(1, "Hilichurl", "COMMON", HILI, masks(1)),
    "hilichurlfighter": enemy(2, "Hilichurl Fighter", "COMMON", HILI, masks(1)),
    "anemosamachurl": enemy(3, "Anemo Samachurl", "COMMON", SAMA, [reward(SCROLL1, 2.52), *masks(0.4)]),
    "woodenshieldwallmitachurl": enemy(4, "Wooden Shieldwall Mitachurl", "ELITE", MITA,
                                       [reward(HORN3, 0.105), reward(HORN2, 0.42), reward(HORN1, 1.576), *masks(1.25)]),
    "stonehidelawachurl": enemy(5, "Stonehide Lawachurl", "ELITE", LAVA,
                                [reward(HORN3, 0.35), reward(HORN2, 1.4), reward(HORN1, 5.252), *masks(1.25)]),
    "pyroabyssmage": enemy(6, "Pyro Abyss Mage", "COMMON", MAGE, [reward(112020, 2.626)]),  # enemyType врёт
    "tenebrousmimiflora": enemy(7, "Tenebrous Mimiflora", "ELITE", None, []),
    "hilichurlbaby": enemy(8, "Hilichurl Baby", "COMMON", None, [reward(MASK1, 0.9)]),  # только младшая ступень
}}
RU_DATA = {"enemies": {
    "hilichurl": {"id": 1, "name": "Хиличурл", "categoryText": "Хиличурлы", "investigation": {"name": "Хиличурл"}},
    "hilichurlfighter": {"id": 2, "name": "Хиличурл-боец", "investigation": {"name": "Хиличурл"}},
    "anemosamachurl": {"id": 3, "name": "Анемо шамачурл", "investigation": {"name": "Шамачурл"}},
    "woodenshieldwallmitachurl": {"id": 4, "name": "Митачурл со щитом", "investigation": {"name": "Митачурл"}},
    "stonehidelawachurl": {"id": 5, "name": "Каменный лавачурл", "investigation": {"name": "Лавачурл"}},
    "pyroabyssmage": {"id": 6, "name": "Пиро маг Бездны", "investigation": {"name": "Маг Бездны"}},
    "tenebrousmimiflora": {"id": 7, "name": "Сумрачная мимифлора"},
    "hilichurlbaby": {"id": 8, "name": "Хиличурлёнок"},
}}
ICONS = {
    "hilichurl": {"filename_icon": "UI_MonsterIcon_Hili_None_01", "filename_investigationIcon": "UI_MonsterIcon_Hili"},
    "hilichurlfighter": {"filename_icon": "UI_MonsterIcon_Hili_Fighter", "filename_investigationIcon": "UI_MonsterIcon_Hili"},
    "tenebrousmimiflora": {"filename_icon": "UI_MonsterIcon_TheAbyss_Rhizome"},
}
MATERIALS = {
    str(BUD): {"group": "elite", "sources_en": ["Dropped by Tenebrous Mimiflora", "Stardust Exchange"]},
    str(BUD + 1): {"group": "elite", "sources_en": ["Dropped by Lv. 40+ Tenebrous Mimiflora"]},
    str(MASK1): {"group": "common", "sources_en": ["Dropped by hilichurls"]},
}


def mat(name: str, rarity: int, group: str, family: int, tier: int) -> dict:
    return {"name": name, "name_en": name, "rarity": rarity, "icon": "", "group": group, "sort": [family, tier]}


def make_gd(lang: str = RU) -> GameData:
    return GameData({
        "materials": {
            str(MASK1): mat("Разбитая маска", 1, "common", MASK1, 0),
            str(MASK2): mat("Грязная маска", 2, "common", MASK1, 1),
            str(MASK3): mat("Зловещая маска", 3, "common", MASK1, 2),
            str(SCROLL1): mat("Свиток", 1, "common", SCROLL1, 0),
            str(HORN1): mat("Тяжёлый рог", 2, "elite", HORN1, 0),
            str(HORN2): mat("Бронзовый рог", 3, "elite", HORN1, 1),
            str(HORN3): mat("Кристальный рог", 4, "elite", HORN1, 2),
        },
        "crafts": {
            str(MASK2): {"from": MASK1, "count": 3, "mora": 0},
            str(MASK3): {"from": MASK2, "count": 3, "mora": 0},
            str(HORN2): {"from": HORN1, "count": 3, "mora": 0},
            str(HORN3): {"from": HORN2, "count": 3, "mora": 0},
        },
        "enemies": build_enemies(EN_DATA, RU_DATA, ICONS, MATERIALS),
        "characters": [],
        "weapons": [],
    }, lang=lang)


class BuildEnemiesTest(unittest.TestCase):
    def setUp(self):
        self.enemies = build_enemies(EN_DATA, RU_DATA, ICONS, MATERIALS)

    def test_one_entry_per_codex_record(self):
        hili = self.enemies["hilichurl"]
        self.assertEqual(hili["name"], "Хиличурл")
        self.assertEqual(hili["name_en"], "Hilichurl")
        self.assertEqual(hili["icon"], "UI_MonsterIcon_Hili")  # иконка записи архива, а не первой разновидности
        self.assertEqual(hili["ids"], [1, 2])
        self.assertEqual(hili["members"], ["Хиличурл", "Хиличурл-боец"])
        self.assertEqual(hili["members_en"], ["Hilichurl", "Hilichurl Fighter"])
        self.assertEqual(hili["family"], "Хиличурлы")
        self.assertEqual(hili["family_en"], "Hilichurls")

    def test_only_enemy_materials(self):
        self.assertEqual(self.enemies["hilichurl"]["drops"], [[MASK1, 0.42], [MASK2, 0.112], [MASK3, 0.028]])
        self.assertEqual([m for m, _ in self.enemies["mitachurl"]["drops"]], [MASK1, MASK2, MASK3, HORN1, HORN2, HORN3])

    def test_elite_from_codex(self):
        self.assertFalse(self.enemies["hilichurl"]["elite"])
        self.assertTrue(self.enemies["mitachurl"]["elite"])
        self.assertTrue(self.enemies["abyssmage"]["elite"])  # в архиве элитный, хоть enemyType и COMMON
        self.assertTrue(self.enemies["tenebrousmimiflora"]["elite"])  # без записи архива - по enemyType

    def test_drops_from_sources_when_no_rewards(self):
        flora = self.enemies["tenebrousmimiflora"]
        self.assertEqual(flora["drops"], [[BUD, 0], [BUD + 1, 0]])
        self.assertEqual(flora["members"], ["Сумрачная мимифлора"])  # не задвоилась от второго материала
        self.assertEqual(flora["icon"], "UI_MonsterIcon_TheAbyss_Rhizome")


class FarmEnemiesTest(unittest.TestCase):
    def setUp(self):
        self.gd = make_gd()

    def keys(self, mid: int) -> list[str]:
        return [e.key for e in farm_enemies(self.gd, mid)]

    def test_main_source_first(self):
        # митачурл роняет масок больше хиличурла, но маски - основной дроп хиличурлов
        keys = self.keys(MASK1)
        self.assertLess(keys.index("hilichurl"), keys.index("mitachurl"))
        self.assertEqual(main_family(self.gd, self.gd.enemies["mitachurl"]), HORN1)
        self.assertEqual(main_family(self.gd, self.gd.enemies["samachurl"]), SCROLL1)

    def test_more_drops_first(self):
        self.assertEqual(self.keys(HORN3), ["hilichurlchieftain", "mitachurl"])

    def test_needed_tier_first(self):
        # хиличурлёнок роняет масок больше всех, но только разбитые: за зловещей - к тем, у кого она падает
        self.assertEqual(self.keys(MASK1)[:2], ["hilichurlbaby", "hilichurl"])
        self.assertEqual(self.keys(MASK3), ["hilichurl", "hilichurlchieftain", "mitachurl", "samachurl", "hilichurlbaby"])

    def test_drop_rate_counts_lower_tiers(self):
        hili = self.gd.enemies["hilichurl"]
        self.assertAlmostEqual(drop_rate(self.gd, hili, MASK1), 0.42)
        self.assertAlmostEqual(drop_rate(self.gd, hili, MASK3), 0.028 + 0.112 / 3 + 0.42 / 9)

    def test_unknown_rates(self):
        self.assertEqual(self.keys(BUD), ["tenebrousmimiflora"])
        self.assertEqual(drop_rate(self.gd, self.gd.enemies["tenebrousmimiflora"], BUD), 0)

    def test_not_from_enemies(self):
        self.assertEqual(farm_enemies(self.gd, 104301), [])

    def test_enemy_names(self):
        enemies = farm_enemies(self.gd, MASK3)
        self.assertEqual(enemy_names(enemies[:2]), "Хиличурл, Лавачурл")
        self.assertEqual(enemy_names(enemies), "Хиличурл, Лавачурл, Митачурл и ещё 2")

    def test_english(self):
        gd = make_gd(EN)
        i18n.set_language(EN)
        self.addCleanup(i18n.set_language, RU)
        hili = gd.enemies["hilichurl"]
        self.assertEqual((hili.name, hili.family, hili.members), ("Hilichurl", "Hilichurls", ("Hilichurl", "Hilichurl Fighter")))
        self.assertEqual(enemy_names(farm_enemies(gd, MASK3)), "Hilichurl, Hilichurl Chieftain, Mitachurl and 2 more")


class ReleasedEnemiesTest(unittest.TestCase):
    def test_released_data(self):
        gd = GameData.load(lang=RU)
        if not gd.enemies:
            self.skipTest("база без врагов")
        self.assertEqual(farm_enemies(gd, 112005)[0].key, "hilichurl")  # Разбитая маска
        self.assertEqual(farm_enemies(gd, 112020)[0].key, "abyssmage")  # Ветви артерий земли
        self.assertTrue(gd.enemies["abyssmage"].elite)
        for e in gd.enemies.values():
            self.assertTrue(e.icon.startswith("UI_MonsterIcon_"), e.key)
        # враги нашлись почти у всех материалов с врагов: нет только у новых, кого genshin-db ещё не знает
        drops = [m for m in gd.materials.values() if m.group in ("common", "elite") and not m.beta]
        lost = [m.name_en for m in drops if not farm_enemies(gd, m.id)]
        self.assertLess(len(lost), len(drops) * 0.05, lost)


if __name__ == "__main__":
    unittest.main()
