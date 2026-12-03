"""Игровые данные: материалы, рецепты алхимии, персонажи и оружие.

Склеиваются из data/released.json (genshin-db) и data/beta.json (бета с nanoka.cc).
При совпадении id побеждает релиз - бета-запись исчезает сама, когда персонаж выходит.
"""

from __future__ import annotations

import json
from dataclasses import dataclass
from functools import cached_property
from pathlib import Path

from .paths import data_file

MORA = 202
# (id, опыт) - от крупных к мелким
CHARACTER_EXP_ITEMS = ((104003, 20000), (104002, 5000), (104001, 1000))
WEAPON_EXP_ITEMS = ((104013, 10000), (104012, 2000), (104011, 400))

# Порядок и названия групп материалов в интерфейсе
GROUPS = {
    "mora_exp": "Мора и опыт",
    "gem": "Камни возвышения",
    "boss": "Материалы боссов",
    "local": "Диковинки регионов",
    "common": "Материалы с обычных врагов",
    "book": "Книги талантов",
    "weekly": "Материалы еженедельных боссов",
    "crown": "Корона прозрения",
    "weapon": "Материалы возвышения оружия",
    "elite": "Материалы с элитных врагов",
    "other": "Прочее",
}
GROUP_ORDER = {g: i for i, g in enumerate(GROUPS)}

# Дни, когда открыто подземелье (книги талантов и материалы оружия)
WEEKDAYS = {1: "Пн · Чт · Вс", 2: "Вт · Пт · Вс", 3: "Ср · Сб · Вс"}

Cost = tuple[tuple[int, int], ...]


@dataclass(frozen=True)
class Material:
    id: int
    name: str
    name_en: str
    rarity: int
    icon: str
    group: str
    family: int  # id базового материала цепочки крафта
    tier: int  # 0 - базовый, 1 - следующий и т.д.
    sources: tuple[str, ...] = ()
    week: int = 0
    beta: bool = False
    domain: str = ""  # ключ подземелья, где падает (книги и материалы оружия)

    @property
    def sort_key(self) -> tuple:
        return GROUP_ORDER.get(self.group, 99), self.family, self.tier, self.id

    @property
    def weekdays(self) -> str:
        return WEEKDAYS.get(self.week, "")


@dataclass(frozen=True)
class Domain:
    key: str
    name: str
    name_en: str
    place: str  # вход на карте
    place_en: str
    region: str
    region_en: str
    kind: str  # "talent" | "weapon"


@dataclass(frozen=True)
class Boss:
    key: str
    name: str
    name_en: str
    weekly: bool
    drops: tuple[int, ...]


@dataclass(frozen=True)
class Craft:
    result: int
    source: int
    count: int  # сколько source нужно на 1 result
    mora: int  # мора за 1 result


@dataclass(frozen=True)
class Character:
    key: str
    id: int | str
    name: str
    name_en: str
    rarity: int
    element: str
    element_en: str
    weapon: str
    icon: str
    ascension: tuple[Cost, ...]  # [i] - переход с фазы i на i+1
    talents: tuple[tuple[Cost, ...], ...]  # [талант][i] - переход с уровня i+1 на i+2
    talent_names: tuple[str, ...]
    talent_icons: tuple[str, ...]
    beta: bool = False

    kind = "character"

    @property
    def max_phase(self) -> int:
        return len(self.ascension)


@dataclass(frozen=True)
class Weapon:
    key: str
    id: int
    name: str
    name_en: str
    rarity: int
    weapon: str
    icon: str
    ascension: tuple[Cost, ...]
    beta: bool = False

    kind = "weapon"

    @property
    def max_phase(self) -> int:
        return len(self.ascension)


def _cost(rows) -> Cost:
    return tuple((int(mid), int(cnt)) for mid, cnt in rows)


def _material(mid: str, m: dict, week: int) -> Material:
    return Material(
        id=int(mid),
        name=m["name"],
        name_en=m["name_en"],
        rarity=m["rarity"],
        icon=m["icon"],
        group=m["group"],
        family=m["sort"][0],
        tier=m["sort"][1],
        sources=tuple(m.get("sources", ())),
        week=m.get("week") or week,
        beta=m.get("beta", False),
        domain=m.get("domain", ""),
    )


def _character(c: dict) -> Character:
    if "talents_per" in c:
        talents = tuple(tuple(_cost(lv) for lv in t) for t in c["talents_per"])
    else:
        talents = (tuple(_cost(lv) for lv in c["talents"]),) * 3
    return Character(
        key=c["key"],
        id=c["id"],
        name=c["name"],
        name_en=c["name_en"],
        rarity=c["rarity"],
        element=c["element"],
        element_en=c["element_en"],
        weapon=c["weapon"],
        icon=c["icon"],
        ascension=tuple(_cost(p) for p in c["ascension"]),
        talents=talents,
        talent_names=tuple(c["talent_names"]),
        talent_icons=tuple(c["talent_icons"]),
        beta=c.get("beta", False),
    )


