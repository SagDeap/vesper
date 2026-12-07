import unittest
from datetime import datetime, timedelta, timezone

from vesper import farming
from vesper.allocate import AllocationResult, EntryAllocation, ExpLine, Line
from vesper.farming import BOSS, REVELATION, TALENT, WEALTH, WEEKLY
from vesper.gamedata import MORA, GameData
from vesper.updater import build_bosses, build_domains

G, B, P = 104301, 104302, 104303  # книги «Свободы»: 2★, 3★, 4★
BOSS_MAT = 113001
W1, W2, W3 = 113003, 113004, 113005  # Ужас Бури
GEM = 104111


def make_gd() -> GameData:
    def mat(name, rarity, group, family, tier, **extra):
        return {"name": name, "name_en": name, "rarity": rarity, "icon": "", "group": group,
                "sort": [family, tier], **extra}

    return GameData({
        "materials": {
            str(G): mat("Учения", 2, "book", G, 0, week=1, domain="frosted"),
            str(B): mat("Указания", 3, "book", G, 1, week=1, domain="frosted"),
            str(P): mat("Философия", 4, "book", G, 2, week=1, domain="frosted"),
            str(BOSS_MAT): mat("Семя урагана", 4, "boss", BOSS_MAT, 0),
            str(W1): mat("Перо", 5, "weekly", W1, 0),
            str(W2): mat("Коготь", 5, "weekly", W2, 0),
            str(W3): mat("Вздох", 5, "weekly", W3, 0),
            str(GEM): mat("Осколок", 2, "gem", GEM, 0),
            str(MORA): mat("Мора", 3, "mora_exp", MORA, 0),
        },
        "crafts": {
            str(B): {"from": G, "count": 3, "mora": 175},
            str(P): {"from": B, "count": 3, "mora": 550},
        },
        "domains": {"frosted": {"name": "Инеевый алтарь", "name_en": "Frosted Altar", "place": "Забытый каньон",
                                "place_en": "Forsaken Rift", "region": "Мондштадт", "region_en": "Mondstadt",
                                "kind": "talent"}},
        "bosses": {
            "anemohypostasis": {"name": "Анемо гипостазис", "name_en": "Anemo Hypostasis", "weekly": False,
                                "drops": [BOSS_MAT]},
            "stormterror": {"name": "Ужас Бури", "name_en": "Stormterror", "weekly": True, "drops": [W1, W2, W3]},
        },
        "characters": [],
        "weapons": [],
    })


def result(missing: dict, leftover: dict | None = None, exp: int = 0) -> AllocationResult:
    lines = [Line(mid, n) for mid, n in missing.items()]
    exp_line = ExpLine("character", exp) if exp else None
    entry = EntryAllocation("a", lines, exp_line, [], 0)
    return AllocationResult([entry], [], dict(missing), {"character": exp} if exp else {}, leftover or {})


