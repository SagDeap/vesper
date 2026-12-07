"""Вкладка «События»: разбор объявлений игры, новостей HoYoLAB и беты nanoka, кэш и раскладка полосок."""

import json
import tempfile
import unittest
import zlib
from datetime import datetime, timedelta, timezone
from pathlib import Path

from vesper import timeline
from vesper.gamedata import GameData
from vesper.storage import UserState
from vesper.timeline import EVENT, INFO, NOTICE, WISH, BetaItem, Calendar, Event, Feed, FetchError

FIXTURES = Path(__file__).resolve().parent / "fixtures" / "timeline"
UTC = timezone.utc
NOW = datetime(2027, 6, 29, 12, 0, tzinfo=UTC)


def fixture(name: str):
    return json.loads((FIXTURES / f"{name}.json").read_text(encoding="utf-8"))


def utc(*args) -> datetime:
    return datetime(*args, tzinfo=UTC)


def parse(server: str = "eu"):
    return timeline.parse_announcements(fixture("ann_list"), fixture("ann_content"), server)


def hero(key: str, name: str, rarity: int, beta: bool = False) -> dict:
    return {"key": key, "id": zlib.crc32(key.encode()), "name": name, "name_en": key, "rarity": rarity,
            "element": "Гидро", "element_en": "Hydro", "weapon": "Одноручное", "icon": f"UI_AvatarIcon_{key}",
            "ascension": [], "talents": [], "talent_names": ["", "", ""], "talent_icons": ["", "", ""], "beta": beta}


def blade(key: str, name: str, rarity: int, beta: bool = False) -> dict:
    return {"key": key, "id": zlib.crc32(key.encode()), "name": name, "name_en": key, "rarity": rarity,
            "weapon": "Одноручное", "icon": f"UI_EquipIcon_{key}", "ascension": [], "beta": beta}


def heroes_gd(live: str = "9.1") -> GameData:
    """Герои фикстур: Тестия на молитве персонажа, Клинок рассвета - на молитве оружия, Даника - только в бете."""
    released = {"characters": [hero("Testia", "Тестия", 5), hero("Bennie", "Бенни", 4), hero("Sin", "Син", 4),
                               hero("Old", "Старый", 5)],
                "weapons": [blade("Dawn", "Клинок рассвета", 5), blade("FavS", "Меч Фавония", 4),
                            blade("FavB", "Лук Фавония", 4)]}
    beta = {"meta": {"version": f"{live}.52", "live": live},
            "characters": [hero("Mika", "Мика", 4, beta=True), hero("Danica", "Даника", 5, beta=True)],
            "weapons": [blade("Spring", "Весенний поток", 5, beta=True)]}
    return GameData(released, beta, "ru")


def wish_feed(calendar: str = "") -> Feed:
    versions, events = parse()
    cal = None
    if calendar:
        cal = Calendar(calendar, "https://img.example/c.jpg", "https://www.hoyolab.com/article/1", utc(2027, 6, 20))
    return Feed("ru", "eu", NOW, versions, events, [], cal)


class FakeNet:
    """Отвечает фикстурами по куску адреса и запоминает, что спрашивали."""

    def __init__(self, broken: tuple[str, ...] = ()):
        self.broken = broken
        self.asked: list[tuple[str, dict]] = []
        self.routes = {
            "getAnnList": "ann_list", "getAnnContent": "ann_content",
            "type=1": "news_notice", "type=2": "news_events", "type=3": "news_info",
            "manifest.json": "nanoka_manifest", "character.json": "nanoka_character", "weapon.json": "nanoka_weapon",
        }

    def __call__(self, url: str, headers: dict | None = None):
        self.asked.append((url, headers or {}))
        if any(part in url for part in self.broken):
            raise OSError("нет сети")
        for part, name in self.routes.items():
            if part in url:
                return fixture(name)
        raise AssertionError(f"неожиданный адрес {url}")


