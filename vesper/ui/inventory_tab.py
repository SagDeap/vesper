"""Экран «Склад»: сколько материалов есть сейчас."""

from __future__ import annotations

from collections import defaultdict

from PySide6.QtCore import Qt, Signal
from PySide6.QtWidgets import QFrame, QHBoxLayout, QLineEdit, QMessageBox, QScrollArea, QVBoxLayout, QWidget

from ..gamedata import GROUPS, MORA, GameData, Material
from ..i18n import tr
from ..storage import UserState
from .common import exp_in_items, exp_title, material_tooltip, page_header
from .icons import IconStore, svg_icon
from .theme import FAINT, GREEN, MUTED, ORANGE, fmt_int, fmt_short
from .widgets import FlowLayout, IconLabel, Segmented, SpinBox, button, label


class InventoryCell(QFrame):
    def __init__(self, gd: GameData, mat: Material, icons: IconStore, value: int, on_change):
        super().__init__()
        self.mat = mat
        self.setObjectName("chip")
        self.setFixedWidth(150 if mat.id == MORA else 116)
        self.setToolTip(material_tooltip(gd, mat.id, enemies=True))

        lay = QVBoxLayout(self)
        lay.setContentsMargins(8, 10, 8, 8)
        lay.setSpacing(4)
        top = QHBoxLayout()
        top.addStretch(1)
        icon = IconLabel(icons, 58)
        icon.set_icon(mat.icon, mat.rarity)
        top.addWidget(icon)
        top.addStretch(1)
        lay.addLayout(top)

        name = label(mat.name, wrap=True)
        name.setAlignment(Qt.AlignmentFlag.AlignHCenter | Qt.AlignmentFlag.AlignTop)
        name.setStyleSheet("font-size: 8.5pt;")
        name.setFixedHeight(name.fontMetrics().lineSpacing() * 3 + 2)
        lay.addWidget(name)
        if mat.weekdays:
            days = label(mat.weekdays, "faint")
            days.setAlignment(Qt.AlignmentFlag.AlignCenter)
            lay.addWidget(days)

        self.spin = SpinBox(0, 2_000_000_000 if mat.id == MORA else 999_999)
        self.spin.setObjectName("invSpin")
        self.spin.setValue(value)
        self.spin.valueChanged.connect(lambda v: on_change(mat.id, v))
        lay.addWidget(self.spin)

        self.need = label(" ")
        self.need.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self.need.setStyleSheet(f"font-size: 8.5pt; color: {FAINT};")
        lay.addWidget(self.need)
        self._search = f"{mat.name} {mat.name_en}".lower()

    def set_need(self, need: int):
        if need <= 0:
            self.need.setText(" ")
            return
        enough = self.spin.value() >= need
        self.need.setText(f"✓ {fmt_short(need)}" if enough else tr("нужно {n}", n=fmt_short(need)))
        self.need.setStyleSheet(f"font-size: 8.5pt; font-weight: 600; color: {GREEN if enough else ORANGE};")

    def matches(self, text: str) -> bool:
        return not text or text in self._search


