"""Что фармить сегодня и сколько это смолы.

Книги и материалы оружия падают в подземельях, которые открыты по дням недели (в воскресенье - все).
День на сервере меняется в 04:00 по серверному времени. Недостающее берётся из распределения
(то же, что в «Распределение» → «Фарм») и переводится в забеги: подземелья, боссы, еженедельные
боссы, цветы богатства (мора) и откровения (опыт персонажа). Выпадения средние, поэтому это оценка.
"""

from __future__ import annotations

import math
from collections import defaultdict
from dataclasses import dataclass, field
from datetime import datetime, timedelta, timezone

from .allocate import AllocationResult
from .gamedata import MORA, GameData
from .i18n import N_

# --- серверы и дни

SERVERS = {  # ключ -> (название, часовой пояс сервера относительно UTC); названия переводит tr() при показе
    "eu": (N_("Европа"), 1),
    "asia": (N_("Азия"), 8),
    "america": (N_("Америка"), -5),
    "tw": ("TW, HK, MO", 8),
}
DEFAULT_SERVER = "eu"
RESET_HOUR = 4
WEEKDAYS = (N_("понедельник"), N_("вторник"), N_("среда"), N_("четверг"), N_("пятница"), N_("суббота"),
            N_("воскресенье"))
WEEKDAYS_SHORT = (N_("Пн"), N_("Вт"), N_("Ср"), N_("Чт"), N_("Пт"), N_("Сб"), N_("Вс"))


def server_weekday(server: str, now: datetime | None = None) -> int:
    """Какой сейчас день на сервере (0 - понедельник). Новый день начинается в 04:00 по серверу."""
    now = now or datetime.now(timezone.utc)
    offset = SERVERS.get(server, SERVERS[DEFAULT_SERVER])[1]
    return (now.astimezone(timezone.utc) + timedelta(hours=offset - RESET_HOUR)).weekday()


def day_start(server: str, now: datetime | None = None) -> datetime:
    """Когда начался текущий день на сервере (04:00 по серверу), в UTC."""
    now = (now or datetime.now(timezone.utc)).astimezone(timezone.utc)
    shift = timedelta(hours=SERVERS.get(server, SERVERS[DEFAULT_SERVER])[1] - RESET_HOUR)
    day = (now + shift).date()
    return datetime(day.year, day.month, day.day, tzinfo=timezone.utc) - shift


def days_until(server: str, now: datetime, when: datetime) -> int:
    """Сколько игровых дней, начиная с сегодняшнего, есть на фарм до when. Последний день считается,
    если when застаёт больше его половины: молитва после обновления в 06:00 по UTC+8 на Европе
    начинается в 23:00, и весь этот день ещё можно фармить."""
    return max(0, math.floor((when - day_start(server, now)) / timedelta(days=1) + 0.5))


def is_open(week: int, weekday: int) -> bool:
    """Открыто ли подземелье материала с группой дней week (1 - Пн/Чт, 2 - Вт/Пт, 3 - Ср/Сб)."""
    return weekday == 6 or weekday % 3 == week - 1


# --- выпадения за один забег: 8 уровень мира, подземелья IV ступени
# Средние взяты из Snap Hutao (MaterialDropDistribution, MIT): книги - 10.12 «зелёных» за забег,
# материалы оружия - 16.708, обычный босс - 2.56 материала, еженедельный - 2.4, цветок богатства -
# 60 000 моры, откровения - 122 500 опыта; моры за забег: 2375, 2200, 6000 и 8100.
# По ступеням книги - 2.2 / 1.98 / 0.22 (BitTopup, ровно те же 10.12). Для оружия разбивки по ступеням
# не нашли: подобрана под 16.7 «зелёных», важна только без алхимии. Сон мечты - 33% с еженедельного.
TALENT_DROPS = (2.2, 1.98, 0.22)
WEAPON_DROPS = (2.2, 1.98, 0.59, 0.12)
BOSS_DROP = 2.56
WEEKLY_DROP = 2.4
DREAM_SOLVENT = 0.33
WEALTH_MORA = 60_000
REVELATION_EXP = 122_500

