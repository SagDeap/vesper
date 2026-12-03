"""Знакомство при первом запуске: что умеет Vesper, как он делит склад и с чего начать."""

from __future__ import annotations

from PySide6.QtCore import QRectF, Qt, Signal
from PySide6.QtGui import QColor, QPainter
from PySide6.QtWidgets import QDialog, QFrame, QGridLayout, QHBoxLayout, QLabel, QStackedWidget, QVBoxLayout, QWidget

from .. import capture
from ..gamedata import GameData
from .icons import IconStore, logo_pixmap, svg_pixmap
from .theme import ACCENT, BORDER_2, FAINT, GREEN, MUTED, ORANGE, rgba, style_window
from .widgets import Badge, IconLabel, ProgressBar, Toggle, button, card, label

IMPORT, ADD, LOOK = "import", "add", "look"

# Пример алхимии: книги «Свободы» 2★ → 3★ → 4★
ALCHEMY_EXAMPLE = 104301
# Пример распределения: на складе 200 штук, порядок в плане решает, кому сколько
PRIORITY_STOCK = 200
PRIORITY_EXAMPLE = (("Первый в плане", 180), ("Второй", 60), ("Третий", 40))


class Dots(QWidget):
    """Точки внизу окна: на каком мы шаге."""

    def __init__(self, count: int):
        super().__init__()
        self._count, self._current = count, 0
        self.setFixedSize(count * 14 + 14, 10)

    def set_current(self, i: int):
        self._current = i
        self.update()

    def paintEvent(self, event):
        p = QPainter(self)
        p.setRenderHint(QPainter.RenderHint.Antialiasing)
        p.setPen(Qt.PenStyle.NoPen)
        x = 0.0
        for i in range(self._count):
            w = 22.0 if i == self._current else 8.0
            p.setBrush(QColor(ACCENT if i == self._current else BORDER_2))
            p.drawRoundedRect(QRectF(x, 1, w, 8), 4, 4)
            x += w + 6
        p.end()


class ChoiceCard(QFrame):
    """Большая кликабельная карточка с иконкой, заголовком и пояснением."""

    clicked = Signal()

    def __init__(self, icon: str, title: str, text: str, badge: str = ""):
        super().__init__()
        self.setObjectName("choice")
        self.setCursor(Qt.CursorShape.PointingHandCursor)
        self.setFocusPolicy(Qt.FocusPolicy.StrongFocus)
        lay = QHBoxLayout(self)
        lay.setContentsMargins(18, 16, 18, 16)
        lay.setSpacing(16)
        lay.addWidget(_icon_badge(icon), alignment=Qt.AlignmentFlag.AlignTop)
        col = QVBoxLayout()
        col.setSpacing(4)
        head = QHBoxLayout()
        head.setSpacing(8)
        head.addWidget(label(title, "h2"))
        if badge:
            head.addWidget(Badge(badge, ACCENT, solid=True))
        head.addStretch(1)
        col.addLayout(head)
        col.addWidget(label(text, "muted", wrap=True))
        lay.addLayout(col, 1)
        arrow = QLabel()
        arrow.setPixmap(svg_pixmap("right", MUTED, 18))
        lay.addWidget(arrow, alignment=Qt.AlignmentFlag.AlignVCenter)

    def mouseReleaseEvent(self, event):
        if event.button() == Qt.MouseButton.LeftButton and self.rect().contains(event.position().toPoint()):
            self.clicked.emit()
        super().mouseReleaseEvent(event)

    def keyPressEvent(self, event):
        if event.key() in (Qt.Key.Key_Return, Qt.Key.Key_Enter, Qt.Key.Key_Space):
            self.clicked.emit()
            return
        super().keyPressEvent(event)