class InventoryTab(QWidget):
    changed = Signal()
    import_requested = Signal()

    def __init__(self, gd: GameData, state: UserState, icons: IconStore):
        super().__init__()
        self.gd, self.state, self.icons = gd, state, icons
        self._needs: dict[int, int] = {}
        self._relevant: set[int] = set()

        lay = QVBoxLayout(self)
        lay.setContentsMargins(28, 24, 28, 20)
        lay.setSpacing(16)
        head, actions = page_header(tr("Склад"), tr("Сколько у вас сейчас материалов. Всё сохраняется само."))
        reset = button(tr("Обнулить"), "ghost", svg_icon("trash", MUTED))
        reset.clicked.connect(self._reset)
        actions.addWidget(reset)
        import_btn = button(tr("Импорт из игры"), "primary", svg_icon("download", "#ffffff"),
                            tr("Забрать склад, уровни персонажей и мору прямо из игры или из файла GOOD"))
        import_btn.clicked.connect(self.import_requested.emit)
        actions.addWidget(import_btn)
        lay.addLayout(head)
        self.live_note = label(tr("Склад живой: правки руками заменит игра."), "muted")
        lay.addWidget(self.live_note)
        self.live_note.setVisible(False)

        bar = QHBoxLayout()
        bar.setSpacing(10)
        self.mode = Segmented([tr("Нужное для плана"), tr("Все материалы")])
        self.mode.changed.connect(lambda _: self._apply_filter())
        bar.addWidget(self.mode)
        self.search = QLineEdit()
        self.search.setPlaceholderText(tr("Поиск материала"))
        self.search.setClearButtonEnabled(True)
        self.search.addAction(svg_icon("search", MUTED, 16), QLineEdit.ActionPosition.LeadingPosition)
        self.search.setMaximumWidth(340)
        bar.addWidget(self.search, 1)
        bar.addStretch(1)
        lay.addLayout(bar)

        self.exp_info = label("", "muted", wrap=True)
        lay.addWidget(self.exp_info)
        self.hint = label(tr("В плане пока пусто. Добавьте цели на вкладке «План» или включите «Все материалы»."), "muted")
        lay.addWidget(self.hint)

        scroll = QScrollArea()
        scroll.setWidgetResizable(True)
        host = QWidget()
        self.sections_layout = QVBoxLayout(host)
        self.sections_layout.setContentsMargins(0, 0, 10, 0)
        self.sections_layout.setSpacing(22)
        scroll.setWidget(host)
        lay.addWidget(scroll, 1)

        self.cells: dict[int, InventoryCell] = {}
        self.sections: dict[str, QWidget] = {}
        by_group: dict[str, list[Material]] = defaultdict(list)
        for mat in sorted(gd.materials.values(), key=lambda m: m.sort_key):
            by_group[mat.group].append(mat)
        for group, title in GROUPS.items():
            mats = by_group.get(group)
            if not mats:
                continue
            section = QWidget()
            sl = QVBoxLayout(section)
            sl.setContentsMargins(0, 0, 0, 0)
            sl.setSpacing(10)
            header = QHBoxLayout()
            header.addWidget(label(tr(title), "h2"))
            header.addStretch(1)
            sl.addLayout(header)
            flow_host = QWidget()
            flow = FlowLayout(flow_host, spacing=10)
            for mat in mats:
                cell = InventoryCell(gd, mat, icons, state.inventory.get(mat.id, 0), self._on_value)
                cell.spin.editingFinished.connect(lambda mid=mat.id: self._resync(mid))
                self.cells[mat.id] = cell
                flow.addWidget(cell)
            sl.addWidget(flow_host)
            self.sections_layout.addWidget(section)
            self.sections[group] = section
        self.sections_layout.addStretch(1)

        self.search.textChanged.connect(self._apply_filter)
        self._apply_filter()

    def _on_value(self, mid: int, value: int):
        if value:
            self.state.inventory[mid] = value
        else:
            self.state.inventory.pop(mid, None)
        self.cells[mid].set_need(self._needs.get(mid, 0))
        self.changed.emit()

    def _reset(self):
        if QMessageBox.question(self, tr("Обнулить склад"), tr("Обнулить все материалы на складе?")) \
                != QMessageBox.StandardButton.Yes:
            return
        self.state.inventory.clear()
        self.reload_values()
        self.changed.emit()

    def reload_values(self):
        for mid, cell in self.cells.items():
            if not cell.spin.hasFocus():  # человек как раз вводит число: живая пачка его не перебивает
                cell.spin.blockSignals(True)
                cell.spin.setValue(self.state.inventory.get(mid, 0))
                cell.spin.blockSignals(False)
            cell.set_need(self._needs.get(mid, 0))

    def _resync(self, mid: int):
        """Фокус ушёл из поля: если живая пачка его пропустила, показываем то, что на складе."""
        spin = self.cells[mid].spin
        value = self.state.inventory.get(mid, 0)
        if spin.value() != value:
            spin.blockSignals(True)
            spin.setValue(value)
            spin.blockSignals(False)
            self.cells[mid].set_need(self._needs.get(mid, 0))

    def set_live(self, on: bool):
        """Склад живой: правки руками продержатся только до следующего изменения в игре."""
        if self.live_note.isVisibleTo(self) != on:
            self.live_note.setVisible(on)

    def set_plan_needs(self, needs: dict[int, int], exp_needs: dict[str, int]):
        """needs - сколько каждого материала требует весь план (без учёта склада)."""
        self._needs = needs
        relevant = {mid for mid, m in self.gd.materials.items() if m.group == "mora_exp"}
        for mid, n in needs.items():
            if n > 0:
                relevant.update(self.gd.family(mid))
        self._relevant = relevant
        for mid, cell in self.cells.items():
            cell.set_need(needs.get(mid, 0))
        parts = [
            tr("{title}: нужно <b>{n}</b> ({items})", title=exp_title(kind), n=fmt_int(exp),
               items=exp_in_items(self.gd, kind, exp))
            for kind, exp in exp_needs.items()
            if exp > 0
        ]
        self.exp_info.setText(" &nbsp;·&nbsp; ".join(parts)
                              or tr("Книги опыта и руда считаются по сумме опыта, а не поштучно."))
        self._apply_filter()

    def _apply_filter(self):
        text = self.search.text().strip().lower()
        only = self.mode.current() == 0
        visible = set()
        for mid, cell in self.cells.items():
            show = cell.matches(text) and (not only or mid in self._relevant)
            cell.setVisible(show)
            if show:
                visible.add(cell.mat.group)
        for group, section in self.sections.items():
            section.setVisible(group in visible)
        self.hint.setVisible(only and not any(n > 0 for n in self._needs.values()))
