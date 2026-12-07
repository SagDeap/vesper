"""Подписи, плашки материалов и шапки страниц, общие для нескольких экранов."""

from __future__ import annotations

from PySide6.QtWidgets import QHBoxLayout, QVBoxLayout, QWidget

from ..allocate import EntryAllocation
from ..calc import Requirements
from ..enemies import farm_enemies
from ..gamedata import CHARACTER_EXP_ITEMS, MORA, WEAPON_EXP_ITEMS, Character, Enemy, GameData, Weapon
from ..i18n import tr
from ..storage import PlanEntry, UserState
from .icons import IconStore
from .theme import BLUE, ELEMENT_COLORS, GREEN, MUTED, RED, fmt_int, fmt_short
from .widgets import IconStrip, MaterialChip, label

MEMBERS_SHOWN = 8  # сколько разновидностей врага перечислять в подсказке


def entry_object(gd: GameData, entry: PlanEntry) -> Character | Weapon:
    return gd.characters[entry.key] if entry.kind == "character" else gd.weapons[entry.key]


def level_text(level: int, ascended: bool) -> str:
    return f"{level}+" if ascended else str(level)


def entry_summary(gd: GameData, state: UserState, entry: PlanEntry) -> str:
    parts = [tr("Ур. {cur} → {tgt}", cur=level_text(entry.cur_level, entry.cur_ascended),
                tgt=level_text(entry.tgt_level, entry.tgt_ascended))]
    if entry.kind == "character" and entry.talents:
        cur = "/".join(str(t[0]) for t in entry.talents)
        tgt = "/".join(str(t[1]) for t in entry.talents)
        parts.append(tr("таланты {cur} → {tgt}", cur=cur, tgt=tgt))
    if entry.kind == "weapon" and (owner := state.entry(entry.owner)) and owner.key in gd.characters:
        parts.append(tr("для: {name}", name=gd.characters[owner.key].name))
    return " · ".join(parts)


def element_color(obj: Character | Weapon) -> str:
    return ELEMENT_COLORS.get(getattr(obj, "element_en", ""), MUTED)


def exp_item(kind: str) -> tuple[int, int]:
    """Крупнейший предмет опыта: (id, сколько опыта даёт)."""
    return (CHARACTER_EXP_ITEMS if kind == "character" else WEAPON_EXP_ITEMS)[0]


def exp_title(kind: str) -> str:
    return tr("Опыт персонажа") if kind == "character" else tr("Опыт оружия")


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


def enemy_title(e: Enemy) -> str:
    return e.name + (" · " + tr("элитный враг") if e.elite else "")


def enemy_tooltip(e: Enemy) -> str:
    tip = enemy_title(e) + (f"\n{e.family}" if e.family else "")
    kinds = [m for m in e.members if m != e.name]
    if kinds:
        shown = MEMBERS_SHOWN if len(kinds) > MEMBERS_SHOWN + 1 else len(kinds)
        tip += "\n\n" + tr("Разновидности:") + "\n• " + "\n• ".join(kinds[:shown])
        if len(kinds) > shown:
            tip += "\n" + tr("и ещё {n}", n=len(kinds) - shown)
    return tip


def enemy_strip(icons: IconStore, enemies: list[Enemy], limit: int = 3) -> QWidget:
    """С кого фармить: иконки первых врагов с именами, остальные - числом «+2» (полный список в подсказке)."""
    return IconStrip(icons, [(e.icon, 0, e.name, enemy_tooltip(e)) for e in enemies], limit)


def material_tooltip(gd: GameData, mid: int, enemies: bool = False) -> str:
    """Название и где добыть. enemies - ещё и с кого фармить (для материалов с обычных врагов и элиток)."""
    mat = gd.material(mid)
    tip = mat.name if mat.name == mat.name_en else f"{mat.name}\n{mat.name_en}"
    if mat.beta:
        tip += "\n" + tr("(бета)")
    if mat.weekdays:
        tip += "\n" + tr("Подземелье: {days}", days=mat.weekdays)
    if enemies and (found := farm_enemies(gd, mid)):
        tip += "\n\n" + tr("С кого фармить:") + "".join("\n• " + enemy_title(e) for e in found)
    if mat.sources:
        tip += "\n\n" + tr("Где добыть:") + "\n• " + "\n• ".join(mat.sources)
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
            tip += "\n\n" + tr("Со склада: {items}", items=items_used_text(gd, alloc.exp.items_used))
            if alloc.exp.missing:
                tip += "\n" + tr("Не хватает: {n} ({items})", n=fmt_int(alloc.exp.missing),
                                 items=exp_in_items(gd, req.exp_kind, alloc.exp.missing))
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
            tip += "\n\n" + tr("Нужно: {n}", n=fmt_int(line.need)) + "\n" + tr("Со склада: {items}", items=fmt_int(line.from_stock))
            if mid == MORA and alloc.craft_mora:
                tip += "\n" + tr("(в т.ч. на крафт: {n})", n=fmt_int(alloc.craft_mora))
            if line.crafted:
                tip += "\n" + tr("Скрафтить: {n}", n=fmt_int(line.crafted))
                family = gd.family(mid)
                for s in alloc.crafts:
                    if s.result in family and family.index(s.result) <= family.index(mid):
                        tip += (f"\n   • {fmt_int(s.source_used)} × {gd.material(s.source).name}"
                                f" → {fmt_int(s.count)} × {gd.material(s.result).name}")
            if line.missing:
                tip += "\n" + tr("Не хватает: {n}", n=fmt_int(line.missing))
                status, color = f"−{fmt_short(line.missing)}", RED
            elif line.crafted:
                status, color = tr("+{n} крафт", n=fmt_short(line.crafted)), BLUE
            else:
                status, color = "✓", GREEN
        else:
            tip += "\n\n" + tr("Нужно: {n}", n=fmt_int(need))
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