DOMAIN_RESIN = 20
BOSS_RESIN = 40
LEY_RESIN = 20
WEEKLY_RESIN, WEEKLY_RESIN_FULL, WEEKLY_DISCOUNTS = 30, 60, 3  # первые три еженедельных за неделю - со скидкой
RESIN_PER_DAY = 200
# Густая смола (с 6.0): 60 оригинальной, до 5 штук, за проход подземелья или цветка берёт 3 награды.
# За 40 оригинальной там же можно взять 2 награды. Смолы на награду уходит столько же, меньше проходов.
# На боссов густую тратить нельзя. Хрупкая и мимолётная восстанавливают по 60 оригинальной.
# Густую игрок не вводит: выгоднее всего переводить в неё всё, что идёт на подземелья и цветы (passes),
# и откладывать в неё смолу, которую сегодня некуда потратить (CARRY_LIMIT в schedule).
CONDENSED_RESIN, CONDENSED_MAX, CONDENSED_CLAIMS = 60, 5, 3
FRAGILE_RESIN = 60
CARRY_LIMIT = CONDENSED_RESIN * CONDENSED_MAX  # смолу, которую сегодня некуда потратить, откладывают в густую
MAX_DAYS = 20_000

TALENT, WEAPON, BOSS, WEEKLY, WEALTH, REVELATION = "talent", "weapon", "boss", "weekly", "wealth", "revelation"
KINDS = (TALENT, WEAPON, BOSS, WEEKLY, WEALTH, REVELATION)
RESIN_COST = {TALENT: DOMAIN_RESIN, WEAPON: DOMAIN_RESIN, BOSS: BOSS_RESIN, WEEKLY: WEEKLY_RESIN_FULL,
              WEALTH: LEY_RESIN, REVELATION: LEY_RESIN}
RUN_MORA = {TALENT: 2375, WEAPON: 2200, BOSS: 6000, WEEKLY: 8100}  # мора, которая падает попутно
CONDENSED_OK = {TALENT, WEAPON, WEALTH, REVELATION}  # где можно тратить густую смолу


@dataclass
class FarmTask:
    kind: str
    key: str  # подземелье или босс ("" - неизвестен, например бета)
    missing: dict[int, int]  # чего не хватает по плану: материал -> сколько
    runs: int
    amount: int = 0  # у цветов: сколько моры или опыта персонажа не хватает
    week: int = 0  # дни подземелья
    family: int = 0  # младшая ступень цепочки (подземелья)
    uids: list[str] = field(default_factory=list)  # цели, которым это нужно, по приоритету
    resin: int = 0  # сколько смолы уйдёт (считает план по дням, у еженедельных - со скидкой)

    @property
    def cost(self) -> int:
        return RESIN_COST[self.kind]

    @property
    def condensed_passes(self) -> int:
        """Сколько проходов, если брать по 3 награды густой смолой (0 - для боссов нельзя)."""
        return math.ceil(self.runs / CONDENSED_CLAIMS) if self.kind in CONDENSED_OK else 0


@dataclass
class DayPlan:
    weekday: int
    runs: dict[int, int] = field(default_factory=dict)  # номер задачи -> сколько наград (у еженедельных - раз)
    resin: dict[int, int] = field(default_factory=dict)  # номер задачи -> смола

    @property
    def total(self) -> int:
        return sum(self.resin.values())


