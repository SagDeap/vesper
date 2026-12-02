"""Подписи, плашки материалов и шапки страниц, общие для нескольких экранов."""

from __future__ import annotations

from PySide6.QtWidgets import QHBoxLayout, QVBoxLayout, QWidget

from ..allocate import EntryAllocation
from ..calc import Requirements
from ..gamedata import CHARACTER_EXP_ITEMS, MORA, WEAPON_EXP_ITEMS, Character, GameData, Weapon
from ..storage import PlanEntry, UserState
from .icons import IconStore
from .theme import BLUE, ELEMENT_COLORS, GREEN, MUTED, RED, fmt_int, fmt_short
from .widgets import MaterialChip, label


def entry_object(gd: GameData, entry: PlanEntry) -> Character | Weapon:
    return gd.characters[entry.key] if entry.kind == "character" else gd.weapons[entry.key]


def level_text(level: int, ascended: bool) -> str:
    return f"{level}+" if ascended else str(level)


def entry_summary(gd: GameData, state: UserState, entry: PlanEntry) -> str:
    parts = [f"Ур. {level_text(entry.cur_level, entry.cur_ascended)} → {level_text(entry.tgt_level, entry.tgt_ascended)}"]
    if entry.kind == "character" and entry.talents:
        cur = "/".join(str(t[0]) for t in entry.talents)
        tgt = "/".join(str(t[1]) for t in entry.talents)
        parts.append(f"таланты {cur} → {tgt}")
    if entry.kind == "weapon" and (owner := state.entry(entry.owner)) and owner.key in gd.characters:
        parts.append(f"для: {gd.characters[owner.key].name}")
    return " · ".join(parts)


def element_color(obj: Character | Weapon) -> str:
    return ELEMENT_COLORS.get(getattr(obj, "element_en", ""), MUTED)


def exp_item(kind: str) -> tuple[int, int]:
    """Крупнейший предмет опыта: (id, сколько опыта даёт)."""
    return (CHARACTER_EXP_ITEMS if kind == "character" else WEAPON_EXP_ITEMS)[0]


def exp_title(kind: str) -> str:
    return "Опыт персонажа" if kind == "character" else "Опыт оружия"


def exp_in_items(gd: GameData, kind: str, exp: int) -> str:
    mid, value = exp_item(kind)
    return f"≈ {fmt_int(-(-exp // value))} × {gd.material(mid).name}"


def items_used_text(gd: GameData, items: dict[int, int]) -> str:
    return ", ".join(f"{fmt_int(n)} × {gd.material(mid).name}" for mid, n in items.items()) or "-"


def coverage(alloc: EntryAllocation | None) -> float:
    """Доля обеспеченности цели: среднее по позициям (опыт - одна позиция)."""
    if alloc is None:
        return 0.0
    parts = [min(1.0, (ln.from_stock + ln.crafted) / ln.need) for ln in alloc.lines if ln.need]
    if alloc.exp and alloc.exp.need:
        parts.append(min(1.0, alloc.exp.covered / alloc.exp.need))
    return sum(parts) / len(parts) if parts else 1.0


def material_tooltip(gd: GameData, mid: int) -> str:
    mat = gd.material(mid)
    tip = mat.name if mat.name == mat.name_en else f"{mat.name}\n{mat.name_en}"
    if mat.beta:
        tip += "\n(бета)"
    if mat.weekdays:
        tip += f"\nПодземелье: {mat.weekdays}"
    if mat.sources:
        tip += "\n\nГде добыть:\n• " + "\n• ".join(mat.sources)
    return tip


def build_chips(gd: GameData, icons: IconStore, req: Requirements, alloc: EntryAllocation | None) -> list[QWidget]:
    """Плашки «что нужно» для цели; со статусом, если есть результат распределения."""
    chips: list[QWidget] = []
    if req.exp:
        mid, value = exp_item(req.exp_kind)
        mat = gd.material(mid)
        tip = f"{exp_title(req.exp_kind)}: {fmt_int(req.exp)}\n{exp_in_items(gd, req.exp_kind, req.exp)}"
        status, color = "", ""
        if alloc and alloc.exp:
            tip += f"\n\nСо склада: {items_used_text(gd, alloc.exp.items_used)}"
            if alloc.exp.missing:
                tip += f"\nНе хватает: {fmt_int(alloc.exp.missing)} ({exp_in_items(gd, req.exp_kind, alloc.exp.missing)})"
                status, color = f"−≈{fmt_short(-(-alloc.exp.missing // value))}", RED
            else:
                status, color = "✓", GREEN
        chips.append(MaterialChip(icons, mat.icon, mat.rarity, f"≈{fmt_short(-(-req.exp // value))}", tip, status, color))

    for mid in sorted(req.materials, key=lambda m: gd.material(m).sort_key):
        need = req.materials[mid]
        if need <= 0:
            continue
        mat = gd.material(mid)
        line = alloc.line(mid) if alloc else None
        tip = material_tooltip(gd, mid)
        status, color = "", ""
        if line:
            tip += f"\n\nНужно: {fmt_int(line.need)}\nСо склада: {fmt_int(line.from_stock)}"
            if mid == MORA and alloc.craft_mora:
                tip += f"\n(в т.ч. на крафт: {fmt_int(alloc.craft_mora)})"
            if line.crafted:
                tip += f"\nСкрафтить: {fmt_int(line.crafted)}"
                family = gd.family(mid)
                for s in alloc.crafts:
                    if s.result in family and family.index(s.result) <= family.index(mid):
                        tip += (f"\n   • {fmt_int(s.source_used)} × {gd.material(s.source).name}"
                                f" → {fmt_int(s.count)} × {gd.material(s.result).name}")
            if line.missing:
                tip += f"\nНе хватает: {fmt_int(line.missing)}"
                status, color = f"−{fmt_short(line.missing)}", RED
            elif line.crafted:
                status, color = f"+{fmt_short(line.crafted)} крафт", BLUE
            else:
                status, color = "✓", GREEN
        else:
            tip += f"\n\nНужно: {fmt_int(need)}"
        shown = line.need if line else need
        chips.append(MaterialChip(icons, mat.icon, mat.rarity, fmt_short(shown), tip, status, color))
    return chips


def page_header(title: str, subtitle: str) -> tuple[QHBoxLayout, QHBoxLayout]:
    """Шапка страницы: заголовок слева, место под действия справа (второй элемент)."""
    row = QHBoxLayout()
    row.setSpacing(12)
    texts = QVBoxLayout()
    texts.setSpacing(2)
    texts.addWidget(label(title, "h1"))
    texts.addWidget(label(subtitle, "muted"))
    row.addLayout(texts, 1)
    actions = QHBoxLayout()
    actions.setSpacing(8)
    row.addLayout(actions)
    return row, actions
