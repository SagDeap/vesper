"""Игровые данные: материалы, рецепты алхимии, персонажи и оружие.

Склеиваются из data/released.json (genshin-db) и data/beta.json (бета с nanoka.cc).
При совпадении id побеждает релиз - бета-запись исчезает сама, когда персонаж выходит.

Названия берутся на языке интерфейса (i18n.language() в момент загрузки): поле name - то, что
показываем, name_en - всегда английское (по нему сопоставляется импорт GOOD). Поменялся язык -
базу нужно загрузить заново.
"""

from __future__ import annotations

import json
from dataclasses import dataclass
from functools import cached_property
from pathlib import Path

from .i18n import EN, N_, language, tr
from .paths import BUNDLED_DATA_DIR, data_file

MORA = 202
# (id, опыт) - от крупных к мелким
CHARACTER_EXP_ITEMS = ((104003, 20000), (104002, 5000), (104001, 1000))
WEAPON_EXP_ITEMS = ((104013, 10000), (104012, 2000), (104011, 400))

# Порядок и названия групп материалов в интерфейсе (переводит tr() при показе)
GROUPS = {
    "mora_exp": N_("Мора и опыт"),
    "gem": N_("Камни возвышения"),
    "boss": N_("Материалы боссов"),
    "local": N_("Диковинки регионов"),
    "common": N_("Материалы с обычных врагов"),
    "book": N_("Книги талантов"),
    "weekly": N_("Материалы еженедельных боссов"),
    "crown": N_("Корона прозрения"),
    "weapon": N_("Материалы возвышения оружия"),
    "elite": N_("Материалы с элитных врагов"),
    "other": N_("Прочее"),
}
GROUP_ORDER = {g: i for i, g in enumerate(GROUPS)}

# Дни, когда открыто подземелье (книги талантов и материалы оружия)
WEEKDAYS = {1: N_("Пн · Чт · Вс"), 2: N_("Вт · Пт · Вс"), 3: N_("Ср · Сб · Вс")}
# Тип оружия по-английски, если в базе старого формата его нет (см. RELEASED_SCHEMA)
WEAPON_EN = {
    "WEAPON_SWORD_ONE_HAND": "Sword",
    "WEAPON_CLAYMORE": "Claymore",
    "WEAPON_POLE": "Polearm",
    "WEAPON_BOW": "Bow",
    "WEAPON_CATALYST": "Catalyst",
}
# Формат released.json: 2 - добавлены английские таланты, источники добычи и тип оружия; 3 - враги и их дроп
RELEASED_SCHEMA = 3

Cost = tuple[tuple[int, int], ...]


@dataclass(frozen=True)
class Material:
    id: int
    name: str  # на языке интерфейса, как и sources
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
        return tr(WEEKDAYS[self.week]) if self.week in WEEKDAYS else ""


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
class Enemy:
    """Обычный враг или элитка - запись архива: разновидности (хиличурл-боец, гренадёр…) роняют одно и то же."""
    key: str
    name: str  # на языке интерфейса, как и family и members
    name_en: str
    icon: str
    elite: bool
    family: str  # раздел архива: «Хиличурлы», «Автоматоны»…
    drops: tuple[tuple[int, float], ...]  # (материал, сколько в среднем за победу; 0 - неизвестно)
    members: tuple[str, ...] = ()

    def drops_item(self, mid: int) -> bool:
        return any(m == mid for m, _ in self.drops)

    def rate(self, mid: int) -> float:
        return next((n for m, n in self.drops if m == mid), 0.0)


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
    element: str  # стихия и тип оружия - на языке интерфейса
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


def _material(mid: str, m: dict, week: int, en: bool) -> Material:
    return Material(
        id=int(mid),
        name=m["name_en"] if en else m["name"],
        name_en=m["name_en"],
        rarity=m["rarity"],
        icon=m["icon"],
        group=m["group"],
        family=m["sort"][0],
        tier=m["sort"][1],
        sources=tuple(m.get("sources_en" if en else "sources", ())),
        week=m.get("week") or week,
        beta=m.get("beta", False),
        domain=m.get("domain", ""),
    )


def _weapon_type(d: dict, en: bool) -> str:
    if not en:
        return d["weapon"]
    return d.get("weapon_en") or WEAPON_EN.get(d.get("weapon_type", ""), d.get("weapon_type", ""))


def _character(c: dict, en: bool) -> Character:
    if "talents_per" in c:
        talents = tuple(tuple(_cost(lv) for lv in t) for t in c["talents_per"])
    else:
        talents = (tuple(_cost(lv) for lv in c["talents"]),) * 3
    # в базе старого формата английских талантов нет: пусто, тогда экран подпишет их «Normal Attack» и т.п.
    talent_names = (c.get("talent_names_en") or ("",) * 3) if en else c["talent_names"]
    return Character(
        key=c["key"],
        id=c["id"],
        name=c["name_en"] if en else c["name"],
        name_en=c["name_en"],
        rarity=c["rarity"],
        element=c["element_en"] if en else c["element"],
        element_en=c["element_en"],
        weapon=_weapon_type(c, en),
        icon=c["icon"],
        ascension=tuple(_cost(p) for p in c["ascension"]),
        talents=talents,
        talent_names=tuple(talent_names),
        talent_icons=tuple(c["talent_icons"]),
        beta=c.get("beta", False),
    )