class DaysTest(unittest.TestCase):
    def test_reset_at_four(self):
        # Европа - UTC+1: в четверг 02:59 по UTC на сервере 03:59, ещё среда
        self.assertEqual(farming.server_weekday("eu", datetime(2026, 12, 3, 2, 59, tzinfo=timezone.utc)), 2)
        self.assertEqual(farming.server_weekday("eu", datetime(2026, 12, 3, 3, 0, tzinfo=timezone.utc)), 3)
        # Азия - UTC+8: там четверг начался в 20:00 UTC среды
        self.assertEqual(farming.server_weekday("asia", datetime(2026, 12, 2, 20, 0, tzinfo=timezone.utc)), 3)
        self.assertEqual(farming.server_weekday("nowhere", datetime(2026, 12, 3, 12, tzinfo=timezone.utc)), 3)

    def test_day_start(self):
        # в четверг 02:59 по UTC на Европе ещё среда: она началась в 04:00 по серверу, это 03:00 по UTC
        now = datetime(2026, 12, 3, 2, 59, tzinfo=timezone.utc)
        self.assertEqual(farming.day_start("eu", now), datetime(2026, 12, 2, 3, 0, tzinfo=timezone.utc))
        self.assertEqual(farming.day_start("asia", now), datetime(2026, 12, 2, 20, 0, tzinfo=timezone.utc))

    def test_days_until(self):
        # обновление в 06:00 по UTC+8: на Европе это 23:00 накануне, и этот день ещё можно фармить
        now = datetime(2026, 12, 7, 12, 0, tzinfo=timezone.utc)
        update = datetime(2026, 12, 15, 22, 0, tzinfo=timezone.utc)
        self.assertEqual(farming.days_until("eu", now, update), 9)  # с 7 по 15 декабря
        self.assertEqual(farming.days_until("asia", now, update), 9)  # 16-е на Азии началось за 2 часа до него
        self.assertEqual(farming.days_until("eu", now, now), 0)
        self.assertEqual(farming.days_until("eu", now, now - timedelta(days=3)), 0)

    def test_open_days(self):
        self.assertEqual([d for d in range(7) if farming.is_open(1, d)], [0, 3, 6])
        self.assertEqual([d for d in range(7) if farming.is_open(2, d)], [1, 4, 6])
        self.assertEqual([d for d in range(7) if farming.is_open(3, d)], [2, 5, 6])


class RunsTest(unittest.TestCase):
    def setUp(self):
        self.gd = make_gd()
        self.family = [G, B, P]

    def test_books_with_alchemy(self):
        # Сяо до 10/10/10: 9 + 63 + 114 книг = 1224 «зелёных», по 10.12 за забег
        runs, mora = farming.domain_runs(self.gd, self.family, {G: 9, B: 63, P: 114}, {}, farming.TALENT_DROPS, True)
        self.assertEqual(runs, 121)
        self.assertGreater(mora, 0)

    def test_books_without_alchemy(self):
        runs, mora = farming.domain_runs(self.gd, self.family, {P: 11}, {}, farming.TALENT_DROPS, False)
        self.assertEqual(runs, 50)  # 11 / 0.22
        self.assertEqual(mora, 0)

    def test_spare_lower_tiers_count(self):
        need = {P: 3}
        alone = farming.domain_runs(self.gd, self.family, need, {}, farming.TALENT_DROPS, True)[0]
        self.assertEqual(farming.domain_runs(self.gd, self.family, need, {G: 81}, farming.TALENT_DROPS, True)[0], 0)
        self.assertLess(farming.domain_runs(self.gd, self.family, need, {B: 6}, farming.TALENT_DROPS, True)[0], alone)

    def test_weekly_dream_solvent(self):
        # 18 одного материала: без обмена 18 / 0.8, со Сном мечты лишние меняются на нужный
        self.assertEqual(farming.weekly_claims([18, 0, 0], [0, 0, 0], False), 23)
        self.assertEqual(farming.weekly_claims([18, 0, 0], [0, 0, 0], True), 16)
        self.assertEqual(farming.weekly_claims([6, 6, 6], [0, 0, 0], True), 8)
        self.assertEqual(farming.weekly_claims([0, 0, 0], [0, 0, 0], True), 0)

    def test_boss(self):
        self.assertEqual(farming.boss_claims([46]), 18)
        self.assertEqual(farming.boss_claims([]), 0)


