"""Карточка прогресса цели для друзей: что на неё попадает. Рисует её ui/share_card.py, это модуль без Qt.

Числа те же, что в «Плане»: склад делится по приоритету, и цель получает остаток после тех, кто выше.
Выключенную цель считаем так, будто она включена на своём месте, иначе карточка вышла бы пустой.
"""

from __future__ import annotations

import math
import re
from dataclasses import dataclass, field

from .allocate import EntryAllocation, allocate, coverage
from .gamedata import CHARACTER_EXP_ITEMS, WEAPON_EXP_ITEMS, GameData
from .storage import PlanEntry, UserState, requirements_for

ART_PREFIXES = {  # иконка -> арт с молитвы
    "character": ("UI_AvatarIcon_", "UI_Gacha_AvatarImg_"),
    "weapon": ("UI_EquipIcon_", "UI_Gacha_EquipIcon_"),
}
BAD_FILE_CHARS = re.compile(r'[<>:"/\\|?*\x00-\x1f]')


@dataclass(frozen=True)
class CardRow:
    icon: str
    rarity: int
    name: str
    have: int  # со склада плюс то, что докрафтится
    need: int
    crafted: int
    missing: int

    @property
    def state(self) -> str:
        return "missing" if self.missing else ("craft" if self.crafted else "ok")


@dataclass
class ShareCard:
    kind: str  # "character" | "weapon"
    name: str
    rarity: int
    icon: str
    art: str  # арт с молитвы; "" - его нет
    element: str  # у оружия пусто
    element_en: str
    weapon: str  # тип оружия
    beta: bool
    goal: str  # «Ур. 1 → 80 · таланты 1/1/1 → 1/8/8»
    coverage: float
    rows: list[CardRow] = field(default_factory=list)


def allocation_for(gd: GameData, state: UserState, entry: PlanEntry) -> EntryAllocation:
    """Что достаётся цели: распределение по всем включённым выше и по ней самой."""
    entries = [e for e in state.plan if e.enabled or e is entry]
    upto = entries[:entries.index(entry) + 1]
    result = allocate(gd, state.inventory, [(e.uid, requirements_for(gd, e)) for e in upto], state.allow_craft)
    return result.entry(entry.uid)


def art_name(kind: str, icon: str) -> str:
    prefix, art = ART_PREFIXES[kind]
    return art + icon.removeprefix(prefix) if icon.startswith(prefix) else ""


def build(gd: GameData, entry: PlanEntry, alloc: EntryAllocation, goal: str) -> ShareCard:
    """goal - цель словами, как на карточке в «Плане» (ui.common.entry_summary)."""
    is_char = entry.kind == "character"
    obj = gd.characters[entry.key] if is_char else gd.weapons[entry.key]
    rows = []
    if alloc.exp:  # опыт - в штуках крупнейшего предмета, как на плашках «Плана»
        mid, value = (CHARACTER_EXP_ITEMS if alloc.exp.kind == "character" else WEAPON_EXP_ITEMS)[0]
        mat = gd.material(mid)
        need, missing = math.ceil(alloc.exp.need / value), math.ceil(alloc.exp.missing / value)
        rows.append(CardRow(mat.icon, mat.rarity, mat.name, need - missing, need, 0, missing))
    for ln in alloc.lines:
        mat = gd.material(ln.material)
        rows.append(CardRow(mat.icon, mat.rarity, mat.name, ln.from_stock + ln.crafted, ln.need, ln.crafted, ln.missing))
    return ShareCard(
        kind=entry.kind,
        name=obj.name,
        rarity=obj.rarity,
        icon=obj.icon,
        art=art_name(entry.kind, obj.icon),
        element=obj.element if is_char else "",
        element_en=obj.element_en if is_char else "",
        weapon=obj.weapon,
        beta=obj.beta,
        goal=goal,
        coverage=coverage(alloc),
        rows=rows,
    )


def image_names(card: ShareCard) -> list[str]:
    """Что скачать до рисования: арт, иконка (на случай, если арта нет) и иконки материалов."""
    return list(dict.fromkeys(n for n in (card.art, card.icon, *(r.icon for r in card.rows)) if n))


def file_name(name: str) -> str:
    """Имя файла по умолчанию: «Vesper - Фурина.png», без символов, которые Windows не пускает в имя."""
    clean = re.sub(r"\s+", " ", BAD_FILE_CHARS.sub("", name)).strip(" .")
    return f"Vesper - {clean}.png" if clean else "Vesper.png"
