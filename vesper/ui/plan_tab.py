"""Экран «План»: карточки целей по приоритету и редактор выбранной цели."""

from __future__ import annotations

from dataclasses import dataclass

from PySide6.QtCore import QEvent, QPoint, QRect, QRectF, QSize, Qt, Signal
from PySide6.QtGui import QColor, QFont, QFontMetrics, QKeySequence, QLinearGradient, QPainter, QPen, QShortcut
from PySide6.QtWidgets import (
    QAbstractItemView,
    QComboBox,
    QGridLayout,
    QHBoxLayout,
    QLabel,
    QListWidget,
    QListWidgetItem,
    QMenu,
    QMessageBox,
    QScrollArea,
    QSplitter,
    QStyle,
    QStyledItemDelegate,
    QVBoxLayout,
    QWidget,
)

from .. import share_card
from ..allocate import AllocationResult, EntryAllocation, coverage
from ..calc import MAX_TALENT, TALENT_CAPS, ascension_phase, can_ascend, max_level
from ..gamedata import GameData
from ..i18n import N_, tr
from ..readiness import Readiness
from ..share_card import ShareCard
from ..storage import PlanEntry, UserState, add_to_plan, new_entry, requirements_for
from .common import (
    build_chips,
    element_color,
    entry_object,
    entry_summary,
    page_header,
    readiness_badge,
    readiness_tip,
)
from .icons import IconStore, svg_icon, svg_pixmap
from .pickers import pick_character, pick_weapon, stars
from .share_dialog import ShareDialog
from .theme import (
    ACCENT,
    ACCENT_2,
    BG,
    BLUE,
    BORDER,
    BORDER_2,
    FAINT,
    GOLD,
    GREEN,
    MUTED,
    RED,
    SURFACE,
    SURFACE_2,
    SURFACE_3,
    TEXT,
)
from .widgets import (
    Badge,
    FlowLayout,
    IconLabel,
    ProgressBar,
    Stepper,
    Toggle,
    button,
    card,
    clear_layout,
    label,
    set_item_icon,
)

UID = Qt.ItemDataRole.UserRole
CARD_H = 92
TALENT_KINDS = (N_("Обычная атака"), N_("Элементальный навык"), N_("Взрыв стихии"))


@dataclass
class CardInfo:
    pos: int
    name: str
    summary: str
    beta: bool
    enabled: bool
    indent: bool
    coverage: float | None
    missing: int
    ready: tuple[str, str] | None = None  # «успеете к 16 дек» или «не хватит ~3 дней» и цвет


