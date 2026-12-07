"""Экран «Распределение»: что кому достаётся, что крафтить, что фармить, что останется."""

from __future__ import annotations

from PySide6.QtCore import Qt
from PySide6.QtGui import QGuiApplication
from PySide6.QtWidgets import (
    QFrame,
    QHBoxLayout,
    QScrollArea,
    QSplitter,
    QStackedWidget,
    QVBoxLayout,
    QWidget,
)

from ..allocate import AllocationResult, CraftStep, EntryAllocation
from ..enemies import enemy_names, farm_enemies
from ..gamedata import GameData
from ..i18n import tr
from ..storage import UserState, requirements_for
from .common import (
    build_chips,
    coverage,
    enemy_strip,
    entry_object,
    entry_summary,
    exp_in_items,
    exp_item,
    exp_title,
    material_tooltip,
    page_header,
)
from .icons import IconStore, svg_icon
from .theme import ACCENT, GREEN, MUTED, RED, TEXT, fmt_int
from .widgets import Badge, ElidedLabel, FlowLayout, IconLabel, ProgressBar, Segmented, button, card, clear_layout, label


def scroll_host(spacing: int = 8) -> tuple[QScrollArea, QVBoxLayout]:
    scroll = QScrollArea()
    scroll.setWidgetResizable(True)
    scroll.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)  # строки ужимаются, а не уезжают вбок
    host = QWidget()
    lay = QVBoxLayout(host)
    lay.setContentsMargins(0, 0, 8, 0)
    lay.setSpacing(spacing)
    scroll.setWidget(host)
    return scroll, lay


class Metric(QFrame):
    def __init__(self, caption: str):
        super().__init__()
        self.setObjectName("card")
        lay = QVBoxLayout(self)
        lay.setContentsMargins(18, 14, 18, 14)
        lay.setSpacing(2)
        self.value = label("-", "metricValue")
        self.caption = label(caption, "muted")
        lay.addWidget(self.value)
        lay.addWidget(self.caption)

    def set(self, text: str, color: str = TEXT, caption: str | None = None):
        self.value.setText(text)
        self.value.setStyleSheet(f"color: {color};")
        if caption is not None:
            self.caption.setText(caption)