@dataclass
class ResinPlan:
    tasks: list[FarmTask]
    resin: int  # вся смола, у еженедельных - со скидкой
    days: int  # за сколько дней закончится всё, кроме еженедельных боссов (их тянет лимит раз в неделю)
    weeks: int  # еженедельного босса можно бить раз в неделю: столько недель уйдёт на самого нужного
    resin_per_day: int
    skipped: dict[int, int]  # смолой не добыть (враги, диковинки, камни): материал -> сколько
    skipped_exp: dict[str, int]  # опыт оружия: руда не падает за смолу
    craft_mora: int  # мора на алхимию из того, что нафармите (входит в цветы богатства)
    run_mora: int = 0  # мора, которая выпадет в подземельях и с боссов (вычтена из цветов богатства)
    days_resin: int = 0  # смола, потраченная за эти days дней
    total_days: int = 0  # с еженедельными боссами
    stock: int = 0  # смола из запаса (оригинальная, хрупкая, мимолётная), которая пошла в дело
    log: list[DayPlan] = field(default_factory=list)  # что делать в каждый день, начиная с сегодняшнего

    def of(self, kind: str) -> list[FarmTask]:
        return [t for t in self.tasks if t.kind == kind]

    def runs(self, kind: str) -> int:
        return sum(t.runs for t in self.of(kind))

    def resin_of(self, kind: str) -> int:
        return sum(t.resin for t in self.of(kind))

    def domains_on(self, weekday: int) -> list[FarmTask]:
        return [t for t in self.tasks if t.kind in (TALENT, WEAPON) and is_open(t.week, weekday)]


# --- сколько забегов

def _search(ok, cap: int = 1_000_000) -> int:
    """Наименьшее r >= 0, при котором ok(r) истинно (ok монотонна). Если не выходит и при cap - cap."""
    if ok(0):
        return 0
    hi = 1
    while not ok(hi):
        if hi >= cap:
            return cap
        hi *= 2
    lo = hi // 2
    while hi - lo > 1:
        mid = (lo + hi) // 2
        if ok(mid):
            hi = mid
        else:
            lo = mid
    return hi


def _chain_short(r: int, need: list[int], have: list[int], drops: tuple[float, ...], craft_mora: list[int],
                 allow_craft: bool) -> tuple[float, float]:
    """Сверху вниз: нехватку ступени крафтим из младшей (3 -> 1). Возвращает (чего не хватит, мора на крафт)."""
    extra = mora = 0.0
    for t in reversed(range(len(need))):
        short = need[t] + extra - have[t] - r * (drops[t] if t < len(drops) else 0.0)
        if short <= 1e-9:
            extra = 0.0
            continue
        if t == 0 or not allow_craft:
            return short, mora
        mora += short * craft_mora[t]
        extra = 3 * short
    return 0.0, mora


def domain_runs(gd: GameData, family: list[int], missing: dict[int, int], spare: dict[int, int],
                drops: tuple[float, ...], allow_craft: bool) -> tuple[int, int]:
    """Сколько забегов в подземелье закроют нехватку цепочки и сколько моры уйдёт на её алхимию."""
    need = [missing.get(m, 0) for m in family]
    have = [spare.get(m, 0) for m in family]
    craft_mora = [gd.crafts[m].mora if m in gd.crafts else 0 for m in family]
    runs = _search(lambda r: _chain_short(r, need, have, drops, craft_mora, allow_craft)[0] <= 1e-9)
    return runs, math.ceil(_chain_short(runs, need, have, drops, craft_mora, allow_craft)[1])


def weekly_claims(need: list[int], spare: list[int], allow_craft: bool) -> int:
    """Сколько раз бить еженедельного босса. Материал выпадает случайно из его трёх, а Сном мечты
    (1 сон + 1 лишний материал того же босса -> 1 нужный) лишнее меняется на нужное."""
    per = WEEKLY_DROP / max(3, len(need))

    def ok(r: int) -> bool:
        short = sum(max(0.0, n - per * r) for n in need)
        if not allow_craft:
            return short <= 1e-9
        surplus = sum(max(0.0, per * r - n) for n in need) + sum(spare)
        return short <= min(DREAM_SOLVENT * r, surplus) + 1e-9

    return _search(ok)


def boss_claims(need: list[int]) -> int:
    per = BOSS_DROP / max(1, len(need))  # у Ледяной сюиты два материала, считаем, что падает поровну
    return max((math.ceil(n / per - 1e-9) for n in need), default=0)