class PlanDelegate(QStyledItemDelegate):
    """Рисует цель плана карточкой: портрет, номер приоритета, имя, прогресс и переключатель."""

    def __init__(self, tab: "PlanTab"):
        super().__init__(tab)
        self.tab = tab

    def sizeHint(self, option, index):
        return QSize(option.rect.width(), CARD_H)

    @staticmethod
    def _card_rect(option, info: CardInfo) -> QRectF:
        indent = 26 if info.indent else 0
        return QRectF(option.rect).adjusted(4 + indent, 4, -8, -4)

    @staticmethod
    def _toggle_rect(r: QRectF) -> QRectF:
        return QRectF(r.right() - 50, r.top() + 14, 36, 20)

    def paint(self, p: QPainter, option, index):
        info = self.tab.card_info(index.data(UID))
        if info is None:
            return
        p.save()
        p.setRenderHint(QPainter.RenderHint.Antialiasing)
        r = self._card_rect(option, info)
        selected = bool(option.state & QStyle.StateFlag.State_Selected)
        hover = bool(option.state & QStyle.StateFlag.State_MouseOver)

        if info.indent:  # «ветка» от персонажа к его оружию
            x = option.rect.left() + 16
            p.setPen(QPen(QColor(BORDER_2), 1.5))
            p.drawLine(int(x), option.rect.top() - 4, int(x), int(r.center().y()))
            p.drawLine(int(x), int(r.center().y()), int(r.left()), int(r.center().y()))

        p.setPen(QPen(QColor(ACCENT if selected else BORDER), 1.6 if selected else 1))
        p.setBrush(QColor(SURFACE_3 if selected else (SURFACE_2 if hover else SURFACE)))
        p.drawRoundedRect(r, 16, 16)

        p.setOpacity(1.0 if info.enabled else 0.45)
        icon_size = 60
        icon_rect = QRect(int(r.left() + 14), int(r.top() + (r.height() - icon_size) / 2), icon_size, icon_size)
        icon = index.data(Qt.ItemDataRole.DecorationRole)
        if icon is not None:
            p.drawPixmap(icon_rect, icon.pixmap(QSize(icon_size, icon_size)))

        # номер приоритета
        num = QRectF(icon_rect.left() - 6, icon_rect.top() - 6, 22, 22)
        p.setPen(QPen(QColor(BORDER_2), 1))
        p.setBrush(QColor(BG))
        p.drawEllipse(num)
        f = QFont(option.font)
        f.setPointSizeF(7.5)
        f.setBold(True)
        p.setFont(f)
        p.setPen(QColor(TEXT))
        p.drawText(num, Qt.AlignmentFlag.AlignCenter, str(info.pos))

        x = icon_rect.right() + 14
        right = r.right() - 62
        # имя и бейдж беты
        f = QFont(option.font)
        f.setPointSizeF(10.5)
        f.setBold(True)
        p.setFont(f)
        fm = QFontMetrics(f)
        name = fm.elidedText(info.name, Qt.TextElideMode.ElideRight, int(right - x - (48 if info.beta else 0)))
        p.setPen(QColor(TEXT))
        p.drawText(QRectF(x, r.top() + 12, right - x, 22), Qt.AlignmentFlag.AlignVCenter, name)
        if info.beta:
            bx = x + fm.horizontalAdvance(name) + 8
            badge = QRectF(bx, r.top() + 15, 40, 16)
            p.setPen(Qt.PenStyle.NoPen)
            p.setBrush(QColor(ACCENT))
            p.drawRoundedRect(badge, 8, 8)
            bf = QFont(option.font)
            bf.setPointSizeF(7)
            bf.setBold(True)
            p.setFont(bf)
            p.setPen(QColor("#ffffff"))
            p.drawText(badge, Qt.AlignmentFlag.AlignCenter, tr("БЕТА"))

        # краткое описание
        f = QFont(option.font)
        f.setPointSizeF(8.8)
        p.setFont(f)
        fm = QFontMetrics(f)
        p.setPen(QColor(MUTED))
        summary = fm.elidedText(info.summary, Qt.TextElideMode.ElideRight, int(r.right() - 16 - x))
        p.drawText(QRectF(x, r.top() + 36, r.right() - 16 - x, 18), Qt.AlignmentFlag.AlignVCenter, summary)

        # прогресс, справа - успеваете ли к молитве
        bar = QRectF(x, r.bottom() - 22, r.right() - 70 - x, 6)
        if info.enabled and info.coverage is not None:
            done = info.coverage >= 1
            text = tr("✓ всё есть") if done else f"{round(info.coverage * 100)}%"
            f.setPointSizeF(8.5)
            f.setBold(True)
            if info.ready:
                pill = self._ready_pill(p, option, info.ready, r.right() - 14, bar.center().y())
                bar.setRight(min(bar.right(), pill.left() - 18 - QFontMetrics(f).horizontalAdvance(text)))
            p.setPen(Qt.PenStyle.NoPen)
            p.setBrush(QColor(SURFACE_2 if not selected else BG))
            p.drawRoundedRect(bar, 3, 3)
            fill = QRectF(bar.left(), bar.top(), max(6, bar.width() * info.coverage), bar.height())
            if done:
                p.setBrush(QColor(GREEN))
            else:
                g = QLinearGradient(fill.topLeft(), fill.topRight())
                g.setColorAt(0, QColor(ACCENT))
                g.setColorAt(1, QColor(ACCENT_2))
                p.setBrush(g)
            p.drawRoundedRect(fill, 3, 3)
            p.setFont(f)
            p.setPen(QColor(GREEN if done else (TEXT if info.coverage >= 0.5 else RED)))
            p.drawText(QRectF(bar.right() + 6, bar.top() - 7, 80, 20), Qt.AlignmentFlag.AlignVCenter, text)
        elif not info.enabled:
            p.setPen(QColor(FAINT))
            p.drawText(QRectF(x, bar.top() - 7, 200, 20), Qt.AlignmentFlag.AlignVCenter, tr("не участвует в расчёте"))

        # переключатель «участвует в расчёте»
        p.setOpacity(1.0)
        t = self._toggle_rect(r)
        p.setPen(Qt.PenStyle.NoPen)
        p.setBrush(QColor(ACCENT if info.enabled else BORDER_2))
        p.drawRoundedRect(t, 10, 10)
        p.setBrush(QColor("#ffffff" if info.enabled else "#c9cede"))
        p.drawEllipse(QRectF(t.left() + (18 if info.enabled else 2), t.top() + 2, 16, 16))
        p.restore()

    @staticmethod
    def _ready_pill(p: QPainter, option, ready: tuple[str, str], right: float, cy: float) -> QRectF:
        """Плашка «успеете к …» прижата вправо к right, по центру cy. Возвращает, где нарисована."""
        text, color = ready
        f = QFont(option.font)
        f.setPointSizeF(8)
        f.setBold(True)
        w = QFontMetrics(f).horizontalAdvance(text) + 16
        rect = QRectF(right - w, cy - 9, w, 18)
        bg = QColor(color)
        bg.setAlphaF(0.16)
        p.setPen(Qt.PenStyle.NoPen)
        p.setBrush(bg)
        p.drawRoundedRect(rect, 9, 9)
        p.setFont(f)
        p.setPen(QColor(color))
        p.drawText(rect, Qt.AlignmentFlag.AlignCenter, text)
        return rect

    def editorEvent(self, event, model, option, index):
        if event.type() == QEvent.Type.MouseButtonRelease:
            info = self.tab.card_info(index.data(UID))
            if info and self._toggle_rect(self._card_rect(option, info)).adjusted(-6, -6, 6, 6).contains(event.position()):
                self.tab.toggle_enabled(index.data(UID))
                return True
        return False


