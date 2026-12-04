import copy
import json
import tempfile
import unittest
from pathlib import Path
from unittest import mock

from vesper import updater

BASE = f"{updater.NANOKA}/gi/9.9.50"
MAT = 113900  # новый материал босса из беты


def _char_detail(name: str, skill_ids: list[int]) -> dict:
    asc = {"mats": [{"id": MAT, "count": 2}], "cost": 20000}
    level = {"mats": [{"id": MAT, "count": 1}], "cost": 12500}
    return {
        "name": name,
        "element": "Electro",
        "weapon": "WEAPON_CLAYMORE",
        "rarity": "QUALITY_ORANGE",
        "icon": f"UI_AvatarIcon_{name}",
        "skills": [{"id": sid, "name": f"{name} skill {i}", "promote": {"0": {"icon": "x"}, "1": {}}}
                   for i, sid in enumerate(skill_ids)],
        "materials": {"ascensions": [asc] * 6, "talents": [[level] * 9] * 3},
    }


# что отдаёт nanoka: персонаж только из беты, персонаж уже в игре (genshin-db его ещё не знает), оружие
NANOKA_ROUTES = {
    f"{updater.NANOKA}/manifest.json": {"gi": {"latest": "9.9.50", "live": "9.9"}},
    f"{BASE}/character.json": {
        "10000201": {"en": "Leakgirl", "release": "1970-01-01 00:00:00"},
        "10000202": {"en": "Freshboy", "release": "2020-01-01 00:00:00"},
    },
    f"{BASE}/weapon.json": {"12901": {"en": "Fake Blade", "type": "WEAPON_CLAYMORE", "rank": 4}},
    f"{BASE}/en/item.json": {str(MAT): {"name": "Odd Shard", "type": "Character Level-Up Material", "rank": 4}},
    f"{BASE}/en/character/10000201.json": _char_detail("Leakgirl", [2011, 2012, 2015]),
    f"{BASE}/en/character/10000202.json": _char_detail("Freshboy", [2021, 2022, 2025]),
    f"{BASE}/en/weapon/12901.json": {
        "name": "Fake Blade", "weapon_type": "WEAPON_CLAYMORE", "rarity": 4,
        "materials": {str(i): {"mats": [{"id": MAT, "count": 1}], "cost": 5000} for i in range(6)},
    },
}

# gi.yatta.moe: знает только вышедшее, беты там нет
YATTA_ROUTES = {
    f"{updater.YATTA}/avatar": {"data": {"items": {"10000202": {"name": "Живчик"}}}},
    f"{updater.YATTA}/avatar/10000202": {"data": {"talent": {
        "0": {"skillId": 2021, "name": "Удар"},
        "1": {"skillId": 2022, "name": "Рывок"},
        "4": {"skillId": 2025, "name": "Финал"},
        "5": {"skillId": 3021, "name": "Пассивка"},
    }}},
    f"{updater.YATTA}/weapon": {"data": {"items": {"12901": {"name": "Поддельный клинок"}}}},
    f"{updater.YATTA}/material": {"data": {"items": {str(MAT): {"name": "Странный осколок"}}}},
}