def _weapon(w: dict, en: bool) -> Weapon:
    return Weapon(
        key=w["key"],
        id=w["id"],
        name=w["name_en"] if en else w["name"],
        name_en=w["name_en"],
        rarity=w["rarity"],
        weapon=_weapon_type(w, en),
        icon=w["icon"],
        ascension=tuple(_cost(p) for p in w["ascension"]),
        beta=w.get("beta", False),
    )


def _version(text: str) -> tuple[int, ...]:
    return tuple(int(x) for x in text.split(".") if x.isdigit())


def _load_released() -> dict:
    """Обновлённая база. Но если она старого формата (без английских талантов и источников), а во вшитой
    та же версия genshin-db или новее, - вшитая. Более новую обновлённую не меняем на старую вшитую:
    в ней могут быть персонажи из плана, которых во вшитой ещё нет."""
    path = data_file("released.json")
    released = json.loads(path.read_text(encoding="utf-8"))
    bundled_path = BUNDLED_DATA_DIR / "released.json"
    if released.get("meta", {}).get("schema", 1) >= RELEASED_SCHEMA or path == bundled_path:
        return released
    try:
        bundled = json.loads(bundled_path.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return released
    meta, fresh = released.get("meta", {}), bundled.get("meta", {})
    if fresh.get("schema", 1) >= RELEASED_SCHEMA and _version(fresh.get("genshin_db", "")) >= _version(meta.get("genshin_db", "")):
        return bundled
    return released


class GameData:
    def __init__(self, released: dict, beta: dict | None = None, lang: str | None = None):
        beta = beta or {}
        self.lang = lang or language()
        en = self.lang == EN
        weekdays = {int(k): v for k, v in beta.get("weekdays", {}).items()}
        self.meta: dict = dict(released.get("meta", {}))
        self.beta_meta: dict = beta.get("meta", {})

        self.materials: dict[int, Material] = {}
        for source in (released, beta):
            for mid, m in source.get("materials", {}).items():
                if int(mid) not in self.materials:
                    self.materials[int(mid)] = _material(mid, m, weekdays.get(int(mid), 0), en)

        self.domains: dict[str, Domain] = {}
        self.bosses: dict[str, Boss] = {}
        for source in (released, beta):
            for key, d in source.get("domains", {}).items():
                name_en, place_en, region_en = d.get("name_en", d["name"]), d.get("place_en", ""), d.get("region_en", "")
                self.domains.setdefault(key, Domain(
                    key, name_en if en else d["name"], name_en, place_en if en else d.get("place", ""), place_en,
                    region_en if en else d.get("region", ""), region_en, d.get("kind", "talent"),
                ))
            for key, b in source.get("bosses", {}).items():
                name = b["name_en"] if en else b["name"]
                self.bosses.setdefault(key, Boss(key, name, b["name_en"], b["weekly"], tuple(b["drops"])))

        self.enemies: dict[str, Enemy] = {}
        for source in (released, beta):
            for key, e in source.get("enemies", {}).items():
                self.enemies.setdefault(key, Enemy(
                    key, e["name_en"] if en else e["name"], e["name_en"], e.get("icon", ""), e.get("elite", False),
                    e.get("family_en", "") if en else e.get("family", ""),
                    tuple((int(mid), float(n)) for mid, n in e["drops"]),
                    tuple(e.get("members_en" if en else "members", ())),
                ))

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
                    self.characters[c["key"]] = _character(c, en)
            known = {w.id for w in self.weapons.values()}
            for w in source.get("weapons", []):
                if w["id"] not in known and w["key"] not in self.weapons:
                    self.weapons[w["key"]] = _weapon(w, en)

    @classmethod
    def load(cls, released_path: Path | None = None, beta_path: Path | None = None,
             lang: str | None = None) -> "GameData":
        """lang - язык названий, по умолчанию язык интерфейса."""
        beta_path = beta_path or data_file("beta.json")
        if released_path:
            released = json.loads(Path(released_path).read_text(encoding="utf-8"))
        else:
            released = _load_released()
        beta = None
        try:
            beta = json.loads(Path(beta_path).read_text(encoding="utf-8"))
        except (OSError, ValueError):
            pass
        return cls(released, beta, lang)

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
    def enemies_of(self) -> dict[int, tuple[Enemy, ...]]:
        """Материал -> враги, которые его роняют (без порядка; лучших первыми ставит enemies.farm_enemies)."""
        found: dict[int, list[Enemy]] = {}
        for e in self.enemies.values():
            for mid, _ in e.drops:
                found.setdefault(mid, []).append(e)
        return {mid: tuple(lst) for mid, lst in found.items()}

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
