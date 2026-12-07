"""Импорт склада и прогресса из файла формата GOOD.

GOOD (Genshin Open Object Description) выгружают встроенный импорт из игры (vesper-capture),
Irminsul (перехват пакетов игры), Inventory Kamera (сканирование экрана) и другие инструменты. Ключи
в нём - английские названия без пробелов и знаков: «Hero's Wit» -> «HerosWit», «Traveler» + стихия ->
«TravelerAnemo». Сопоставляем по тем же названиям из базы, сравнивая только буквы и цифры.
Наш помощник дополнительно пишет materialIds (количества по игровым id): если они есть, материалы
берём по ним, потому что у некоторых предметов в игре совпадают английские имена.

Хрупкая и мимолётная смола в базе материалов не лежат (для прокачки не нужны), но идут в запас смолы
на «Сегодня»: их количества переносятся в UserState.
"""

from __future__ import annotations

import re
from dataclasses import dataclass, field

from .calc import MAX_TALENT, ascension_phase, can_ascend, max_level
from .gamedata import MORA, GameData
from .i18n import tr
from .storage import PlanEntry, UserState


def good_slug(name: str) -> str:
    return re.sub(r"[^a-z0-9]", "", name.lower())


# поле UserState -> (id в игре, ключ GOOD)
RESIN_ITEMS = {"fragile_resin": (107009, "FragileResin"), "transient_resin": (107012, "TransientResin")}


@dataclass
class GoodCharacter:
    key: str
    level: int
    ascension: int
    talents: tuple[int, int, int]


@dataclass
class GoodWeapon:
    key: str
    level: int
    ascension: int
    location: str | None  # наш ключ персонажа, на котором оружие


@dataclass
class GoodImport:
    source: str
    materials: dict[int, int] = field(default_factory=dict)
    characters: dict[str, GoodCharacter] = field(default_factory=dict)
    weapons: list[GoodWeapon] = field(default_factory=list)
    skipped_materials: list[str] = field(default_factory=list)  # не нужны для прокачки или нет в базе
    skipped_characters: list[str] = field(default_factory=list)
    resin: dict[str, int] = field(default_factory=dict)  # хрупкая и мимолётная смола: поле UserState -> штук


@dataclass
class PlanUpdate:
    entry: PlanEntry
    level: int
    ascended: bool
    talents: tuple[int, int, int] | None  # для оружия None


def _int(value, default: int = 0) -> int:
    try:
        return max(0, int(value))
    except (TypeError, ValueError):
        return default


def parse_good(gd: GameData, data) -> GoodImport:
    if not isinstance(data, dict) or str(data.get("format", "")).upper() != "GOOD":
        raise ValueError(tr("Это не похоже на экспорт GOOD: в данных нет поля \"format\": \"GOOD\"."))

    materials = {}
    for m in sorted(gd.materials.values(), key=lambda m: m.beta):  # при совпадении имён - релизный материал
        materials.setdefault(good_slug(m.name_en), m.id)
    characters = {good_slug(c.name_en): c.key for c in gd.characters.values()}
    for c in gd.characters.values():
        characters.setdefault(good_slug(c.key), c.key)
    weapons = {good_slug(w.name_en): w.key for w in gd.weapons.values()}

    result = GoodImport(source=str(data.get("source", "")) or tr("неизвестно"))
    by_id = data.get("materialIds")
    if isinstance(by_id, dict) and by_id:
        resin_ids = {gid: attr for attr, (gid, _) in RESIN_ITEMS.items()}
        result.resin = dict.fromkeys(RESIN_ITEMS, 0)  # у нашего помощника склад целиком: нет предмета - ноль
        for key, count in by_id.items():
            mid = _int(key, -1)
            if mid in gd.materials:
                result.materials[mid] = _int(count)
            elif mid in resin_ids:
                result.resin[resin_ids[mid]] = _int(count)
            else:
                result.skipped_materials.append(str(key))
    else:
        resin_keys = {good_slug(key): attr for attr, (_, key) in RESIN_ITEMS.items()}
        for key, count in (data.get("materials") or {}).items():
            mid = materials.get(good_slug(key))
            if mid is not None:
                result.materials[mid] = _int(count)
            elif good_slug(key) in resin_keys:  # другие программы могут не выгружать смолу вовсе: нет - не трогаем
                result.resin[resin_keys[good_slug(key)]] = _int(count)
            else:
                result.skipped_materials.append(key)

    for c in data.get("characters") or []:
        key = characters.get(good_slug(str(c.get("key", ""))))
        if key is None:
            result.skipped_characters.append(str(c.get("key", "")))
            continue
        t = c.get("talent") or {}
        result.characters[key] = GoodCharacter(
            key=key,
            level=_int(c.get("level"), 1) or 1,
            ascension=_int(c.get("ascension")),
            talents=tuple(min(MAX_TALENT, max(1, _int(t.get(n), 1))) for n in ("auto", "skill", "burst")),
        )

    for w in data.get("weapons") or []:
        key = weapons.get(good_slug(str(w.get("key", ""))))
        if key is None:
            continue
        location = characters.get(good_slug(str(w.get("location") or ""))) if w.get("location") else None
        result.weapons.append(GoodWeapon(key, _int(w.get("level"), 1) or 1, _int(w.get("ascension")), location))
    return result


