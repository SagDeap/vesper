"""Диалог выбора персонажа или оружия: сетка карточек с поиском и фильтрами."""

from __future__ import annotations

from dataclasses import dataclass, field

from PySide6.QtCore import QRect, QRectF, QSize, Qt
from PySide6.QtGui import QColor, QFont, QPainter, QPen
from PySide6.QtWidgets import (
    QAbstractItemView,
    QComboBox,
    QDialog,
    QHBoxLayout,
    QLineEdit,
    QListView,
    QListWidget,
    QListWidgetItem,
    QStyle,
    QStyledItemDelegate,
    QVBoxLayout,
    QWidget,
)

from ..gamedata import GameData
from ..i18n import tr
from .icons import IconStore, svg_icon
from .theme import ACCENT, BORDER, GOLD, GREEN, MUTED, SURFACE, SURFACE_2, TEXT, style_window
from .widgets import button, label, set_item_icon

ALL = "__all__"
KEY = Qt.ItemDataRole.UserRole
BETA = Qt.ItemDataRole.UserRole + 1
IN_PLAN = Qt.ItemDataRole.UserRole + 2
RARITY = Qt.ItemDataRole.UserRole + 3
CELL = QSize(128, 164)
ICON = 84


@dataclass
class PickItem:
    key: str
    name: str
    name_en: str
    rarity: int
    icon: str
    attrs: dict[str, str] = field(default_factory=dict)
    beta: bool = False
    in_plan: bool = False


class CardDelegate(QStyledItemDelegate):
    def sizeHint(self, option, index):
        return CELL

    def paint(self, p: QPainter, option, index):
        p.save()
        p.setRenderHint(QPainter.RenderHint.Antialiasing)
        r = QRectF(option.rect).adjusted(5, 5, -5, -5)
        selected = bool(option.state & QStyle.StateFlag.State_Selected)
        hover = bool(option.state & QStyle.StateFlag.State_MouseOver)
        p.setPen(QPen(QColor(ACCENT if selected else BORDER), 1.6 if selected else 1))
        p.setBrush(QColor(SURFACE_2 if (hover or selected) else SURFACE))
        p.drawRoundedRect(r, 14, 14)

        icon = index.data(Qt.ItemDataRole.DecorationRole)
        icon_rect = QRect(int(r.center().x() - ICON / 2), int(r.top() + 10), ICON, ICON)
        if icon is not None:
            p.drawPixmap(icon_rect, icon.pixmap(QSize(ICON, ICON)))

        stars = "★" * int(index.data(RARITY) or 0)
        f = QFont(option.font)
        f.setPointSizeF(7.5)
        p.setFont(f)
        p.setPen(QColor(GOLD))
        p.drawText(QRectF(r.left(), icon_rect.bottom() + 2, r.width(), 14), Qt.AlignmentFlag.AlignHCenter, stars)

        f.setPointSizeF(9)
        p.setFont(f)
        p.setPen(QColor(TEXT))
        text_rect = QRectF(r.left() + 6, icon_rect.bottom() + 16, r.width() - 12, r.bottom() - icon_rect.bottom() - 18)
        p.drawText(text_rect, Qt.AlignmentFlag.AlignHCenter | Qt.TextFlag.TextWordWrap, index.data(Qt.ItemDataRole.DisplayRole))

        if index.data(BETA):
            f.setPointSizeF(7)
            f.setBold(True)
            p.setFont(f)
            badge = QRectF(r.right() - 44, r.top() + 6, 38, 16)
            p.setPen(Qt.PenStyle.NoPen)
            p.setBrush(QColor(ACCENT))
            p.drawRoundedRect(badge, 8, 8)
            p.setPen(QColor("#ffffff"))
            p.drawText(badge, Qt.AlignmentFlag.AlignCenter, tr("БЕТА"))
        if index.data(IN_PLAN):
            dot = QRectF(r.left() + 8, r.top() + 8, 16, 16)
            p.setPen(Qt.PenStyle.NoPen)
            p.setBrush(QColor(GREEN))
            p.drawEllipse(dot)
            f.setPointSizeF(7.5)
            f.setBold(True)
            p.setFont(f)
            p.setPen(QColor("#0f1117"))
            p.drawText(dot, Qt.AlignmentFlag.AlignCenter, "✓")
        p.restore()