class AnnouncementsTest(unittest.TestCase):
    def setUp(self):
        self.versions, events = parse()
        self.events = {e.id: e for e in events}

    def test_only_events_and_wishes(self):
        # служебные объявления («Игра») и «Астральный предел» на полоски не идут
        self.assertEqual(sorted(self.events), [601, 602, 603, 604, 605])
        self.assertEqual(self.events[601].kind, WISH)
        self.assertEqual(self.events[603].kind, EVENT)
        self.assertEqual(self.events[601].name, "Молитва «Тихий прилив»")
        self.assertEqual(self.events[601].banner, "https://sdk.example/ann/601.png")

    def test_wish_dates_from_text(self):
        # в списке у молитвы время публикации (10 июня), настоящее начало - в тексте, по времени сервера
        wish = self.events[601]
        self.assertEqual(wish.start, utc(2027, 6, 15, 17, 0))
        self.assertEqual(wish.end, utc(2027, 7, 6, 13, 59, 59))
        self.assertFalse(wish.from_update)

    def test_local_time_follows_server(self):
        _, events = parse("asia")
        wish = next(e for e in events if e.id == 601)
        self.assertEqual(wish.start, utc(2027, 6, 15, 10, 0))

    def test_start_after_update(self):
        # «после обновления до 9.1 - 6 июля»: в тексте только конец, начало - время обновления
        quest = self.events[604]
        self.assertTrue(quest.from_update)
        self.assertEqual(quest.start, utc(2027, 5, 25, 22, 0))

    def test_no_dates_in_text(self):
        self.assertEqual(self.events[605].start, utc(2027, 1, 1, 22, 0))
        self.assertFalse(self.events[605].from_update)

    def test_versions(self):
        names = [(v.name, v.start) for v in self.versions]
        self.assertEqual(names, [("9.1", utc(2027, 5, 25, 22, 0)), ("9.2", utc(2027, 7, 6, 22, 0))])
        self.assertEqual(timeline.current_version(self.versions, NOW).name, "9.1")
        self.assertEqual(timeline.next_version(self.versions, NOW).name, "9.2")
        self.assertIsNone(timeline.next_version(self.versions, utc(2027, 8, 1)))

    def test_clean_html(self):
        html = self.events[603].content
        self.assertNotIn("style=", html)
        self.assertNotIn("<img", html)
        self.assertNotIn("&lt;t", html)
        self.assertNotIn("〓", html)
        self.assertIn("<b>Время события</b>", html)
        self.assertIn("2027/06/28 04:00", html)
        self.assertIn('href="https://act.example/fair?lang=ru"', html)

    def test_urls(self):
        url = timeline.ann_url("getAnnList", "en", "america")
        self.assertIn("lang=en", url)
        self.assertIn("region=os_usa", url)
        self.assertIn("region=os_euro", timeline.ann_url("getAnnList", "ru", "нет такого"))


class NewsTest(unittest.TestCase):
    def test_parse(self):
        items = timeline.parse_news(fixture("news_info"), INFO)
        self.assertEqual([i.id for i in items], ["9003", "9002", "9001", "8001"])
        first = items[0]
        self.assertEqual(first.kind, INFO)
        self.assertEqual(first.title, "Демонстрация персонажа: Тестия")
        self.assertEqual(first.date, utc(2027, 6, 29, 9, 30))
        self.assertEqual(first.url, "https://www.hoyolab.com/article/9003")
        self.assertEqual(first.cover, "https://upload.example/9003_list.jpg")
        self.assertEqual(items[2].cover, "https://upload.example/9001_cover.jpg")  # обложка только у самого поста

    def test_version_calendar(self):
        # ищем по английскому заголовку: он есть при любом языке ленты
        cal = timeline.find_calendar(fixture("news_info"))
        self.assertEqual((cal.version, cal.image), ("9.2", "https://upload.example/cal92.jpg"))
        self.assertEqual(cal.url, "https://www.hoyolab.com/article/9002")
        self.assertIsNone(timeline.find_calendar(fixture("news_notice")))

    def test_bad_answer(self):
        with self.assertRaises(FetchError):
            timeline.parse_news({"retcode": -1, "message": "error"}, INFO)

    def test_plain_text(self):
        # «〓» игра ставит вокруг заголовков разделов, в одной строке описания он не нужен
        notice = timeline.parse_news(fixture("news_notice"), NOTICE)[0]
        self.assertEqual(notice.text, "Время работ Работы начнутся в 06:00")
        self.assertEqual(notice.title, "Технические работы в связи с выходом версии 9.1")


