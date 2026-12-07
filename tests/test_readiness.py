"""«Успеваете ли»: дни фарма цели вместе со всеми, кто выше по приоритету, против дней до её молитвы."""

import unittest
from datetime import datetime, timedelta, timezone

from vesper import readiness
from vesper.gamedata import MORA, GameData
from vesper.storage import PlanEntry, UserState
from vesper.timeline import WISH, Event, Feed, Version

UTC = timezone.utc
G, B, P = 104301, 104302, 104303  # книги «Свободы»: подземелье открыто в Пн, Чт и Вс
MONDAY = datetime(2027, 6, 7, 12, 0, tzinfo=UTC)
THURSDAY_EVENING = datetime(2027, 6, 10, 17, 0, tzinfo=UTC)  # 18:00 на Европе


def make_gd() -> GameData:
    def mat(name, rarity, tier):
        return {"name": name, "name_en": name, "rarity": rarity, "icon": "", "group": "book", "sort": [G, tier],
                "week": 1, "domain": "frosted"}

    def hero(key, name, gid):  # таланту 1 -> 2 нужно 30 «Философий»
        return {"key": key, "id": gid, "name": name, "name_en": key, "rarity": 5, "element": "Гидро",
                "element_en": "Hydro", "weapon": "Одноручное", "icon": "", "ascension": [],
                "talents": [[[P, 30]]] + [[]] * 8, "talent_names": ["", "", ""], "talent_icons": ["", "", ""]}

    return GameData({
        "materials": {str(G): mat("Учения", 2, 0), str(B): mat("Указания", 3, 1), str(P): mat("Философия", 4, 2),
                      str(MORA): {"name": "Мора", "name_en": "Mora", "rarity": 3, "icon": "", "group": "mora_exp",
                                  "sort": [MORA, 0]}},
        "crafts": {str(B): {"from": G, "count": 3, "mora": 175}, str(P): {"from": B, "count": 3, "mora": 550}},
        "domains": {}, "bosses": {},
        "characters": [hero("Testia", "Тестия", 1), hero("Other", "Другой", 2)],
        "weapons": [],
    }, None, "ru")


def entry(key: str, **extra) -> PlanEntry:
    return PlanEntry(kind="character", key=key, uid=key, tgt_level=1, talents=[[1, 2], [1, 1], [1, 1]], **extra)


def feed(start: datetime = THURSDAY_EVENING) -> Feed:
    wish = Event(1, WISH, "Молитва «Тихий прилив»: повышен шанс получить персонажа Тестия (Гидро)!",
                 "Молитва «Тихий прилив»", start, start + timedelta(days=21))
    return Feed("ru", "eu", MONDAY, [Version("9.1", MONDAY - timedelta(days=14), MONDAY + timedelta(days=28))],
                [wish], [])


class ReadinessTest(unittest.TestCase):
    def setUp(self):
        self.gd = make_gd()
        self.state = UserState(inventory={MORA: 10_000_000}, server="eu", resin_per_day=200)

    def test_first_in_plan_makes_it(self):
        # 27 забегов: 10 в понедельник, Вт и Ср закрыто (смола копится густой), остальное в четверг
        self.state.plan = [entry("Testia"), entry("Other")]
        ready = readiness.compute(self.gd, self.state, feed(), MONDAY)
        self.assertEqual(set(ready), {"Testia"})  # у второй цели молитвы нет
        r = ready["Testia"]
        self.assertEqual((r.need, r.left, r.short, r.started), (4, 4, 0, False))  # Пн-Чт, молитва вечером в Чт
        self.assertEqual(r.date.wish, "Молитва «Тихий прилив»")
        self.assertEqual(r.deadline, THURSDAY_EVENING)

    def test_higher_priority_goes_first(self):
        # тот же фарм, но сначала материалы забирает цель выше: на Тестию не хватит
        self.state.plan = [entry("Other"), entry("Testia")]
        r = readiness.compute(self.gd, self.state, feed(), MONDAY)["Testia"]
        self.assertGreater(r.need, 4)
        self.assertEqual(r.short, r.need - 4)
        self.state.plan[0].enabled = False  # выключенная цель в расчёте не участвует
        self.assertEqual(readiness.compute(self.gd, self.state, feed(), MONDAY)["Testia"].short, 0)

    def test_stock_and_inventory_help(self):
        self.state.plan = [entry("Other"), entry("Testia")]
        late = readiness.compute(self.gd, self.state, feed(), MONDAY)["Testia"].need
        self.state.resin_now, self.state.fragile_resin = 200, 10
        self.assertLess(readiness.compute(self.gd, self.state, feed(), MONDAY)["Testia"].need, late)
        self.state.inventory[P] = 60
        r = readiness.compute(self.gd, self.state, feed(), MONDAY)["Testia"]
        self.assertEqual((r.need, r.short), (0, 0))  # всё уже есть

    def test_running_wish_counts_to_its_end(self):
        self.state.plan = [entry("Other"), entry("Testia")]
        started = MONDAY - timedelta(days=2)
        r = readiness.compute(self.gd, self.state, feed(started), MONDAY)["Testia"]
        self.assertTrue(r.started)
        self.assertEqual(r.deadline, started + timedelta(days=21))
        self.assertEqual(r.left, 19)

    def test_no_feed_no_badges(self):
        self.state.plan = [entry("Testia")]
        self.assertEqual(readiness.compute(self.gd, self.state, None, MONDAY), {})
        self.assertEqual(readiness.compute(self.gd, self.state, feed(), MONDAY + timedelta(days=40)), {})


if __name__ == "__main__":
    unittest.main()