class PlanList(QListWidget):
    reordered = Signal()
    menu_requested = Signal(str, QPoint)  # uid карточки под курсором, где открыть меню

    def __init__(self):
        super().__init__()
        self.setDragDropMode(QAbstractItemView.DragDropMode.InternalMove)
        self.setDefaultDropAction(Qt.DropAction.MoveAction)
        self.setSelectionMode(QAbstractItemView.SelectionMode.SingleSelection)
        self.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        self.setVerticalScrollMode(QAbstractItemView.ScrollMode.ScrollPerPixel)
        self.setMouseTracking(True)
        self.setSpacing(0)

    def dropEvent(self, event):
        super().dropEvent(event)
        self.reordered.emit()

    def contextMenuEvent(self, event):
        if (item := self.itemAt(event.pos())) is not None:
            self.menu_requested.emit(item.data(UID), event.globalPos())

    def paintEvent(self, event):
        super().paintEvent(event)
        if self.count() == 0:
            p = QPainter(self.viewport())
            p.setPen(QColor(FAINT))
            p.drawText(self.viewport().rect().adjusted(24, 0, -24, 0),
                       Qt.AlignmentFlag.AlignCenter | Qt.TextFlag.TextWordWrap,
                       tr("План пуст.\nНажмите «Персонаж» или «Оружие» сверху,\nчтобы добавить первую цель."))
            p.end()


class LevelRow:
    """Строка «уровень + возвышен + фаза»."""

    def __init__(self, grid: QGridLayout, row: int, title: str, on_change):
        self.level = Stepper(1, 90)
        self.ascended = Toggle(tr("возвышен"))
        self.ascended.setToolTip(tr("Возвышение на этом уровне уже сделано.\n"
                                    "Например, 80 и «возвышен» значит, что можно качать до 90."))
        self.phase = label("", "faint")
        grid.addWidget(label(title, "muted"), row, 0)
        grid.addWidget(self.level, row, 1)
        grid.addWidget(self.ascended, row, 2)
        grid.addWidget(self.phase, row, 3)
        self.level.valueChanged.connect(on_change)
        self.ascended.toggled.connect(on_change)

    def set(self, level: int, ascended: bool, max_phase: int):
        self.level.setMaximum(max_level(max_phase))
        self.level.setValue(level)
        self.ascended.setChecked(ascended)
        self.update_state(max_phase)

    def update_state(self, max_phase: int):
        possible = can_ascend(self.level.value(), max_phase)
        self.ascended.setEnabled(possible)
        if not possible:
            self.ascended.setChecked(False)
        self.phase.setText(tr("фаза возвышения {phase} из {total}", phase=self.current_phase(max_phase), total=max_phase))

    def current_phase(self, max_phase: int) -> int:
        return ascension_phase(self.level.value(), self.ascended.isChecked(), max_phase)