def _weapon(w: dict) -> Weapon:
    return Weapon(
        key=w["key"],
        id=w["id"],
        name=w["name"],
        name_en=w["name_en"],
        rarity=w["rarity"],
        weapon=w["weapon"],
        icon=w["icon"],
        ascension=tuple(_cost(p) for p in w["ascension"]),
        beta=w.get("beta", False),
    )


class GameData:
    def __init__(self, released: dict, beta: dict | None = None):
        beta = beta or {}
        weekdays = {int(k): v for k, v in beta.get("weekdays", {}).items()}
        self.meta: dict = dict(released.get("meta", {}))
        self.beta_meta: dict = beta.get("meta", {})

        self.materials: dict[int, Material] = {}
        for source in (released, beta):
            for mid, m in source.get("materials", {}).items():
                if int(mid) not in self.materials:
                    self.materials[int(mid)] = _material(mid, m, weekdays.get(int(mid), 0))

        self.domains: dict[str, Domain] = {}
        self.bosses: dict[str, Boss] = {}
        for source in (released, beta):
            for key, d in source.get("domains", {}).items():
                self.domains.setdefault(key, Domain(
                    key, d["name"], d.get("name_en", d["name"]), d.get("place", ""), d.get("place_en", ""),
                    d.get("region", ""), d.get("region_en", ""), d.get("kind", "talent"),
                ))
            for key, b in source.get("bosses", {}).items():
                self.bosses.setdefault(key, Boss(key, b["name"], b["name_en"], b["weekly"], tuple(b["drops"])))

        self.crafts: dict[int, Craft] = {}
        for source in (released, beta):
            for dst, r in source.get("crafts", {}).items():
                self.crafts.setdefault(int(dst), Craft(int(dst), int(r["from"]), int(r["count"]), int(r["mora"])))

        self.characters: dict[str, Character] = {}
        self.weapons: dict[str, Weapon] = {}
        for source in (released, beta):
            known = {c.id for c in self.characters.values()}
            for c in source.get("characters", []):
                if c["id"] not in known and c["key"] not in self.characters:
                    self.characters[c["key"]] = _character(c)
            known = {w.id for w in self.weapons.values()}
            for w in source.get("weapons", []):
                if w["id"] not in known and w["key"] not in self.weapons:
                    self.weapons[w["key"]] = _weapon(w)

    @classmethod
    def load(cls, released_path: Path | None = None, beta_path: Path | None = None) -> "GameData":
        released_path = released_path or data_file("released.json")
        beta_path = beta_path or data_file("beta.json")
        released = json.loads(Path(released_path).read_text(encoding="utf-8"))
        beta = None
        try:
            beta = json.loads(Path(beta_path).read_text(encoding="utf-8"))
        except (OSError, ValueError):
            pass
        return cls(released, beta)

    @property
    def beta_count(self) -> int:
        return sum(1 for c in self.characters.values() if c.beta) + sum(1 for w in self.weapons.values() if w.beta)

    def character_by_id(self, gid) -> Character | None:
        return next((c for c in self.characters.values() if c.id == gid), None)

    def weapon_by_id(self, gid) -> Weapon | None:
        return next((w for w in self.weapons.values() if w.id == gid), None)

    def material(self, mid: int) -> Material:
        m = self.materials.get(mid)
        if m is None:
            m = Material(mid, f"#{mid}", f"#{mid}", 1, f"UI_ItemIcon_{mid}", "other", mid, 0)
            self.materials[mid] = m
        return m

    @cached_property
    def boss_of(self) -> dict[int, Boss]:
        """Материал босса -> босс, который его роняет."""
        return {mid: b for b in self.bosses.values() for mid in b.drops}

    @cached_property
    def _upgrades(self) -> dict[int, int]:
        """source -> result (во что крафтится материал)."""
        return {c.source: c.result for c in self.crafts.values()}

    def craft_depth(self, mid: int) -> int:
        depth = 0
        while mid in self.crafts:
            mid = self.crafts[mid].source
            depth += 1
        return depth

    def family(self, mid: int) -> list[int]:
        """Вся цепочка крафта, в которую входит материал, от младшего к старшему."""
        while mid in self.crafts:
            mid = self.crafts[mid].source
        chain = [mid]
        while chain[-1] in self._upgrades:
            chain.append(self._upgrades[chain[-1]])
        return chain