class BetaTest(unittest.TestCase):
    def setUp(self):
        self.manifest = fixture("nanoka_manifest")
        self.chars, self.weapons = fixture("nanoka_character"), fixture("nanoka_weapon")

    def update(self, history, manifest=None, now=NOW):
        return timeline.update_beta(history, manifest or self.manifest, self.chars, self.weapons, now)

    def test_first_build(self):
        history = self.update([])
        self.assertEqual(len(history), 1)
        build = history[0]
        self.assertEqual((build.build, build.live, build.seen), ("9.1.52", "9.1", NOW))
        self.assertEqual(build.characters, [BetaItem(10000901, "Testia", 5), BetaItem(10000902, "Probus", 4)])
        self.assertEqual(build.weapons, [BetaItem(19901, "Dawn Blade", 5)])
        self.assertEqual((build.artifacts, build.monsters), (2, 1))

    def test_same_build_twice(self):
        history = self.update([])
        self.assertEqual(self.update(history, now=NOW + timedelta(days=1)), history)

    def test_only_new_since_last_build(self):
        history = self.update([])
        newer = json.loads(json.dumps(self.manifest))
        newer["gi"]["latest"] = "9.1.53"
        newer["gi"]["new"]["character"].append(10000903)
        history = self.update(history, newer, NOW + timedelta(days=7))
        self.assertEqual([b.build for b in history], ["9.1.53", "9.1.52"])
        self.assertEqual(history[0].characters, [BetaItem(10000903, "Novella", 5)])
        self.assertEqual((history[0].weapons, history[0].artifacts, history[0].monsters), ([], 0, 0))

        # сборка без новых персонажей, оружия, артефактов и врагов в ленту не попадает
        newest = json.loads(json.dumps(newer))
        newest["gi"]["latest"] = "9.1.54"
        newest["gi"]["new"]["item"].append(104)
        self.assertEqual(self.update(history, newest), history)

    def test_history_is_short(self):
        history = []
        for i in range(timeline.BETA_HISTORY + 5):
            m = json.loads(json.dumps(self.manifest))
            m["gi"]["latest"] = f"9.1.{60 + i}"
            m["gi"]["new"]["monster"] = [30000 + i]
            history = self.update(history, m)
        self.assertEqual(len(history), timeline.BETA_HISTORY)
        self.assertEqual(history[0].build, f"9.1.{60 + timeline.BETA_HISTORY + 4}")


class FetchTest(unittest.TestCase):
    def test_everything(self):
        net = FakeNet()
        feed, beta = timeline.fetch("ru", "eu", True, None, [], net, NOW)
        self.assertEqual((feed.lang, feed.server, feed.fetched), ("ru", "eu", NOW))
        self.assertEqual(len(feed.events), 5)
        self.assertEqual([v.name for v in feed.versions], ["9.1", "9.2"])
        self.assertEqual(feed.calendar.version, "9.2")
        # новости трёх лент вперемешку, свежие сверху
        self.assertEqual([n.id for n in feed.news][:2], ["9003", "9002"])
        self.assertEqual({n.kind for n in feed.news}, {NOTICE, INFO, timeline.NEWS_EVENT})
        self.assertEqual(len(feed.news), len({n.id for n in feed.news}))  # пост из двух лент - один раз
        self.assertEqual([b.build for b in beta], ["9.1.52"])
        # новости - на языке интерфейса
        hoyolab = [h for url, h in net.asked if "hoyolab" in url]
        self.assertTrue(hoyolab and all(h.get("x-rpc-language") == "ru-ru" for h in hoyolab))

    def test_no_leaks_no_nanoka(self):
        net = FakeNet()
        _, beta = timeline.fetch("en", "eu", False, None, [], net, NOW)
        self.assertEqual(beta, [])
        self.assertFalse([url for url, _ in net.asked if "nanoka" in url])

    def test_announcements_required(self):
        with self.assertRaises(FetchError):
            timeline.fetch("ru", "eu", False, None, [], FakeNet(broken=("getAnnContent",)), NOW)

    def test_old_news_kept(self):
        cached, _ = timeline.fetch("ru", "eu", False, None, [], FakeNet(), NOW)
        feed, _ = timeline.fetch("ru", "eu", False, cached, [], FakeNet(broken=("hoyolab",)), NOW + timedelta(hours=2))
        self.assertEqual(feed.news, cached.news)
        self.assertEqual(feed.calendar, cached.calendar)
        self.assertEqual(feed.fetched, NOW + timedelta(hours=2))

    def test_beta_kept_when_nanoka_down(self):
        _, beta = timeline.fetch("ru", "eu", True, None, [], FakeNet(), NOW)
        _, again = timeline.fetch("ru", "eu", True, None, beta, FakeNet(broken=("nanoka",)), NOW)
        self.assertEqual(again, beta)

    def test_calendar_of_past_version_dropped(self):
        cached, _ = timeline.fetch("ru", "eu", False, None, [], FakeNet(), NOW)
        later = utc(2027, 7, 10)  # 9.2 уже вышла: её календарь со стрима больше не нужен
        self.assertIsNone(timeline.useful_calendar(cached, later))
        self.assertEqual(timeline.useful_calendar(cached, NOW).version, "9.2")