# --- задачи

def farm_tasks(gd: GameData, result: AllocationResult, allow_craft: bool = True) -> ResinPlan:
    """Все задачи фарма по результату распределения (без плана по дням: см. schedule)."""
    who: dict[int | str, list[str]] = defaultdict(list)
    for e in result.entries:
        for ln in e.lines:
            if ln.missing:
                who[ln.material].append(e.uid)
        if e.exp and e.exp.missing:
            who[e.exp.kind].append(e.uid)

    families: dict[int, dict[int, int]] = defaultdict(dict)
    bosses: dict[str, dict[int, int]] = defaultdict(dict)
    weeklies: dict[str, dict[int, int]] = defaultdict(dict)
    skipped: dict[int, int] = {}
    for mid, n in result.missing.items():
        if mid == MORA or n <= 0:
            continue
        mat = gd.material(mid)
        boss = gd.boss_of.get(mid)
        if mat.group in ("book", "weapon") and mat.week:
            families[gd.family(mid)[0]][mid] = n
        elif mat.group == "boss":
            bosses[boss.key if boss else f"#{mid}"][mid] = n
        elif mat.group == "weekly":
            weeklies[boss.key if boss else f"#{mid}"][mid] = n
        else:
            skipped[mid] = n

    def uids(mids) -> list[str]:
        wanted = {u for m in mids for u in who[m]}
        return [e.uid for e in result.entries if e.uid in wanted]

    tasks: list[FarmTask] = []
    craft_mora = 0
    for base, missing in families.items():
        family = gd.family(base)
        top = gd.material(family[-1])
        kind = TALENT if top.group == "book" else WEAPON
        runs, mora = domain_runs(gd, family, missing, result.leftover,
                                 TALENT_DROPS if kind == TALENT else WEAPON_DROPS, allow_craft)
        craft_mora += mora
        domain = next((gd.material(m).domain for m in family if gd.material(m).domain), "")
        tasks.append(FarmTask(kind, domain, missing, runs, week=top.week, family=base, uids=uids(missing)))

    for key, missing in bosses.items():
        boss = gd.bosses.get(key)
        drops = boss.drops if boss else tuple(missing)
        tasks.append(FarmTask(BOSS, key if boss else "", missing, boss_claims([missing.get(m, 0) for m in drops]),
                              uids=uids(missing)))

    for key, missing in weeklies.items():
        boss = gd.bosses.get(key)
        drops = boss.drops if boss else tuple(missing)
        claims = weekly_claims([missing.get(m, 0) for m in drops], [result.leftover.get(m, 0) for m in drops],
                               allow_craft and boss is not None)
        tasks.append(FarmTask(WEEKLY, key if boss else "", missing, claims, uids=uids(missing)))

    run_mora = sum(t.runs * RUN_MORA.get(t.kind, 0) for t in tasks)
    mora = result.missing.get(MORA, 0) + craft_mora - run_mora
    if mora > 0:
        tasks.append(FarmTask(WEALTH, "", {MORA: mora}, math.ceil(mora / WEALTH_MORA), amount=mora, uids=uids([MORA])))
    exp = result.missing_exp.get("character", 0)
    if exp > 0:
        tasks.append(FarmTask(REVELATION, "", {}, math.ceil(exp / REVELATION_EXP), amount=exp,
                              uids=uids(["character"])))

    order = {k: i for i, k in enumerate(KINDS)}
    tasks.sort(key=lambda t: (order[t.kind], -t.runs, t.key))
    skipped_exp = {k: v for k, v in result.missing_exp.items() if k != "character" and v > 0}
    weeks = max((t.runs for t in tasks if t.kind == WEEKLY), default=0)
    return ResinPlan(tasks, 0, 0, weeks, 0, skipped, skipped_exp, craft_mora, run_mora)


# --- по дням