class PlanTest(unittest.TestCase):
    def setUp(self):
        self.gd = make_gd()

    def test_tasks(self):
        res = result({P: 3, BOSS_MAT: 10, W1: 2, GEM: 5, MORA: 200_000}, exp=300_000)
        plan = farming.farm_tasks(self.gd, res)
        kinds = {t.kind: t for t in plan.tasks}
        self.assertEqual(set(kinds), {TALENT, BOSS, WEEKLY, WEALTH, REVELATION})
        self.assertEqual(kinds[TALENT].key, "frosted")
        self.assertEqual(kinds[TALENT].week, 1)
        self.assertEqual(kinds[BOSS].key, "anemohypostasis")
        self.assertEqual(kinds[BOSS].runs, 4)
        self.assertEqual(kinds[WEEKLY].key, "stormterror")
        self.assertEqual(kinds[REVELATION].runs, 3)
        self.assertEqual(plan.skipped, {GEM: 5})  # камни смолой не считаем
        self.assertEqual(kinds[TALENT].uids, ["a"])
        # мора: нехватка + алхимия - то, что выпадет в подземельях и с боссов
        self.assertEqual(kinds[WEALTH].amount, 200_000 + plan.craft_mora - plan.run_mora)
        self.assertGreater(plan.run_mora, 0)

    def test_mora_covered_by_runs(self):
        plan = farming.farm_tasks(self.gd, result({BOSS_MAT: 46, MORA: 1000}))
        self.assertFalse(plan.of(WEALTH))

    def test_schedule_domain_days(self):
        # 30 «Философий» - 27 забегов в Пн/Чт/Вс, по 10 в день при 200 смолы
        plan = farming.farm_tasks(self.gd, result({P: 30}))
        runs = plan.of(TALENT)[0].runs
        self.assertEqual(runs, 27)
        farming.schedule(plan, 200, start_weekday=1)
        self.assertEqual(plan.resin, runs * 20)
        self.assertGreaterEqual(plan.days, 6)  # Вт и Ср закрыто, первые забеги в Чт
        farming.schedule(plan, 200, start_weekday=0)
        fast = plan.days
        self.assertLess(fast, 6)

    def test_condensed_carries_resin(self):
        # отложенная в густую смола позволяет сделать больше в день открытия
        plan = farming.farm_tasks(self.gd, result({P: 30}))
        farming.schedule(plan, 200, start_weekday=1)
        self.assertEqual(plan.days, 6)  # Вт и Ср закрыто, в Чт 25 забегов из отложенного, в Вс остаток
        farming.schedule(plan, 200, start_weekday=1, stock=300)
        self.assertEqual(plan.days, 3)  # с запасом в 300 всё в четверг
        self.assertEqual(plan.stock, 40)  # из запаса - только то, чего не хватило из отложенного за Вт и Ср
        self.assertEqual(plan.of(TALENT)[0].condensed_passes, -(-plan.of(TALENT)[0].runs // 3))

    def test_condensed_counted_from_daily_resin(self):
        # густую никто не вводит: смола закрытых дней сама уходит в неё, но не больше 5 штук (300)
        plan = farming.farm_tasks(self.gd, result({P: 60}))
        farming.schedule(plan, 200, start_weekday=1)
        tue, wed, thu = plan.log[:3]
        self.assertEqual((tue.total, wed.total), (0, 0))
        self.assertEqual(thu.total, 300 + 200)  # отложенное за два дня упёрлось в 300, плюс смола четверга
        self.assertEqual(farming.passes(sum(thu.runs.values())), (8, 0, 1))  # 25 наград: 8 густых и заход

    def test_condensed_not_for_bosses(self):
        plan = farming.farm_tasks(self.gd, result({BOSS_MAT: 26}))
        farming.schedule(plan, 40)
        self.assertEqual(plan.days, plan.of(BOSS)[0].runs)
        self.assertEqual(plan.of(BOSS)[0].condensed_passes, 0)
        farming.schedule(plan, 40, stock=400)  # оригинальную, хрупкую и мимолётную - можно
        self.assertEqual(plan.stock, 400)
        self.assertLess(plan.days, plan.of(BOSS)[0].runs)

    def test_weekly_once_a_week(self):
        plan = farming.farm_tasks(self.gd, result({W1: 8, W2: 8, W3: 8}))
        claims = plan.of(WEEKLY)[0].runs
        farming.schedule(plan, 200, start_weekday=0)
        self.assertEqual(plan.weeks, claims)
        self.assertEqual(plan.days, 0)  # кроме еженедельных ничего нет
        self.assertEqual(plan.total_days, (claims - 1) * 7 + 1)
        self.assertEqual(plan.resin, claims * farming.WEEKLY_RESIN)  # один босс в неделю - всегда со скидкой

    def test_day_log(self):
        # 200 смолы в открытый день - 10 наград в одно подземелье: 3 густых и 1 обычный заход
        plan = farming.farm_tasks(self.gd, result({P: 30}))
        farming.schedule(plan, 200, start_weekday=0)
        first = plan.log[0]
        self.assertEqual((first.weekday, first.runs, first.total), (0, {0: 10}, 200))
        self.assertEqual(plan.log[1].runs, {})  # вторник закрыт - смола копится
        self.assertEqual(sum(sum(d.runs.values()) for d in plan.log), plan.of(TALENT)[0].runs)

    def test_passes(self):
        self.assertEqual(farming.passes(10), (3, 0, 1))
        self.assertEqual(farming.passes(121), (40, 0, 1))
        self.assertEqual(farming.passes(2), (0, 1, 0))
        self.assertEqual(farming.passes(9), (3, 0, 0))

    def test_nothing_to_farm(self):
        plan = farming.resin_plan(self.gd, result({}))
        self.assertEqual((plan.tasks, plan.resin, plan.days), ([], 0, 0))


class BuildTest(unittest.TestCase):
    def test_domains_and_bosses(self):
        en = {
            "materials": {"g": {"id": G, "dropDomainId": 1, "dropDomainName": "Domain of Mastery: Frosted Altar",
                                "daysOfWeek": ["Monday", "Thursday", "Sunday"]}},
            "domains": {"d": {"id": 1, "regionName": "Mondstadt", "entranceName": "Forsaken Rift",
                              "domainType": "UI_ABYSSUS_AVATAR_PROUD"}},
            "enemies": {
                "a": {"id": 5, "name": "Bolteater", "rewardPreview": [{"id": BOSS_MAT}]},
                "b": {"id": 6, "name": "Rimebiter", "rewardPreview": [{"id": BOSS_MAT}]},
                "c": {"id": 7, "name": "Stormterror", "rewardPreview": [{"id": W1}, {"id": W2}, {"id": GEM}]},
            },
        }
        ru = {
            "materials": {"g": {"id": G, "dropDomainName": "Мастерство: Инеевый алтарь"}},
            "domains": {"d": {"id": 1, "regionName": "Мондштадт", "entranceName": "Забытый каньон"}},
            "enemies": {"a": {"id": 5, "name": "Громоглот"}, "b": {"id": 6, "name": "Ледогрыз"},
                        "c": {"id": 7, "name": "Ужас Бури"}},
        }
        domains = build_domains(en, ru)
        self.assertEqual(domains["domainofmasteryfrostedaltar"], {
            "name": "Инеевый алтарь", "name_en": "Frosted Altar", "place": "Забытый каньон",
            "place_en": "Forsaken Rift", "region": "Мондштадт", "region_en": "Mondstadt", "kind": "talent"})
        mats = {str(BOSS_MAT): {"group": "boss"}, str(W1): {"group": "weekly"}, str(W2): {"group": "weekly"},
                str(GEM): {"group": "gem"}}
        bosses = build_bosses(en, ru, mats)
        self.assertEqual(set(bosses), {"bolteater", "stormterror"})
        self.assertEqual(bosses["bolteater"]["name"], "Громоглот / Ледогрыз")  # одинаковый дроп - одна запись
        self.assertEqual(bosses["stormterror"]["drops"], [W1, W2])
        self.assertTrue(bosses["stormterror"]["weekly"])

    def test_released_data(self):
        gd = GameData.load()
        if not gd.domains:
            self.skipTest("база без подземелий")
        book = gd.material(104301)
        self.assertEqual(book.week, 1)
        self.assertEqual(gd.domains[book.domain].kind, "talent")
        self.assertTrue(gd.boss_of[113003].weekly)
        self.assertFalse(gd.boss_of[113001].weekly)


if __name__ == "__main__":
    unittest.main()