class CacheTest(unittest.TestCase):
    def setUp(self):
        self.dir = Path(tempfile.mkdtemp())

    def test_feed_roundtrip(self):
        feed, beta = timeline.fetch("ru", "eu", True, None, [], FakeNet(), NOW)
        path = self.dir / "feed.json"
        timeline.save_feed(path, feed)
        self.assertEqual(timeline.load_feed(path), feed)
        timeline.save_beta(self.dir / "beta.json", beta)
        self.assertEqual(timeline.load_beta(self.dir / "beta.json"), beta)

    def test_missing_or_old_cache(self):
        self.assertIsNone(timeline.load_feed(self.dir / "нет.json"))
        self.assertEqual(timeline.load_beta(self.dir / "нет.json"), [])
        old = self.dir / "old.json"
        old.write_text(json.dumps({"schema": 0, "events": "что-то старое"}), encoding="utf-8")
        self.assertIsNone(timeline.load_feed(old))
        broken = self.dir / "broken.json"
        broken.write_text("{не json", encoding="utf-8")
        self.assertIsNone(timeline.load_feed(broken))

    def test_cache_names(self):
        self.assertEqual(timeline.feed_path(self.dir, "en", "asia").name, "feed_en_asia.json")

    def test_stale(self):
        feed, _ = timeline.fetch("ru", "eu", False, None, [], FakeNet(), NOW)
        self.assertFalse(timeline.is_stale(feed, NOW + timedelta(minutes=30)))
        self.assertTrue(timeline.is_stale(feed, NOW + timedelta(hours=2)))
        self.assertTrue(timeline.is_stale(None, NOW))


class LayoutTest(unittest.TestCase):
    def ev(self, i, start, end, kind=EVENT):
        return Event(i, kind, f"Событие {i}", f"{i}", start, end)

    def test_window(self):
        # месяц вперёд, начало - полночь по серверу за 4 дня до сегодня
        start, end = timeline.window(NOW, "eu")
        self.assertEqual(start, utc(2027, 6, 24, 23, 0))
        self.assertEqual(end - start, timedelta(days=timeline.WINDOW_DAYS))

    def test_visible(self):
        start, end = timeline.window(NOW, "eu")
        _, events = parse()
        shown = timeline.visible(events, start, end)
        # новичковое событие на год не показываем, молитвы - первыми
        self.assertEqual([e.id for e in shown], [601, 602, 604, 603])
        old = self.ev(1, utc(2027, 6, 1), utc(2027, 6, 10))
        self.assertEqual(timeline.visible([old], start, end), [])

    def test_pack(self):
        a = self.ev(1, utc(2027, 6, 1), utc(2027, 6, 10))
        b = self.ev(2, utc(2027, 6, 5), utc(2027, 6, 20))
        c = self.ev(3, utc(2027, 6, 10), utc(2027, 6, 15))
        rows = timeline.pack([a, b, c])
        self.assertEqual([[e.id for e in row] for row in rows], [[1, 3], [2]])

    def test_find_names(self):
        title = "Молитва «Тихий прилив»: персонаж «Лунная дева» Тестия (Гидро) и Царица (Анастасия)"
        names = ["Тест", "Тестия", "Ли", "Царица (Анастасия)"]
        self.assertEqual(timeline.find_names(title, names), ["Тестия", "Царица (Анастасия)"])

    def test_version_key(self):
        self.assertGreater(timeline.version_key("10.0"), timeline.version_key("9.8"))
        self.assertEqual(timeline.version_key("что-то"), (0, 0))