class EntryEditor(QWidget):
    changed = Signal()
    remove_requested = Signal()
    share_requested = Signal()

    def __init__(self, gd: GameData, state: UserState, icons: IconStore):
        super().__init__()
        self.gd, self.state, self.icons = gd, state, icons
        self.entry: PlanEntry | None = None
        self._loading = False
        self._alloc: EntryAllocation | None = None

        lay = QVBoxLayout(self)
        lay.setContentsMargins(4, 0, 8, 12)
        lay.setSpacing(14)

        # пустое состояние - по центру свободной области
        self.placeholder = QWidget()
        ph_outer = QVBoxLayout(self.placeholder)
        ph_outer.setContentsMargins(0, 0, 0, 0)
        ph_outer.addStretch(1)
        ph_card, ph_lay = card(36, 10)
        ph_card.setMaximumWidth(520)
        ph_icon = QLabel()
        ph_icon.setPixmap(svg_pixmap("sparkle", ACCENT, 40))
        ph_lay.addWidget(ph_icon, alignment=Qt.AlignmentFlag.AlignHCenter)
        ph_lay.addWidget(label(tr("Здесь настраивается цель прокачки"), "h2"), alignment=Qt.AlignmentFlag.AlignHCenter)
        hint = label(tr("Добавьте персонажа или оружие кнопками сверху\nи выберите карточку слева."), "muted")
        hint.setAlignment(Qt.AlignmentFlag.AlignCenter)
        ph_lay.addWidget(hint)
        ph_outer.addWidget(ph_card, alignment=Qt.AlignmentFlag.AlignHCenter)
        ph_outer.addStretch(1)
        lay.addWidget(self.placeholder, 1)

        self.body = QWidget()
        body = QVBoxLayout(self.body)
        body.setContentsMargins(0, 0, 0, 0)
        body.setSpacing(14)
        lay.addWidget(self.body, 1)

        # шапка
        head_card, head = card(18)
        row = QHBoxLayout()
        row.setSpacing(16)
        self.portrait = IconLabel(icons, 96)
        row.addWidget(self.portrait)
        names = QVBoxLayout()
        names.setSpacing(6)
        self.title = label("", "h1")
        self.badges = QHBoxLayout()
        self.badges.setSpacing(6)
        self.summary = label("", "muted")
        names.addStretch(1)
        names.addWidget(self.title)
        names.addLayout(self.badges)
        names.addWidget(self.summary)
        names.addStretch(1)
        row.addLayout(names, 1)
        self.share_btn = button(tr("Поделиться"), "", svg_icon("share", TEXT))
        self.share_btn.clicked.connect(self.share_requested.emit)
        row.addWidget(self.share_btn, alignment=Qt.AlignmentFlag.AlignTop)
        remove = button("", "ghost", svg_icon("trash", MUTED), tr("Убрать из плана"))
        remove.clicked.connect(self.remove_requested.emit)
        row.addWidget(remove, alignment=Qt.AlignmentFlag.AlignTop)
        head.addLayout(row)
        self.beta_note = label(tr("Это бета: данные из утечек, к релизу материалы могут поменяться."), "faint")
        head.addWidget(self.beta_note)
        body.addWidget(head_card)

        # уровень
        level_card, level_lay = card()
        level_lay.addWidget(label(tr("Уровень и возвышение"), "h2"))
        grid = QGridLayout()
        grid.setHorizontalSpacing(14)
        grid.setVerticalSpacing(10)
        grid.setColumnStretch(4, 1)
        self.cur = LevelRow(grid, 0, tr("Сейчас"), lambda *_: self._on_level("cur"))
        self.tgt = LevelRow(grid, 1, tr("Цель"), lambda *_: self._on_level("tgt"))
        level_lay.addLayout(grid)
        quick = QHBoxLayout()
        quick.setSpacing(6)
        quick.addWidget(label(tr("Быстро:"), "faint"))
        for text, level, asc in ((tr("до {level}", level=70), 70, False), (tr("до {level}", level=80), 80, False),
                                 ("80+", 80, True), (tr("до {level}", level=90), 90, False)):
            b = button(text, "pill")
            b.clicked.connect(lambda _=False, l=level, a=asc: self._set_target_level(l, a))
            quick.addWidget(b)
        quick.addStretch(1)
        level_lay.addLayout(quick)
        body.addWidget(level_card)

        # таланты
        self.talent_card, tl = card()
        tl.addWidget(label(tr("Таланты"), "h2"))
        tgrid = QGridLayout()
        tgrid.setHorizontalSpacing(12)
        tgrid.setVerticalSpacing(10)
        tgrid.setColumnStretch(1, 1)
        self.talent_icons: list[IconLabel] = []
        self.talent_names: list[QLabel] = []
        self.talent_spins: list[tuple[Stepper, Stepper]] = []
        for i in range(3):
            icon = IconLabel(icons, 40)
            names = QVBoxLayout()
            names.setSpacing(0)
            name = label("")
            name.setStyleSheet("font-weight: 600;")
            names.addWidget(name)
            names.addWidget(label(tr(TALENT_KINDS[i]), "faint"))
            cur, tgt = Stepper(1, MAX_TALENT, 32), Stepper(1, MAX_TALENT, 32)
            cur.valueChanged.connect(lambda *_, i=i: self._on_talent(i, "cur"))
            tgt.valueChanged.connect(lambda *_, i=i: self._on_talent(i, "tgt"))
            tgrid.addWidget(icon, i, 0)
            tgrid.addLayout(names, i, 1)
            tgrid.addWidget(cur, i, 2)
            tgrid.addWidget(label("→", "muted"), i, 3)
            tgrid.addWidget(tgt, i, 4)
            self.talent_icons.append(icon)
            self.talent_names.append(name)
            self.talent_spins.append((cur, tgt))
        tl.addLayout(tgrid)
        tquick = QHBoxLayout()
        tquick.setSpacing(6)
        tquick.addWidget(label(tr("Все до:"), "faint"))
        for lvl in (6, 8, 9, 10):
            b = button(str(lvl), "pill")
            b.clicked.connect(lambda _=False, l=lvl: self._set_all_talents(l))
            tquick.addWidget(b)
        tquick.addStretch(1)
        tl.addLayout(tquick)
        self.talent_warning = label("", "warning", wrap=True)
        tl.addWidget(self.talent_warning)
        body.addWidget(self.talent_card)

        # владелец оружия
        self.owner_card, ol = card()
        ol.addWidget(label(tr("Для персонажа"), "h2"))
        self.owner = QComboBox()
        self.owner.currentIndexChanged.connect(self._on_owner)
        ol.addWidget(self.owner)
        body.addWidget(self.owner_card)

        # требования
        needs_card, nl = card()
        top = QHBoxLayout()
        top.addWidget(label(tr("Что нужно"), "h2"))
        top.addStretch(1)
        self.cov_text = label("", "muted")
        top.addWidget(self.cov_text)
        nl.addLayout(top)
        self.cov_bar = ProgressBar(8)
        nl.addWidget(self.cov_bar)
        legend = label(
            f"<span style='color:{GREEN}'>{tr('✓ есть')}</span> &nbsp;·&nbsp; "
            f"<span style='color:{BLUE}'>{tr('+N крафт')}</span> &nbsp;·&nbsp; "
            f"<span style='color:{RED}'>{tr('−N не хватает')}</span> &nbsp;{tr('(с учётом приоритета и склада)')}",
            "faint",
        )
        nl.addWidget(legend)
        self.needs_host = QWidget()
        self.needs_flow = FlowLayout(self.needs_host)
        nl.addWidget(self.needs_host)
        body.addWidget(needs_card)
        body.addStretch(1)

        self.set_entry(None)

    # --- загрузка

    def set_entry(self, entry: PlanEntry | None, alloc: EntryAllocation | None = None):
        self.entry = entry
        self._alloc = alloc
        self.placeholder.setVisible(entry is None)
        self.body.setVisible(entry is not None)
        if entry is None:
            return
        obj = entry_object(self.gd, entry)
        self._loading = True
        self.portrait.set_icon(obj.icon, obj.rarity)
        self.title.setText(obj.name)
        clear_layout(self.badges)
        star = label(stars(obj.rarity))
        star.setStyleSheet(f"color: {GOLD}; font-size: 11pt;")
        self.badges.addWidget(star)
        if entry.kind == "character":
            self.badges.addWidget(Badge(obj.element, element_color(obj)))
        self.badges.addWidget(Badge(obj.weapon if entry.kind == "character" else tr("Оружие · {type}", type=obj.weapon),
                                    MUTED))
        if obj.beta:
            self.badges.addWidget(Badge(tr("БЕТА"), ACCENT, solid=True))
        self.badges.addStretch(1)
        self.beta_note.setVisible(obj.beta)
        if obj.name != obj.name_en:
            self.summary.setText(obj.name_en)
        else:
            self.summary.setText("")

        self.cur.set(entry.cur_level, entry.cur_ascended, obj.max_phase)
        self.tgt.set(entry.tgt_level, entry.tgt_ascended, obj.max_phase)
        is_char = entry.kind == "character"
        self.talent_card.setVisible(is_char)
        self.owner_card.setVisible(not is_char)
        if is_char:
            for i in range(3):
                self.talent_icons[i].set_icon(obj.talent_icons[i], 0)
                self.talent_names[i].setText(obj.talent_names[i] or tr(TALENT_KINDS[i]))
                cur, tgt = self.talent_spins[i]
                cur.setValue(entry.talents[i][0])
                tgt.setValue(entry.talents[i][1])
        else:
            self._fill_owner_combo()
        self._loading = False
        self._update_warning()
        self._rebuild_needs()

    def _fill_owner_combo(self):
        self.owner.blockSignals(True)
        self.owner.clear()
        self.owner.addItem(tr("не выбран"), None)
        weapon = self.gd.weapons[self.entry.key]
        for e in self.state.plan:
            if e.kind == "character":
                ch = self.gd.characters[e.key]
                mark = "" if ch.weapon == weapon.weapon else "  " + tr("(другой тип оружия)")
                self.owner.addItem(ch.name + mark, e.uid)
        self.owner.setCurrentIndex(max(self.owner.findData(self.entry.owner), 0))
        self.owner.blockSignals(False)

    def set_allocation(self, alloc: EntryAllocation | None):
        self._alloc = alloc
        self._rebuild_needs()

    # --- изменения

    def _max_phase(self) -> int:
        return entry_object(self.gd, self.entry).max_phase

    def _on_level(self, which: str):
        if self._loading or self.entry is None:
            return
        mp = self._max_phase()
        self._loading = True
        self.cur.update_state(mp)
        self.tgt.update_state(mp)
        cur = (self.cur.level.value(), self.cur.current_phase(mp))
        tgt = (self.tgt.level.value(), self.tgt.current_phase(mp))
        if tgt < cur:  # цель не может быть ниже текущего - подтягиваем другую сторону
            src, dst = (self.cur, self.tgt) if which == "cur" else (self.tgt, self.cur)
            dst.level.setValue(src.level.value())
            dst.ascended.setChecked(src.ascended.isChecked())
            dst.update_state(mp)
        self._loading = False
        e = self.entry
        e.cur_level, e.cur_ascended = self.cur.level.value(), self.cur.ascended.isChecked()
        e.tgt_level, e.tgt_ascended = self.tgt.level.value(), self.tgt.ascended.isChecked()
        self._update_warning()
        self.changed.emit()

    def _set_target_level(self, level: int, ascended: bool):
        if self.entry is None:
            return
        self._loading = True
        self.tgt.level.setValue(min(level, max_level(self._max_phase())))
        self.tgt.ascended.setChecked(ascended)
        self._loading = False
        self._on_level("tgt")

    def _on_talent(self, i: int, which: str):
        if self._loading or self.entry is None:
            return
        cur, tgt = self.talent_spins[i]
        self._loading = True
        if tgt.value() < cur.value():
            (tgt if which == "cur" else cur).setValue((cur if which == "cur" else tgt).value())
        self._loading = False
        self.entry.talents[i] = [cur.value(), tgt.value()]
        self._update_warning()
        self.changed.emit()

    def _set_all_talents(self, level: int):
        if self.entry is None or self.entry.kind != "character":
            return
        self._loading = True
        for i, (cur, tgt) in enumerate(self.talent_spins):
            tgt.setValue(max(level, cur.value()))
            self.entry.talents[i] = [cur.value(), tgt.value()]
        self._loading = False
        self._update_warning()
        self.changed.emit()

    def _on_owner(self):
        if self._loading or self.entry is None:
            return
        self.entry.owner = self.owner.currentData()
        self.changed.emit()

    def _update_warning(self):
        if self.entry is None or self.entry.kind != "character":
            return
        phase = self.tgt.current_phase(self._max_phase())
        cap = TALENT_CAPS[phase]
        top = max(t[1] for t in self.entry.talents)
        text = ""
        if top > cap:
            need = next(p for p, c in enumerate(TALENT_CAPS) if c >= top)
            text = tr("Таланты до {top} требуют фазы возвышения {need}, а цель по уровню - фаза {phase} "
                      "(максимум таланта {cap}). Материалы посчитаны, но в игре сначала нужно возвысить персонажа.",
                      top=top, need=need, phase=phase, cap=cap)
        self.talent_warning.setText(text)
        self.talent_warning.setVisible(bool(text))

    # --- требования

    def _rebuild_needs(self):
        self.needs_flow.clear()
        if self.entry is None:
            return
        req = requirements_for(self.gd, self.entry)
        alloc = self._alloc if self.entry.enabled else None
        if alloc is None:
            self.cov_bar.setVisible(False)
            self.cov_text.setText(tr("цель выключена") if not self.entry.enabled else "")
        else:
            cov = coverage(alloc)
            self.cov_bar.setVisible(True)
            self.cov_bar.set_value(cov)
            self.cov_text.setText(tr("всё есть ✓") if alloc.complete else tr("обеспечено {pct}%", pct=round(cov * 100)))
        if req.is_empty():
            self.needs_flow.addWidget(label(tr("Ничего не нужно, цель уже достигнута."), "muted"))
            return
        for chip in build_chips(self.gd, self.icons, req, alloc):
            self.needs_flow.addWidget(chip)


