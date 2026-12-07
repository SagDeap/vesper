"""Где фармить материалы с обычных врагов и элиток: кто их роняет и с кого выгоднее.

Смолу обычные враги не тратят, поэтому здесь только «у кого», без оценки смолы. Выпадение - среднее
за победу из genshin-db (rewardPreview у врага), по нему враги и сравниваются.
"""

from __future__ import annotations

from collections import defaultdict

from .gamedata import Enemy, GameData
from .i18n import tr


def drop_rate(gd: GameData, enemy: Enemy, mid: int) -> float:
    """Сколько mid в среднем выходит с одной победы, если младшие ступени скрафтить (3 → 1)."""
    chain = gd.family(mid)
    rate, worth = 0.0, 1.0  # worth - сколько нужной ступени даёт одна штука текущей
    for i in range(chain.index(mid), -1, -1):
        rate += enemy.rate(chain[i]) * worth
        if i:
            worth /= gd.crafts[chain[i]].count
    return rate


def main_family(gd: GameData, enemy: Enemy) -> int:
    """Основной дроп врага - цепочка, которой падает больше всего: у митачурла это рога, а не маски."""
    totals: dict[int, float] = defaultdict(float)
    for mid, n in enemy.drops:
        totals[gd.family(mid)[0]] += n
    return max(totals, key=lambda base: (totals[base], -base))


def farm_enemies(gd: GameData, mid: int) -> list[Enemy]:
    """Враги, с которых падает материал или младшие ступени его цепочки, лучшие сначала: кто роняет
    саму нужную ступень, для кого это основной дроп (маски - хиличурлы, а не митачурлы), у кого больше падает."""
    chain = gd.family(mid)
    found: dict[str, Enemy] = {}
    for m in chain[:chain.index(mid) + 1]:
        for e in gd.enemies_of.get(m, ()):
            found.setdefault(e.key, e)
    base = chain[0]
    return sorted(found.values(), key=lambda e: (
        not e.drops_item(mid), main_family(gd, e) != base, -drop_rate(gd, e, mid), e.name))


def enemy_names(enemies: list[Enemy], limit: int = 3) -> str:
    """«Хиличурл, Митачурл, Лавачурл и ещё 2» - для текста фарм-листа."""
    text = ", ".join(e.name for e in enemies[:limit])
    if len(enemies) > limit:
        text += " " + tr("и ещё {n}", n=len(enemies) - limit)
    return text