class ResultTab(QWidget):
    def __init__(self, gd: GameData, state: UserState, icons: IconStore):
        super().__init__()
        self.gd, self.state, self.icons = gd, state, icons
        self._collapsed: set[str] = set()
        self._farm_text = ""
        self._result: AllocationResult | None = None

        lay = QVBoxLayout(self)
        lay.setContentsMargins(28, 24, 28, 20)
        lay.setSpacing(16)
        head, _ = page_header(tr("Распределение"), tr("Как склад делится между целями: по приоритету и с учётом алхимии."))
        lay.addLayout(head)

        metrics = QHBoxLayout()
        metrics.setSpacing(12)
        self.m_total = Metric(tr("целей в расчёте"))
        self.m_done = Metric(tr("полностью обеспечены"))
        self.m_missing = Metric(tr("видов не хватает"))
        self.m_crafts = Metric(tr("крафтов"))
        for m in (self.m_total, self.m_done, self.m_missing, self.m_crafts):
            metrics.addWidget(m)
        lay.addLayout(metrics)

        split = QSplitter(Qt.Orientation.Horizontal)
        split.setHandleWidth(14)
        lay.addWidget(split, 1)

        entries_scroll, self.entries_layout = scroll_host(12)
        split.addWidget(entries_scroll)

        side, side_lay = card(14, 10)
        top = QHBoxLayout()
        self.segment = Segmented([tr("Крафт"), tr("Фарм"), tr("Останется")])
        top.addWidget(self.segment)
        top.addStretch(1)
        self.copy = button("", "ghost", svg_icon("copy", MUTED), tr("Скопировать список фарма"))
        self.copy.clicked.connect(lambda: QGuiApplication.clipboard().setText(self._farm_text))
        top.addWidget(self.copy)
        side_lay.addLayout(top)
        self.side_note = label("", "faint", wrap=True)
        side_lay.addWidget(self.side_note)
        self.stack = QStackedWidget()
        self.lists = []
        for _ in range(3):
            scroll, l = scroll_host(6)
            self.stack.addWidget(scroll)
            self.lists.append(l)
        side_lay.addWidget(self.stack, 1)
        split.addWidget(side)
        split.setSizes([760, 460])
        self.segment.changed.connect(self._on_segment)
        self._on_segment(0)

    def _on_segment(self, idx: int):
        self.stack.setCurrentIndex(idx)
        self.copy.setVisible(idx == 1)
        self.side_note.setText((
            tr("Алхимия 3 → 1. Внутри цепочки идите по порядку: сначала младшие ступени."),
            tr("Чего не хватит на весь план, даже со складом и крафтом."),
            tr("Что останется на складе после прокачки всех целей."),
        )[idx])

    # --- построение

    def show_result(self, result: AllocationResult):
        self._result = result
        self._fill_entries(result)
        self._fill_crafts(result)
        self._fill_farm(result)
        self._fill_leftover(result)

        total = len(result.entries)
        done = sum(1 for e in result.entries if e.complete)
        kinds = len(result.missing) + len([v for v in result.missing_exp.values() if v])
        craft_mora = sum(s.mora for s in result.crafts)
        self.m_total.set(str(total))
        self.m_done.set(f"{done}/{total}" if total else "-", GREEN if total and done == total else TEXT)
        self.m_missing.set(str(kinds), RED if kinds else GREEN)
        self.m_crafts.set(
            str(len(result.crafts)),
            ACCENT if result.crafts else TEXT,
            (tr("крафтов · {n} моры", n=fmt_int(craft_mora)) if craft_mora else tr("крафтов"))
            + ("" if self.state.allow_craft else " " + tr("(алхимия выключена)")),
        )

    def _row(self, layout: QVBoxLayout, mid: int, title: str, subtitle: str | QWidget, value: str, value_color: str,
             tooltip: str = "", icon_name: str | None = None, rarity: int | None = None) -> None:
        mat = self.gd.material(mid)
        row = QFrame()
        row.setObjectName("row")
        h = QHBoxLayout(row)
        h.setContentsMargins(10, 8, 12, 8)
        h.setSpacing(10)
        icon = IconLabel(self.icons, 40)
        icon.set_icon(icon_name or mat.icon, mat.rarity if rarity is None else rarity)
        h.addWidget(icon)
        texts = QVBoxLayout()
        texts.setSpacing(0)
        t = ElidedLabel(title)
        t.setStyleSheet("font-weight: 600;")
        texts.addWidget(t)
        if isinstance(subtitle, QWidget):
            texts.addWidget(subtitle)
        elif subtitle:
            texts.addWidget(ElidedLabel(subtitle, "faint"))
        h.addLayout(texts, 1)
        v = label(value)
        v.setStyleSheet(f"color: {value_color}; font-weight: 700; font-size: 11pt;")
        h.addWidget(v)
        row.setToolTip(tooltip or material_tooltip(self.gd, mid))
        layout.addWidget(row)

    def _entry_card(self, pos: int, alloc: EntryAllocation) -> QFrame | None:
        entry = self.state.entry(alloc.uid)
        if entry is None:
            return None
        obj = entry_object(self.gd, entry)
        frame, lay = card(16, 10)
        head = QHBoxLayout()
        head.setSpacing(12)
        icon = IconLabel(self.icons, 52)
        icon.set_icon(obj.icon, obj.rarity)
        head.addWidget(icon)
        texts = QVBoxLayout()
        texts.setSpacing(2)
        name_row = QHBoxLayout()
        name_row.setSpacing(8)
        name = label(f"{pos}. {obj.name}")
        name.setStyleSheet("font-weight: 600; font-size: 11.5pt;")
        name_row.addWidget(name)
        if obj.beta:
            name_row.addWidget(Badge(tr("БЕТА"), ACCENT, solid=True))
        name_row.addStretch(1)
        texts.addLayout(name_row)
        texts.addWidget(label(entry_summary(self.gd, self.state, entry), "muted"))
        head.addLayout(texts, 1)
        if alloc.complete:
            head.addWidget(Badge(tr("✓ всё есть"), GREEN))
        else:
            head.addWidget(Badge(tr("не хватает: {n}", n=alloc.missing_count), RED))
        collapsed = alloc.uid in self._collapsed
        toggle = button("", "ghost", svg_icon("down" if collapsed else "up", MUTED), tr("Свернуть / развернуть"))
        head.addWidget(toggle)
        lay.addLayout(head)

        cov = coverage(alloc)
        bar_row = QHBoxLayout()
        bar = ProgressBar(6)
        bar.set_value(cov)
        bar_row.addWidget(bar, 1)
        pct = label("100%" if alloc.complete else f"{round(cov * 100)}%", "muted")
        bar_row.addWidget(pct)
        lay.addLayout(bar_row)

        chips_host = QWidget()
        flow = FlowLayout(chips_host)
        for chip in build_chips(self.gd, self.icons, requirements_for(self.gd, entry), alloc):
            flow.addWidget(chip)
        lay.addWidget(chips_host)  # сначала в карточку: setVisible у виджета без родителя открывает отдельное окно
        chips_host.setVisible(not collapsed)

        def flip():
            if alloc.uid in self._collapsed:
                self._collapsed.discard(alloc.uid)
            else:
                self._collapsed.add(alloc.uid)
            hidden = alloc.uid in self._collapsed
            chips_host.setVisible(not hidden)
            toggle.setIcon(svg_icon("down" if hidden else "up", MUTED))

        toggle.clicked.connect(flip)
        return frame

    def _fill_entries(self, result: AllocationResult):
        clear_layout(self.entries_layout)
        if not result.entries:
            empty, el = card(40)
            el.addWidget(label(tr("Нет целей в расчёте"), "h2"), alignment=Qt.AlignmentFlag.AlignHCenter)
            el.addWidget(label(tr("Добавьте персонажей или оружие на экране «План»."), "muted"),
                         alignment=Qt.AlignmentFlag.AlignHCenter)
            self.entries_layout.addWidget(empty)
        for pos, alloc in enumerate(result.entries, 1):
            if frame := self._entry_card(pos, alloc):
                self.entries_layout.addWidget(frame)
        self.entries_layout.addStretch(1)

    def _craft_chain(self, steps: list[CraftStep]) -> QFrame:
        """Одна цепочка алхимии: 2★ → 3★ → 4★ и шаги по порядку."""
        row = QFrame()
        row.setObjectName("row")
        v = QVBoxLayout(row)
        v.setContentsMargins(12, 10, 12, 10)
        v.setSpacing(6)
        tiers = list(dict.fromkeys([steps[0].source] + [s.result for s in steps]))
        head = QHBoxLayout()
        head.setSpacing(6)
        for i, mid in enumerate(tiers):
            if i:
                head.addWidget(label("→", "muted"))
            mat = self.gd.material(mid)
            icon = IconLabel(self.icons, 34)
            icon.set_icon(mat.icon, mat.rarity)
            icon.setToolTip(material_tooltip(self.gd, mid))
            head.addWidget(icon)
        head.addStretch(1)
        mora = sum(s.mora for s in steps)
        if mora:
            head.addWidget(label(tr("{n} моры", n=fmt_int(mora)), "faint"))
        v.addLayout(head)
        for i, s in enumerate(steps, 1):
            src, dst = self.gd.material(s.source), self.gd.material(s.result)
            v.addWidget(label(
                f"<span style='color:{MUTED}'>{i}.</span> {fmt_int(s.source_used)} × {src.name} "
                f"<span style='color:{MUTED}'>→</span> <b style='color:{ACCENT}'>{fmt_int(s.count)} × {dst.name}</b>",
                wrap=True,
            ))
        return row

    def _fill_crafts(self, result: AllocationResult):
        lay = self.lists[0]
        clear_layout(lay)
        if not result.crafts:
            lay.addWidget(label(tr("Крафт не нужен") if self.state.allow_craft else tr("Алхимия выключена"), "muted"))
        chains: dict[int, list[CraftStep]] = {}
        for step in result.crafts:  # уже по порядку: младшие ступени раньше
            chains.setdefault(self.gd.family(step.result)[0], []).append(step)
        for base in sorted(chains, key=lambda m: self.gd.material(m).sort_key):
            lay.addWidget(self._craft_chain(chains[base]))
        lay.addStretch(1)

    def _fill_farm(self, result: AllocationResult):
        lay = self.lists[1]
        clear_layout(lay)
        lines = []
        for kind, exp in result.missing_exp.items():
            if exp <= 0:
                continue
            mid, _ = exp_item(kind)
            self._row(lay, mid, exp_title(kind), exp_in_items(self.gd, kind, exp), fmt_int(exp), RED)
            lines.append(f"{exp_title(kind)}: {fmt_int(exp)} ({exp_in_items(self.gd, kind, exp)})")
        for mid in sorted(result.missing, key=lambda m: self.gd.material(m).sort_key):
            mat = self.gd.material(mid)
            n = result.missing[mid]
            enemies = farm_enemies(self.gd, mid)
            if enemies:  # с кого фармить - вместо голого текста источника
                sub = enemy_strip(self.icons, enemies)
            else:
                sub = mat.weekdays or (mat.sources[0] if mat.sources else (tr("бета") if mat.beta else ""))
            self._row(lay, mid, mat.name, sub, fmt_int(n), RED, material_tooltip(self.gd, mid, enemies=True))
            where = mat.weekdays or enemy_names(enemies)
            lines.append(f"{mat.name}: {fmt_int(n)}" + (f" ({where})" if where else ""))
        if not lines:
            lay.addWidget(label(tr("Всего хватает!") if result.entries else "-", "muted"))
        lay.addStretch(1)
        self._farm_text = "\n".join(lines)

    def _fill_leftover(self, result: AllocationResult):
        lay = self.lists[2]
        clear_layout(lay)
        for mid in sorted(result.leftover, key=lambda m: self.gd.material(m).sort_key):
            mat = self.gd.material(mid)
            self._row(lay, mid, mat.name, "", fmt_int(result.leftover[mid]), MUTED)
        if not result.leftover:
            lay.addWidget(label(tr("Склад будет пуст"), "muted"))
        lay.addStretch(1)