class PlanTab(QWidget):
    changed = Signal()

    def __init__(self, gd: GameData, state: UserState, icons: IconStore):
        super().__init__()
        self.gd, self.state, self.icons = gd, state, icons
        self._result: AllocationResult | None = None
        self._ready: dict[str, Readiness] = {}

        lay = QVBoxLayout(self)
        lay.setContentsMargins(28, 24, 28, 20)
        lay.setSpacing(18)
        head, actions = page_header(tr("План прокачки"),
                                    tr("Порядок карточек и есть приоритет: кто выше, тот первым забирает ресурсы."))
        self.add_char = button(tr("Персонаж"), "primary", svg_icon("plus", "#ffffff"))
        self.add_weapon = button(tr("Оружие"), "", svg_icon("plus", TEXT))
        actions.addWidget(self.add_char)
        actions.addWidget(self.add_weapon)
        lay.addLayout(head)

        split = QSplitter(Qt.Orientation.Horizontal)
        split.setHandleWidth(14)
        lay.addWidget(split, 1)

        left = QWidget()
        llay = QVBoxLayout(left)
        llay.setContentsMargins(0, 0, 0, 0)
        llay.setSpacing(8)
        self.list = PlanList()
        self.list.setItemDelegate(PlanDelegate(self))
        llay.addWidget(self.list, 1)
        tools = QHBoxLayout()
        tools.setSpacing(4)
        self.up = button("", "ghost", svg_icon("up", MUTED), tr("Выше по приоритету"))
        self.down = button("", "ghost", svg_icon("down", MUTED), tr("Ниже по приоритету"))
        self.remove = button("", "ghost", svg_icon("trash", MUTED), tr("Убрать из плана (Delete)"))
        for b in (self.up, self.down, self.remove):
            tools.addWidget(b)
        tools.addWidget(label(tr("карточки можно перетаскивать"), "faint"))
        tools.addStretch(1)
        llay.addLayout(tools)
        split.addWidget(left)

        self.editor = EntryEditor(gd, state, icons)
        scroll = QScrollArea()
        scroll.setWidgetResizable(True)
        scroll.setWidget(self.editor)
        split.addWidget(scroll)
        split.setStretchFactor(0, 0)
        split.setStretchFactor(1, 1)
        split.setSizes([430, 820])

        self.add_char.clicked.connect(self.add_character)
        self.add_weapon.clicked.connect(self._add_weapon)
        self.up.clicked.connect(lambda: self._move(-1))
        self.down.clicked.connect(lambda: self._move(1))
        self.remove.clicked.connect(self._remove)
        self.editor.remove_requested.connect(self._remove)
        self.editor.share_requested.connect(self.share)
        self.list.menu_requested.connect(self._card_menu)
        QShortcut(QKeySequence.StandardKey.Delete, self.list, self._remove)
        self.list.currentItemChanged.connect(self._on_select)
        self.list.reordered.connect(self._on_reordered)
        self.editor.changed.connect(self._on_editor_changed)

        self.rebuild()

    # --- данные для карточек

    def card_info(self, uid: str) -> CardInfo | None:
        entry = self.state.entry(uid)
        if entry is None:
            return None
        obj = entry_object(self.gd, entry)
        alloc = self._result.entry(uid) if self._result and entry.enabled else None
        ready = self._ready.get(uid) if entry.enabled else None
        return CardInfo(
            pos=self.state.plan.index(entry) + 1,
            name=obj.name,
            summary=entry_summary(self.gd, self.state, entry),
            beta=obj.beta,
            enabled=entry.enabled,
            indent=entry.kind == "weapon" and entry.owner is not None,
            coverage=coverage(alloc) if alloc else None,
            missing=alloc.missing_count if alloc else 0,
            ready=readiness_badge(ready, self.state.server) if ready else None,
        )

    def rebuild(self, select_uid: str | None = None):
        if select_uid is None and (cur := self.list.currentItem()):
            select_uid = cur.data(UID)
        self.list.blockSignals(True)
        self.list.clear()
        for entry in self.state.plan:
            obj = entry_object(self.gd, entry)
            item = QListWidgetItem(obj.name)
            item.setData(UID, entry.uid)
            item.setSizeHint(QSize(0, CARD_H))
            set_item_icon(self.icons, item, obj.icon, obj.rarity, 60)
            self.list.addItem(item)
        self.list.blockSignals(False)
        self._update_tips()
        row = next((i for i, e in enumerate(self.state.plan) if e.uid == select_uid), 0 if self.state.plan else -1)
        self.list.setCurrentRow(row)
        self._on_select()

    def current_entry(self) -> PlanEntry | None:
        item = self.list.currentItem()
        return self.state.entry(item.data(UID)) if item else None

    def set_result(self, result: AllocationResult, ready: dict[str, Readiness] | None = None):
        """ready - успевают ли цели к своим молитвам (readiness.compute), у кого дата известна."""
        self._result = result
        self._ready = ready or {}
        self._update_tips()
        self.list.viewport().update()
        entry = self.current_entry()
        self.editor.set_allocation(result.entry(entry.uid) if entry else None)

    def _update_tips(self):
        for i in range(self.list.count()):
            item = self.list.item(i)
            ready = self._ready.get(item.data(UID))
            item.setToolTip(readiness_tip(ready, self.state.server) if ready else "")

    # --- действия

    def _on_select(self, *_):
        entry = self.current_entry()
        alloc = self._result.entry(entry.uid) if entry and self._result else None
        self.editor.set_entry(entry, alloc)
        row = self.list.currentRow()
        self.remove.setEnabled(row >= 0)
        self.up.setEnabled(row > 0)
        self.down.setEnabled(0 <= row < self.list.count() - 1)

    def toggle_enabled(self, uid: str):
        entry = self.state.entry(uid)
        if entry:
            entry.enabled = not entry.enabled
            self.list.viewport().update()
            if entry is self.current_entry():
                self.editor.set_allocation(None)
            self.changed.emit()

    def _on_reordered(self):
        order = [self.list.item(i).data(UID) for i in range(self.list.count())]
        by_uid = {e.uid: e for e in self.state.plan}
        self.state.plan[:] = [by_uid[u] for u in order if u in by_uid]
        self.list.viewport().update()
        self._on_select()
        self.changed.emit()

    def _on_editor_changed(self):
        self.list.viewport().update()
        self.changed.emit()

    def add_character(self):
        key = pick_character(self, self.gd, self.icons, {e.key for e in self.state.plan if e.kind == "character"})
        if key:
            self.add("character", key)

    def add(self, kind: str, key: str) -> bool:
        """Цель в конец плана с целями по умолчанию, если её там ещё нет (иначе просто выбрать её)."""
        entry, added = add_to_plan(self.gd, self.state, kind, key)
        self.rebuild(entry.uid)
        if added:
            self.changed.emit()
        return added

    def _add_weapon(self):
        owner = self.current_entry()
        if owner and owner.kind == "weapon":
            owner = self.state.entry(owner.owner)
        weapon_type = self.gd.characters[owner.key].weapon if owner else None
        key = pick_weapon(self, self.gd, self.icons, weapon_type)
        if not key:
            return
        entry = new_entry(self.gd, "weapon", key)
        if owner:
            entry.owner = owner.uid
            pos = self.state.plan.index(owner) + 1  # сразу после персонажа и его оружия
            while pos < len(self.state.plan) and self.state.plan[pos].owner == owner.uid:
                pos += 1
            self.state.plan.insert(pos, entry)
        else:
            self.state.plan.append(entry)
        self.rebuild(entry.uid)
        self.changed.emit()

    def _move(self, delta: int):
        row = self.list.currentRow()
        new = row + delta
        if row < 0 or not 0 <= new < len(self.state.plan):
            return
        plan = self.state.plan
        plan[row], plan[new] = plan[new], plan[row]
        self.rebuild(plan[new].uid)
        self.changed.emit()

    def _card_menu(self, uid: str, pos: QPoint):
        menu = QMenu(self)
        menu.addAction(svg_icon("share", TEXT), tr("Поделиться картинкой")).triggered.connect(lambda: self.share(uid))
        menu.exec(pos)
        menu.deleteLater()

    def share(self, uid: str | None = None):
        """Окно «Поделиться» с карточкой цели (по умолчанию выбранной)."""
        entry = self.state.entry(uid) if uid else self.current_entry()
        if entry is not None:
            self._show_share(self.share_card_for(entry.uid))

    def share_card_for(self, uid: str) -> ShareCard:
        entry = self.state.entry(uid)
        alloc = share_card.allocation_for(self.gd, self.state, entry)
        return share_card.build(self.gd, entry, alloc, entry_summary(self.gd, self.state, entry))

    def _show_share(self, card: ShareCard):
        dialog = ShareDialog(self, self.icons, card)
        dialog.exec()
        dialog.deleteLater()  # картинка 1600×900 не должна жить до закрытия программы

    def _remove(self):
        entry = self.current_entry()
        if entry is None:
            return
        name = entry_object(self.gd, entry).name
        if QMessageBox.question(self, tr("Убрать из плана"), tr("Убрать «{name}» из плана?", name=name)) \
                != QMessageBox.StandardButton.Yes:
            return
        row = self.state.plan.index(entry)
        self.state.plan.remove(entry)
        for e in self.state.plan:
            if e.owner == entry.uid:
                e.owner = None
        nxt = self.state.plan[min(row, len(self.state.plan) - 1)].uid if self.state.plan else None
        self.rebuild(nxt)
        self.changed.emit()
