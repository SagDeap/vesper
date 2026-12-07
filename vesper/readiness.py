"""«Успеваете ли»: хватит ли смолы нафармить цель плана к началу её молитвы.

Даты молитв берутся из ленты, которую скачала вкладка «События» (timeline.banner_dates): сеть отсюда не трогаем,
нет ленты - нет и значков. У беты дата примерная, по графику версий. Дни фарма считает тот же план по дням,
что и на «Сегодня» (farming.resin_plan), только для этой цели и всех, кто выше по приоритету: им материалы
достаются первыми, и фармить за них тоже придётся раньше.
"""

from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime

from . import farming, timeline
from .allocate import allocate
from .gamedata import GameData
from .storage import UserState, requirements_for
from .timeline import BannerDate, Feed


@dataclass
class Readiness:
    date: BannerDate
    need: int  # сколько дней фармить эту цель вместе со всеми выше, с еженедельными боссами
    days: int  # сколько дней до неё без еженедельных боссов
    left: int  # сколько игровых дней есть до начала молитвы, а если она уже идёт - до конца
    started: bool  # молитва уже идёт

    @property
    def short(self) -> int:
        """На сколько дней не успеваете (0 - успеваете)."""
        return max(0, self.need - self.left)

    @property
    def deadline(self) -> datetime:
        return self.date.end if self.started and self.date.end else self.date.start


def compute(gd: GameData, state: UserState, feed: Feed | None, now: datetime) -> dict[str, Readiness]:
    """uid цели -> успевает ли она к своей молитве. Только включённые цели, у которых известна дата."""
    if feed is None:
        return {}
    dates = timeline.banner_dates(feed, gd, now)
    entries = [e for e in state.plan if e.enabled]
    if not any((e.kind, e.key) in dates for e in entries):
        return {}
    reqs = [(e.uid, requirements_for(gd, e)) for e in entries]
    weekday = farming.server_weekday(state.server, now)
    out = {}
    for i, entry in enumerate(entries):
        if (date := dates.get((entry.kind, entry.key))) is None:
            continue
        result = allocate(gd, state.inventory, reqs[:i + 1], state.allow_craft)
        plan = farming.resin_plan(gd, result, state.allow_craft, state.resin_per_day, weekday, state.resin_stock)
        started = date.start <= now
        deadline = date.end if started and date.end else date.start
        out[entry.uid] = Readiness(date, plan.total_days, plan.days,
                                   farming.days_until(state.server, now, deadline), started)
    return out