class BetaNamesTest(unittest.TestCase):
    def setUp(self):
        self.dir = Path(tempfile.mkdtemp())
        released = {"characters": [], "weapons": [], "materials": {}, "craft_mora": {}}
        (self.dir / "released.json").write_text(json.dumps(released), encoding="utf-8")
        self.names_file = self.dir / "beta_names_ru.json"
        for target, value in (("BETA_FILE", self.dir / "beta.json"), ("BETA_NAMES_FILE", self.names_file),
                              ("data_file", lambda name: self.dir / name),
                              ("http_get", mock.Mock(side_effect=AssertionError("в тестах нет сети")))):
            patcher = mock.patch.object(updater, target, value)
            patcher.start()
            self.addCleanup(patcher.stop)

    def update(self, yatta: dict | None = None) -> dict:
        routes = NANOKA_ROUTES | (yatta or {})

        def http_json(url):
            if url not in routes:
                raise OSError(f"нет ответа: {url}")
            return copy.deepcopy(routes[url])

        with mock.patch.object(updater, "http_json", http_json):
            updater.update_beta(lambda *_: None)
        return json.loads((self.dir / "beta.json").read_text(encoding="utf-8"))

    @staticmethod
    def by_id(entries: list[dict]) -> dict[int, dict]:
        return {e["id"]: e for e in entries}

    def test_names_from_source(self):
        beta = self.update(YATTA_ROUTES)
        chars = self.by_id(beta["characters"])
        self.assertEqual(chars[10000202]["name"], "Живчик")
        self.assertEqual(chars[10000202]["name_en"], "Freshboy")
        self.assertEqual(chars[10000202]["talent_names"], ["Удар", "Рывок", "Финал"])
        # английское остаётся рядом: его показывает английский интерфейс
        self.assertEqual(chars[10000202]["talent_names_en"], ["Freshboy skill 0", "Freshboy skill 1", "Freshboy skill 2"])
        self.assertEqual(chars[10000202]["weapon_en"], "Claymore")
        self.assertEqual(self.by_id(beta["weapons"])[12901]["name"], "Поддельный клинок")
        self.assertEqual(self.by_id(beta["weapons"])[12901]["weapon_en"], "Claymore")
        self.assertEqual(beta["materials"][str(MAT)]["name"], "Странный осколок")
        self.assertEqual(beta["materials"][str(MAT)]["name_en"], "Odd Shard")
        # кого в источнике нет, остаётся по-английски
        self.assertEqual(chars[10000201]["name"], "Leakgirl")
        self.assertEqual(chars[10000201]["talent_names"], ["Leakgirl skill 0", "Leakgirl skill 1", "Leakgirl skill 2"])

    def test_manual_names_win(self):
        manual = {"Fake Blade": "Клинок от руки", "Leakgirl": "Утечка", "Freshboy skill 2": "Последний довод"}
        with mock.patch.object(updater, "BETA_NAMES_RU", manual):
            beta = self.update(YATTA_ROUTES)
        chars = self.by_id(beta["characters"])
        self.assertEqual(self.by_id(beta["weapons"])[12901]["name"], "Клинок от руки")
        self.assertEqual(chars[10000201]["name"], "Утечка")
        self.assertEqual(chars[10000202]["talent_names"], ["Удар", "Рывок", "Последний довод"])

    def test_names_accumulate(self):
        # в первый раз источник знает только персонажа, во второй - только оружие, в третий он лежит
        empty = {"data": {"items": {}}}
        self.update(YATTA_ROUTES | {f"{updater.YATTA}/weapon": empty, f"{updater.YATTA}/material": empty})
        self.update(YATTA_ROUTES | {f"{updater.YATTA}/avatar": empty})
        beta = self.update()
        chars = self.by_id(beta["characters"])
        self.assertEqual(chars[10000202]["name"], "Живчик")
        self.assertEqual(chars[10000202]["talent_names"], ["Удар", "Рывок", "Финал"])
        self.assertEqual(self.by_id(beta["weapons"])[12901]["name"], "Поддельный клинок")
        saved = json.loads(self.names_file.read_text(encoding="utf-8"))
        self.assertEqual(saved["characters"], {"10000202": "Живчик"})
        self.assertEqual(saved["weapons"], {"12901": "Поддельный клинок"})
        self.assertEqual(saved["talents"], {"2021": "Удар", "2022": "Рывок", "2025": "Финал"})

    def test_source_down(self):
        beta = self.update()
        self.assertEqual(self.by_id(beta["characters"])[10000202]["name"], "Freshboy")
        self.assertEqual(self.by_id(beta["weapons"])[12901]["name"], "Fake Blade")
        self.assertEqual(beta["materials"][str(MAT)]["name"], "Odd Shard")

    def test_broken_dictionary_ignored(self):
        self.names_file.write_text("{сломано", encoding="utf-8")
        beta = self.update(YATTA_ROUTES)
        self.assertEqual(self.by_id(beta["weapons"])[12901]["name"], "Поддельный клинок")


if __name__ == "__main__":
    unittest.main()