def _icon_badge(icon: str, size: int = 44) -> QLabel:
    """Иконка на мягкой фиолетовой плашке."""
    lbl = QLabel()
    lbl.setFixedSize(size, size)
    lbl.setAlignment(Qt.AlignmentFlag.AlignCenter)
    lbl.setStyleSheet(f"background: {rgba(ACCENT, 0.16)}; border-radius: {size * 0.3:.0f}px;")
    lbl.setPixmap(svg_pixmap(icon, ACCENT, size // 2))
    return lbl


class OnboardingDialog(QDialog):
    """Три шага: что это, как делится склад, с чего начать. Результат - choice и allow_craft."""

    def __init__(self, parent: QWidget, gd: GameData, icons: IconStore, allow_craft: bool):
        super().__init__(parent)
        self.gd, self.icons = gd, icons
        self.choice = LOOK
        self.setWindowTitle("Знакомство с Vesper")
        self.resize(780, 590)

        lay = QVBoxLayout(self)
        lay.setContentsMargins(32, 28, 32, 22)
        lay.setSpacing(18)
        self.pages = QStackedWidget()
        self.pages.addWidget(self._welcome_page())
        self.pages.addWidget(self._priority_page(allow_craft))
        self.pages.addWidget(self._start_page())
        lay.addWidget(self.pages, 1)

        foot = QHBoxLayout()
        self.skip_btn = button("Пропустить", "ghost")
        self.skip_btn.clicked.connect(self.reject)
        foot.addWidget(self.skip_btn)
        foot.addStretch(1)
        self.dots = Dots(self.pages.count())
        foot.addWidget(self.dots, alignment=Qt.AlignmentFlag.AlignVCenter)
        foot.addStretch(1)
        self.back_btn = button("Назад")
        self.back_btn.clicked.connect(lambda: self._go(self.pages.currentIndex() - 1))
        self.next_btn = button("Дальше", "primary")
        self.next_btn.setDefault(True)
        self.next_btn.clicked.connect(lambda: self._go(self.pages.currentIndex() + 1))
        foot.addWidget(self.back_btn)
        foot.addWidget(self.next_btn)
        for b in (self.skip_btn, self.back_btn, self.next_btn):  # точки не прыгают, когда кнопки прячутся
            policy = b.sizePolicy()
            policy.setRetainSizeWhenHidden(True)
            b.setSizePolicy(policy)
        lay.addLayout(foot)
        self._go(0)

    @property
    def allow_craft(self) -> bool:
        return self.craft_toggle.isChecked()

    def showEvent(self, event):
        super().showEvent(event)
        style_window(self)

    def _go(self, i: int):
        last = self.pages.count() - 1
        i = max(0, min(i, last))
        self.pages.setCurrentIndex(i)
        self.dots.set_current(i)
        self.back_btn.setVisible(i > 0)
        self.next_btn.setVisible(i < last)
        self.skip_btn.setVisible(i < last)
        if i == last:
            self.first_choice.setFocus()
        else:
            self.next_btn.setFocus()

    def _finish(self, choice: str):
        self.choice = choice
        self.accept()

    # --- шаг 1: что это

    def _welcome_page(self) -> QWidget:
        page = QWidget()
        lay = QVBoxLayout(page)
        lay.setContentsMargins(0, 0, 0, 0)
        lay.setSpacing(14)
        logo = QLabel()
        logo.setPixmap(logo_pixmap(64, self.devicePixelRatioF()))
        lay.addWidget(logo)
        lay.addSpacing(4)
        lay.addWidget(label("Привет! Это Vesper", "h1"))
        lay.addWidget(label(
            "Он считает, сколько материалов нужно на прокачку персонажей и оружия, "
            "и делит ваш склад между ними. Всё в три шага:", "muted", wrap=True))
        lay.addSpacing(6)

        steps = QGridLayout()
        steps.setHorizontalSpacing(12)
        for col, (icon, title, text) in enumerate((
            ("plan", "1. План", "Добавьте персонажей и оружие и выберите, до какого уровня и талантов их качать."),
            ("box", "2. Склад", "Заберите материалы из игры одной кнопкой или введите вручную."),
            ("pie", "3. Распределение", "Смотрите, кому всего хватает, что докрафтить и что ещё нафармить."),
        )):
            frame, fl = card(16, 10)
            fl.addWidget(_icon_badge(icon, 40))
            fl.addWidget(label(title, "h2"))
            fl.addWidget(label(text, "muted", wrap=True))
            fl.addStretch(1)
            steps.addWidget(frame, 0, col)
            steps.setColumnStretch(col, 1)
        lay.addLayout(steps)
        lay.addStretch(1)
        lay.addWidget(label("Всё хранится у вас на компьютере. Входить в аккаунт не нужно.", "faint", wrap=True))
        return page

    # --- шаг 2: приоритет и алхимия

    def _priority_page(self, allow_craft: bool) -> QWidget:
        page = QWidget()
        lay = QVBoxLayout(page)
        lay.setContentsMargins(0, 0, 0, 0)
        lay.setSpacing(14)
        lay.addWidget(label("Порядок в плане важен", "h1"))
        lay.addWidget(label(
            "Первый в списке забирает всё, что ему нужно, остаток достаётся следующему. "
            "Порядок легко поменять перетаскиванием или стрелками.", "muted", wrap=True))

        demo, dl = card(18, 10)
        dl.addWidget(label(f"Например, на складе {PRIORITY_STOCK} книг:", "h2"))
        rows = QGridLayout()
        rows.setHorizontalSpacing(14)
        rows.setVerticalSpacing(10)
        left = PRIORITY_STOCK
        for r, (name, need) in enumerate(PRIORITY_EXAMPLE):
            got = min(need, left)
            left -= got
            rows.addWidget(label(f"{name}, нужно {need}"), r, 0)
            bar = ProgressBar(8)
            bar.set_value(got / need)
            rows.addWidget(bar, r, 1)
            color = GREEN if got == need else ORANGE if got else FAINT
            status = label(f"получит {got}" if got == need else f"получит {got}, не хватит {need - got}")
            status.setStyleSheet(f"color: {color};")
            rows.addWidget(status, r, 2)
        rows.setColumnStretch(1, 1)
        rows.setColumnMinimumWidth(1, 140)
        dl.addLayout(rows)
        lay.addWidget(demo)

        craft, cl = card(18, 10)
        self.craft_toggle = Toggle("Алхимия 3 → 1")
        self.craft_toggle.setChecked(allow_craft)
        cl.addWidget(self.craft_toggle)
        cl.addWidget(label(
            "Если старших материалов не хватает, Vesper посчитает крафт из младших. "
            "Переключатель потом есть слева внизу.", "muted", wrap=True))
        cl.addLayout(self._alchemy_chain())
        lay.addWidget(craft)

        beta = QHBoxLayout()
        beta.setSpacing(10)
        beta.addWidget(Badge("БЕТА", ACCENT), alignment=Qt.AlignmentFlag.AlignTop)
        beta.addWidget(label("Персонажи и оружие из утечек появятся сами с такой пометкой. "
                             "До выхода в игру их материалы могут поменяться.", "muted", wrap=True), 1)
        lay.addLayout(beta)
        lay.addStretch(1)
        return page

    def _alchemy_chain(self) -> QHBoxLayout:
        row = QHBoxLayout()
        row.setSpacing(10)
        chain = self.gd.family(ALCHEMY_EXAMPLE) if ALCHEMY_EXAMPLE in self.gd.materials else []
        counts = [3 ** (len(chain) - 1 - i) for i in range(len(chain))]  # 9 → 3 → 1
        for i, (mid, count) in enumerate(zip(chain, counts)):
            if i:
                arrow = QLabel()
                arrow.setPixmap(svg_pixmap("right", MUTED, 16))
                row.addWidget(arrow)
            m = self.gd.materials[mid]
            tile = IconLabel(self.icons, 40)
            tile.set_icon(m.icon, m.rarity)
            tile.setToolTip(m.name)
            row.addWidget(tile)
            row.addWidget(label(f"× {count}", "h2"))
        row.addStretch(1)
        return row

    # --- шаг 3: с чего начать

    def _start_page(self) -> QWidget:
        page = QWidget()
        lay = QVBoxLayout(page)
        lay.setContentsMargins(0, 0, 0, 0)
        lay.setSpacing(12)
        lay.addWidget(label("С чего начнём?", "h1"))
        lay.addWidget(label("Любой из этих шагов можно сделать и позже.", "muted", wrap=True))
        lay.addSpacing(4)

        if capture.helper_available():
            import_text = ("Нажмите «Начать», подтвердите права администратора и войдите в игру. "
                           "Vesper сам заберёт материалы, персонажей, оружие и мору.")
        else:
            import_text = "Загрузите файл GOOD, например из Irminsul, и Vesper заполнит склад по нему."
        choices = (
            ("download", "Забрать склад из игры", import_text, "Рекомендуем", IMPORT),
            ("user", "Добавить первого персонажа", "Выберите, кого качаем, а склад заполните потом.", "", ADD),
            ("sparkle", "Осмотреться самому", "Это окно можно открыть снова: «Ещё» → «Как пользоваться».", "", LOOK),
        )
        for icon, title, text, badge, choice in choices:
            c = ChoiceCard(icon, title, text, badge)
            c.clicked.connect(lambda ch=choice: self._finish(ch))
            lay.addWidget(c)
            if choice == IMPORT:
                self.first_choice = c
        lay.addStretch(1)
        return page