def passes(rewards: int) -> tuple[int, int, int]:
    """Награды подземелья или цветка проходами: (густой по 3, за 40 смолы по 2, обычных по 1).
    200 смолы в день - 10 наград - это 3 густых и 1 обычный заход."""
    condensed, rest = divmod(rewards, CONDENSED_CLAIMS)
    return condensed, int(rest == 2), int(rest == 1)


def schedule(plan: ResinPlan, resin_per_day: int = RESIN_PER_DAY, start_weekday: int = 0,
             stock: int = 0) -> ResinPlan:
    """Раскладывает забеги по дням: сначала то, что ограничено (еженедельные боссы - раз в неделю,
    подземелья - в свои дни), остаток смолы - на боссов и цветы. Заполняет resin и дни.

    stock - смола в запасе, которую можно тратить на что угодно (оригинальная сейчас, хрупкая, мимолётная).
    Густую считать не нужно: смола, которую сегодня некуда деть, откладывается в неё сама (до 5 штук,
    это 300 смолы сверх сегодняшней), а награды подземелий и цветов берутся ею по 3 за проход (passes)."""
    resin_per_day = max(1, resin_per_day)
    left = [t.runs for t in plan.tasks]
    for t in plan.tasks:
        t.resin = 0
    weekly = [i for i, t in enumerate(plan.tasks) if t.kind == WEEKLY]
    domains = [i for i, t in enumerate(plan.tasks) if t.kind in (TALENT, WEAPON)]
    anytime = [i for i, t in enumerate(plan.tasks) if t.kind in (BOSS, REVELATION, WEALTH)]

    free = start = max(0, stock)

    def can_pay(cost: int) -> bool:
        return budget + free >= cost

    def spend(i: int, cost: int) -> None:
        nonlocal budget, free
        left[i] -= 1
        plan.tasks[i].resin += cost
        today_plan.runs[i] = today_plan.runs.get(i, 0) + 1
        today_plan.resin[i] = today_plan.resin.get(i, 0) + cost
        used = min(budget, cost)
        budget -= used
        free -= cost - used

    budget = end = end_resin = 0
    beaten: set[int] = set()
    discounts = 0
    day = 0
    rest = domains + anytime
    plan.log = []
    while any(left) and day < MAX_DAYS:
        weekday = (start_weekday + day) % 7
        if weekday == 0 and day:  # еженедельные боссы обновляются в понедельник
            beaten.clear()
            discounts = 0
        today_plan = DayPlan(weekday)
        plan.log.append(today_plan)
        budget = min(budget, CARRY_LIMIT) + resin_per_day
        for i in sorted(weekly, key=lambda i: -left[i]):
            cost = WEEKLY_RESIN if discounts < WEEKLY_DISCOUNTS else WEEKLY_RESIN_FULL
            if left[i] and i not in beaten and can_pay(cost):
                spend(i, cost)
                beaten.add(i)
                discounts += 1
        today = [i for i in domains if is_open(plan.tasks[i].week, weekday)]
        for group in (today, anytime):  # добиваем одно место, пока хватает смолы: так меньше проходов
            for i in sorted(group, key=lambda i: -left[i]):
                while left[i] and can_pay(plan.tasks[i].cost):
                    spend(i, plan.tasks[i].cost)
        day += 1
        if rest and not end and not any(left[i] for i in rest):
            end, end_resin = day, sum(t.resin for t in plan.tasks)
    plan.resin = sum(t.resin for t in plan.tasks)
    plan.total_days = day
    plan.days = (end or day) if rest else 0
    plan.days_resin = end_resin
    plan.resin_per_day = resin_per_day
    plan.stock = start - free
    return plan


def resin_plan(gd: GameData, result: AllocationResult, allow_craft: bool = True,
               resin_per_day: int = RESIN_PER_DAY, start_weekday: int = 0,
               stock: int = 0) -> ResinPlan:
    return schedule(farm_tasks(gd, result, allow_craft), resin_per_day, start_weekday, stock)