def _level_state(level: int, ascension: int, max_phase: int) -> tuple[int, bool]:
    level = min(max(level, 1), max_level(max_phase))
    ascended = can_ascend(level, max_phase) and ascension > ascension_phase(level, False, max_phase)
    return level, ascended


def plan_updates(gd: GameData, state: UserState, imp: GoodImport) -> list[PlanUpdate]:
    """Какие цели плана получат новый текущий уровень/таланты (без изменения состояния)."""
    updates = []
    for entry in state.plan:
        if entry.kind == "character":
            gc = imp.characters.get(entry.key)
            if gc is None:
                continue
            level, asc = _level_state(gc.level, gc.ascension, gd.characters[entry.key].max_phase)
            updates.append(PlanUpdate(entry, level, asc, gc.talents))
        else:
            candidates = [w for w in imp.weapons if w.key == entry.key]
            if not candidates:
                continue
            owner = state.entry(entry.owner)
            on_owner = [w for w in candidates if owner and w.location == owner.key]
            gw = max(on_owner or candidates, key=lambda w: (w.level, w.ascension))
            level, asc = _level_state(gw.level, gw.ascension, gd.weapons[entry.key].max_phase)
            updates.append(PlanUpdate(entry, level, asc, None))
    return updates


@dataclass
class ApplyReport:
    materials: int = 0
    zeroed: int = 0
    kept_mora: bool = False
    plan_updated: int = 0
    resin: dict[str, int] = field(default_factory=dict)  # что записали в запас смолы


def apply_good(gd: GameData, state: UserState, imp: GoodImport, replace_inventory: bool = True,
               update_plan: bool = True) -> ApplyReport:
    report = ApplyReport(materials=len(imp.materials))
    if replace_inventory:
        keep = {}
        if MORA not in imp.materials and MORA in state.inventory:  # некоторые экспорты не пишут мору
            keep[MORA] = state.inventory[MORA]
            report.kept_mora = True
        report.zeroed = sum(1 for mid, n in state.inventory.items() if n and mid not in imp.materials and mid not in keep)
        state.inventory.clear()
        state.inventory.update(keep)
    for mid, n in imp.materials.items():
        if n > 0:
            state.inventory[mid] = n
        else:
            state.inventory.pop(mid, None)
    for attr, n in imp.resin.items():  # смола в экспорте - всегда то, что в игре сейчас, и при слиянии тоже
        setattr(state, attr, n)
    report.resin = dict(imp.resin)

    if update_plan:
        for upd in plan_updates(gd, state, imp):
            e = upd.entry
            max_phase = (gd.characters if e.kind == "character" else gd.weapons)[e.key].max_phase
            e.cur_level, e.cur_ascended = upd.level, upd.ascended
            cur = (e.cur_level, ascension_phase(e.cur_level, e.cur_ascended, max_phase))
            tgt = (e.tgt_level, ascension_phase(e.tgt_level, e.tgt_ascended, max_phase))
            if tgt < cur:  # цель не может быть ниже текущего
                e.tgt_level, e.tgt_ascended = e.cur_level, e.cur_ascended
            if upd.talents is not None:
                e.talents = [[c, max(c, t[1])] for c, t in zip(upd.talents, e.talents)]
            report.plan_updated += 1
    return report
