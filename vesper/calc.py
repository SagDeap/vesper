"""Расчёт материалов для прокачки уровня, возвышения и талантов."""

from __future__ import annotations

from collections import Counter
from dataclasses import dataclass, field

from .exp_tables import CHARACTER_EXP, WEAPON_EXP
from .gamedata import MORA, Character, Cost, Weapon

# Максимальный уровень на каждой фазе возвышения (0..6)
LEVEL_CAPS = (20, 40, 50, 60, 70, 80, 90)
# Максимальный уровень таланта на каждой фазе возвышения
TALENT_CAPS = (1, 1, 2, 4, 6, 8, 10)
MAX_TALENT = 10

CHARACTER_MORA_PER_EXP = 5  # 1 мора за 5 опыта персонажа
WEAPON_MORA_PER_EXP = 10  # 1 мора за 10 опыта оружия


def max_level(max_phase: int) -> int:
    return LEVEL_CAPS[max_phase]


def can_ascend(level: int, max_phase: int = 6) -> bool:
    """Можно ли на этом уровне быть «возвышенным» (уровень - потолок фазы)."""
    return level in LEVEL_CAPS[:max_phase]


def ascension_phase(level: int, ascended: bool, max_phase: int = 6) -> int:
    phase = sum(1 for cap in LEVEL_CAPS[:max_phase] if level > cap)
    if ascended and can_ascend(level, max_phase) and level == LEVEL_CAPS[phase]:
        phase += 1
    return phase


def _ceil_div(a: int, b: int) -> int:
    return -(-a // b)


@dataclass
class Requirements:
    materials: Counter = field(default_factory=Counter)  # id -> количество (мора тоже здесь)
    exp: int = 0
    exp_kind: str = "character"  # "character" | "weapon"

    def add(self, cost: Cost) -> None:
        for mid, count in cost:
            self.materials[mid] += count

    def is_empty(self) -> bool:
        return self.exp <= 0 and not any(v > 0 for v in self.materials.values())


def _level_exp(table: tuple[int, ...], cur: int, tgt: int) -> int:
    return sum(table[lvl - 1] for lvl in range(cur, tgt))


def character_requirements(
    char: Character,
    cur_level: int,
    cur_ascended: bool,
    tgt_level: int,
    tgt_ascended: bool,
    talents: list[tuple[int, int]] | tuple = (),
) -> Requirements:
    req = Requirements(exp_kind="character")
    if tgt_level > cur_level:
        req.exp = _level_exp(CHARACTER_EXP, cur_level, tgt_level)
        req.materials[MORA] += _ceil_div(req.exp, CHARACTER_MORA_PER_EXP)

    p0 = ascension_phase(cur_level, cur_ascended, char.max_phase)
    p1 = ascension_phase(tgt_level, tgt_ascended, char.max_phase)
    for phase in range(p0, p1):
        req.add(char.ascension[phase])

    for costs, (cur, tgt) in zip(char.talents, talents):
        for lvl in range(max(cur, 1) + 1, min(tgt, MAX_TALENT) + 1):
            req.add(costs[lvl - 2])
    return req


def weapon_requirements(
    weapon: Weapon,
    cur_level: int,
    cur_ascended: bool,
    tgt_level: int,
    tgt_ascended: bool,
) -> Requirements:
    req = Requirements(exp_kind="weapon")
    tgt_level = min(tgt_level, max_level(weapon.max_phase))
    if tgt_level > cur_level:
        req.exp = _level_exp(WEAPON_EXP[weapon.rarity], cur_level, tgt_level)
        req.materials[MORA] += _ceil_div(req.exp, WEAPON_MORA_PER_EXP)

    p0 = ascension_phase(cur_level, cur_ascended, weapon.max_phase)
    p1 = ascension_phase(tgt_level, tgt_ascended, weapon.max_phase)
    for phase in range(p0, p1):
        req.add(weapon.ascension[phase])
    return req