class BannerTest(unittest.TestCase):
    """Кто на молитве: сопоставление объявления с базой, им пользуются полоски, «Добавить в план» и даты целей."""

    def setUp(self):
        self.gd = heroes_gd()
        self.events = {e.id: e for e in parse()[1]}

    def keys(self, objs) -> list[str]:
        return [o.key for o in objs]

    def test_character_wish(self):
        b = timeline.banner(self.events[601], self.gd)
        self.assertEqual(self.keys(b.main), ["Testia"])
        self.assertEqual(self.keys(b.five), ["Testia"])
        self.assertEqual(self.keys(b.four), ["Bennie", "Sin", "Mika"])  # бета тоже: её объявляют до обновления базы
        self.assertEqual(self.keys(b.featured), ["Testia", "Bennie", "Sin", "Mika"])
        self.assertFalse(b.weapons)

    def test_weapon_wish(self):
        b = timeline.banner(self.events[602], self.gd)
        self.assertEqual(self.keys(b.main), ["Dawn"])
        self.assertEqual(self.keys(b.four), ["FavS", "FavB"])  # 4★ оружие ищем только на молитве оружия
        self.assertTrue(b.weapons)

    def test_chronicled_and_events(self):
        # у молитвы хроник героев в заголовке нет: на полоске - её название, добавить можно всех из текста
        chronicled = Event(9, WISH, "Молитва хроник «Пламенная слава» уже доступна!", "Пламенная слава",
                           NOW, NOW + timedelta(days=20), content="<p>Старый (Гидро), Тестия (Гидро), Бенни</p>")
        b = timeline.banner(chronicled, self.gd)
        self.assertEqual((b.main, self.keys(b.five), self.keys(b.four)), ([], ["Old", "Testia"], ["Bennie"]))
        self.assertEqual(timeline.banner(self.events[603], self.gd).featured, [])

    def test_dates_of_future_wishes(self):
        before = utc(2027, 6, 10)
        dates = timeline.banner_dates(wish_feed(), self.gd, before)
        testia = dates[("character", "Testia")]
        self.assertEqual((testia.start, testia.end, testia.wish), (utc(2027, 6, 15, 17, 0), utc(2027, 7, 6, 13, 59, 59),
                                                                    "Молитва «Тихий прилив»"))
        self.assertFalse(testia.approx)
        self.assertIn(("weapon", "Dawn"), dates)
        self.assertIn(("character", "Mika"), dates)  # новая 4★ из беты - с датой молитвы
        self.assertNotIn(("character", "Bennie"), dates)  # старые 4★ бывают на молитвах постоянно
        self.assertNotIn(("character", "Old"), dates)

    def test_running_and_finished_wishes(self):
        self.assertIn(("character", "Testia"), timeline.banner_dates(wish_feed(), self.gd, NOW))  # идёт
        after = utc(2027, 7, 6, 14, 0)
        self.assertNotIn(("character", "Testia"), timeline.banner_dates(wish_feed(), self.gd, after))

    def test_beta_by_version_schedule(self):
        # бету собрали на 9.1: выйдет с 9.2, когда - уже есть в объявлениях
        dates = timeline.banner_dates(wish_feed(), self.gd, NOW)
        danica = dates[("character", "Danica")]
        self.assertTrue(danica.approx)
        self.assertEqual((danica.start, danica.end, danica.version), (utc(2027, 7, 6, 22, 0), None, "9.2"))
        self.assertEqual(dates[("weapon", "Spring")], danica)

    def test_beta_next_version_not_announced(self):
        # бета на 9.2, а объявлений 9.3 ещё нет: через 6 недель после начала 9.2, версия - из календаря стрима
        gd = heroes_gd(live="9.2")
        guess = timeline.beta_release(wish_feed("9.3"), "9.2", NOW)
        self.assertEqual((guess.start, guess.version), (utc(2027, 7, 6, 22, 0) + timedelta(days=42), "9.3"))
        self.assertEqual(timeline.beta_release(wish_feed("9.2"), "9.2", NOW).version, "")
        self.assertEqual(timeline.banner_dates(wish_feed("9.3"), gd, NOW)[("character", "Danica")], guess)

    def test_beta_date_unknown(self):
        self.assertIsNone(timeline.beta_release(wish_feed(), "9.0", NOW))  # бета старше ленты
        self.assertIsNone(timeline.beta_release(wish_feed(), "", NOW))
        self.assertIsNone(timeline.beta_release(wish_feed(), "9.1", utc(2027, 7, 7)))  # 9.2 вышла, база старая


class CachedFeedTest(unittest.TestCase):
    def test_own_server_then_any(self):
        folder = Path(tempfile.mkdtemp())
        self.assertIsNone(timeline.cached_feed(folder / "нет", "ru", "eu"))
        asia = wish_feed()
        asia.server = "asia"
        timeline.save_feed(timeline.feed_path(folder, "ru", "asia"), asia)
        self.assertEqual(timeline.cached_feed(folder, "ru", "eu").server, "asia")  # своей ленты нет - чужая
        self.assertIsNone(timeline.cached_feed(folder, "en", "eu"))  # героев ищем по названиям на языке ленты
        timeline.save_feed(timeline.feed_path(folder, "ru", "eu"), wish_feed())
        self.assertEqual(timeline.cached_feed(folder, "ru", "eu").server, "eu")


class LeaksSettingTest(unittest.TestCase):
    def test_off_by_default_and_saved(self):
        self.assertFalse(UserState().show_leaks)
        self.assertFalse(UserState.from_json({"version": 1, "plan": []}).show_leaks)
        self.assertTrue(UserState.from_json(UserState(show_leaks=True).to_json()).show_leaks)


if __name__ == "__main__":
    unittest.main()