class PickerDialog(QDialog):
    def __init__(self, parent: QWidget, icons: IconStore, title: str, items: list[PickItem],
                 filters: list[tuple[str, str]], preset: dict[str, str] | None = None):
        super().__init__(parent)
        self.setWindowTitle(title)
        self.resize(980, 700)
        self._items = items

        lay = QVBoxLayout(self)
        lay.setContentsMargins(20, 18, 20, 18)
        lay.setSpacing(14)
        lay.addWidget(label(title, "h1"))

        bar = QHBoxLayout()
        bar.setSpacing(8)
        self.search = QLineEdit()
        self.search.setPlaceholderText(tr("Поиск по названию (рус. или англ.)"))
        self.search.setClearButtonEnabled(True)
        self.search.addAction(svg_icon("search", MUTED, 16), QLineEdit.ActionPosition.LeadingPosition)
        bar.addWidget(self.search, 1)

        self.combos: dict[str, QComboBox] = {}
        for attr, title_ in filters:
            combo = QComboBox()
            values = sorted({it.attrs[attr] for it in items if it.attrs.get(attr)}, reverse=attr == "rarity")
            combo.addItem(tr("{title}: все", title=title_), ALL)
            for v in values:
                combo.addItem(v, v)
            if preset and preset.get(attr) in values:
                combo.setCurrentIndex(combo.findData(preset[attr]))
            combo.currentIndexChanged.connect(self._apply_filter)
            bar.addWidget(combo)
            self.combos[attr] = combo
        status = QComboBox()
        status.addItem(tr("Все"), ALL)
        status.addItem(tr("Вышедшие"), "released")
        status.addItem(tr("Бета"), "beta")
        status.currentIndexChanged.connect(self._apply_filter)
        bar.addWidget(status)
        self.status = status
        lay.addLayout(bar)

        self.list = QListWidget()
        self.list.setViewMode(QListView.ViewMode.IconMode)
        self.list.setGridSize(CELL)
        self.list.setResizeMode(QListView.ResizeMode.Adjust)
        self.list.setMovement(QListView.Movement.Static)
        self.list.setUniformItemSizes(True)
        self.list.setMouseTracking(True)
        self.list.setSelectionMode(QAbstractItemView.SelectionMode.SingleSelection)
        self.list.setItemDelegate(CardDelegate(self.list))
        for it in items:
            row = QListWidgetItem(it.name)
            row.setData(KEY, it.key)
            row.setData(BETA, it.beta)
            row.setData(IN_PLAN, it.in_plan)
            row.setData(RARITY, it.rarity)
            tip = f"{it.name}\n{it.name_en}" if it.name != it.name_en else it.name
            if it.beta:
                tip += "\n" + tr("Бета: данные из утечек, к релизу могут поменяться")
            if it.in_plan:
                tip += "\n" + tr("Уже в плане")
            row.setToolTip(tip)
            self.list.addItem(row)
            set_item_icon(icons, row, it.icon, it.rarity, ICON)
        self.list.itemDoubleClicked.connect(lambda _: self.accept())
        lay.addWidget(self.list, 1)

        foot = QHBoxLayout()
        self.counter = label("", "faint")
        foot.addWidget(self.counter, 1)
        cancel = button(tr("Отмена"))
        ok = button(tr("Добавить"), "primary")
        cancel.clicked.connect(self.reject)
        ok.clicked.connect(self.accept)
        foot.addWidget(cancel)
        foot.addWidget(ok)
        lay.addLayout(foot)

        self.search.textChanged.connect(self._apply_filter)
        self._apply_filter()
        self.search.setFocus()

    def showEvent(self, event):
        super().showEvent(event)
        style_window(self)

    def _apply_filter(self):
        text = self.search.text().strip().lower()
        status = self.status.currentData()
        first, shown = None, 0
        for i, it in enumerate(self._items):
            ok = not text or text in it.name.lower() or text in it.name_en.lower()
            for attr, combo in self.combos.items():
                value = combo.currentData()
                ok = ok and (value == ALL or it.attrs.get(attr) == value)
            if status == "beta":
                ok = ok and it.beta
            elif status == "released":
                ok = ok and not it.beta
            row = self.list.item(i)
            row.setHidden(not ok)
            if ok:
                shown += 1
                first = first or row
        current = self.list.currentItem()
        if first is not None and (current is None or current.isHidden()):
            self.list.setCurrentItem(first)
        self.counter.setText(tr("Найдено: {n} · двойной клик добавляет в план", n=shown))

    def accept(self):
        if self.selected_key():
            super().accept()

    def selected_key(self) -> str | None:
        item = self.list.currentItem()
        if item is None or item.isHidden():
            return None
        return item.data(KEY)


def stars(rarity: int) -> str:
    return "★" * rarity


def ru_key(name: str) -> str:
    """Ключ сортировки по-русски: «Ё» рядом с «Е», а не перед «А»."""
    return name.casefold().replace("ё", "е")


def _order(obj) -> tuple:
    return (not obj.beta, -obj.rarity, ru_key(obj.name))


def pick_character(parent: QWidget, gd: GameData, icons: IconStore, in_plan: set[str]) -> str | None:
    items = [
        PickItem(
            c.key, c.name, c.name_en, c.rarity, c.icon,
            {"element": c.element, "weapon": c.weapon, "rarity": stars(c.rarity)},
            beta=c.beta, in_plan=c.key in in_plan,
        )
        for c in sorted(gd.characters.values(), key=_order)
    ]
    dlg = PickerDialog(parent, icons, tr("Выбор персонажа"), items,
                       [("element", tr("Стихия")), ("weapon", tr("Оружие")), ("rarity", tr("Редкость"))])
    return dlg.selected_key() if dlg.exec() else None


def pick_weapon(parent: QWidget, gd: GameData, icons: IconStore, weapon_type: str | None = None) -> str | None:
    items = [
        PickItem(w.key, w.name, w.name_en, w.rarity, w.icon, {"weapon": w.weapon, "rarity": stars(w.rarity)}, beta=w.beta)
        for w in sorted(gd.weapons.values(), key=_order)
    ]
    dlg = PickerDialog(parent, icons, tr("Выбор оружия"), items, [("weapon", tr("Тип")), ("rarity", tr("Редкость"))],
                       preset={"weapon": weapon_type} if weapon_type else None)
    return dlg.selected_key() if dlg.exec() else None
