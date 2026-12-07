"""Общие виджеты: раскладка «потоком», степпер, переключатель, бейджи, прогресс, плашки материалов."""

from __future__ import annotations

from PySide6.QtCore import QEvent, QPoint, QRect, QRectF, QSize, Qt, QTimer, Signal
from PySide6.QtGui import QColor, QCursor, QIcon, QLinearGradient, QPainter
from PySide6.QtWidgets import (
    QAbstractSpinBox,
    QButtonGroup,
    QCheckBox,
    QFrame,
    QHBoxLayout,
    QLabel,
    QLayout,
    QPushButton,
    QSizePolicy,
    QSpinBox,
    QToolButton,
    QToolTip,
    QVBoxLayout,
    QWidget,
)

from .icons import IconStore, svg_pixmap
from .theme import ACCENT, ACCENT_2, BORDER_2, FAINT, GREEN, SURFACE_2, TEXT, rgba


class FlowLayout(QLayout):
    """Раскладывает виджеты слева направо с переносом строк. Скрытые пропускает."""

    def __init__(self, parent: QWidget | None = None, spacing: int = 8):
        super().__init__(parent)
        self._items = []
        self._spacing = spacing
        self.setContentsMargins(0, 0, 0, 0)

    def addItem(self, item):
        self._items.append(item)

    def count(self):
        return len(self._items)

    def itemAt(self, index):
        return self._items[index] if 0 <= index < len(self._items) else None

    def takeAt(self, index):
        return self._items.pop(index) if 0 <= index < len(self._items) else None

    def expandingDirections(self):
        return Qt.Orientation(0)

    def hasHeightForWidth(self):
        return True

    def heightForWidth(self, width):
        return self._layout(QRect(0, 0, width, 0), test_only=True)

    def setGeometry(self, rect):
        super().setGeometry(rect)
        self._layout(rect, test_only=False)

    def sizeHint(self):
        return self.minimumSize()

    def minimumSize(self):
        size = QSize()
        for item in self._visible():
            size = size.expandedTo(item.minimumSize())
        m = self.contentsMargins()
        return size + QSize(m.left() + m.right(), m.top() + m.bottom())

    def clear(self):
        while self._items:
            item = self._items.pop()
            if w := item.widget():
                discard_widget(w)

    def _visible(self):
        return [it for it in self._items if not (it.widget() and it.widget().isHidden())]

    def _layout(self, rect: QRect, test_only: bool) -> int:
        m = self.contentsMargins()
        area = rect.adjusted(m.left(), m.top(), -m.right(), -m.bottom())
        x, y, line_h = area.x(), area.y(), 0
        for item in self._visible():
            hint = item.sizeHint()
            if x + hint.width() > area.right() + 1 and line_h > 0:
                x = area.x()
                y += line_h + self._spacing
                line_h = 0
            if not test_only:
                item.setGeometry(QRect(QPoint(x, y), hint))
            x += hint.width() + self._spacing
            line_h = max(line_h, hint.height())
        return y + line_h - rect.y() + m.bottom()


def discard_widget(w: QWidget) -> None:
    """Убрать виджет насовсем. Именно hide(), а не setParent(None): у только что добавленного в раскладку
    виджета Qt уже запланировал показ, и без родителя он открылся бы отдельным окном."""
    w.hide()
    w.deleteLater()


def clear_layout(layout: QLayout) -> None:
    while layout.count():
        item = layout.takeAt(0)
        if w := item.widget():
            discard_widget(w)
        elif sub := item.layout():
            clear_layout(sub)


def label(text: str = "", name: str = "", wrap: bool = False) -> QLabel:
    lbl = QLabel(text)
    if name:
        lbl.setObjectName(name)
    lbl.setWordWrap(wrap)
    return lbl


class ElidedLabel(QLabel):
    """Подпись в одну строку: если не влезает, обрезается многоточием и не распирает строку."""

    def __init__(self, text: str = "", name: str = ""):
        super().__init__()
        if name:
            self.setObjectName(name)
        self._full = text
        self.setSizePolicy(QSizePolicy.Policy.Ignored, QSizePolicy.Policy.Preferred)
        self.setMinimumWidth(40)

    def full_text(self) -> str:
        return self._full

    def setText(self, text: str):
        self._full = text
        self._elide()

    def resizeEvent(self, event):
        super().resizeEvent(event)
        self._elide()

    def changeEvent(self, event):  # стиль (размер шрифта) приходит позже конструктора
        super().changeEvent(event)
        if event.type() in (QEvent.Type.FontChange, QEvent.Type.StyleChange):
            self._elide()

    def _elide(self):
        super().setText(self.fontMetrics().elidedText(self._full, Qt.TextElideMode.ElideRight, self.width()))


class IconStrip(QWidget):
    """Ряд «иконка + подпись» в одну строку. Что не влезает целиком, уходит в «+N»; первый пункт
    виден всегда, при нехватке места его подпись обрезается многоточием."""

    GAP = 10  # между пунктами
    PAD = 5  # между иконкой и подписью

    def __init__(self, icons: IconStore, items: list[tuple[str, int, str, str]], limit: int = 3, size: int = 20):
        """items - (иконка, редкость для фона, подпись, подсказка)."""
        super().__init__()
        self._size = size
        self._total = len(items)
        self._items: list[tuple[IconLabel, ElidedLabel]] = []
        for icon, rarity, text, tip in items[:limit]:
            pic = IconLabel(icons, size, self)
            pic.set_icon(icon, rarity)
            name = ElidedLabel(text, "faint")
            name.setParent(self)
            name.setMinimumWidth(0)
            for w in (pic, name):
                w.setToolTip(tip)
            self._items.append((pic, name))
        self._more = label("", "faint")
        self._more.setParent(self)
        self.setFixedHeight(size + 2)
        self.setSizePolicy(QSizePolicy.Policy.Ignored, QSizePolicy.Policy.Fixed)

    def resizeEvent(self, event):
        super().resizeEvent(event)
        self._place()

    def showEvent(self, event):  # подписи узнают свой шрифт только после стиля
        super().showEvent(event)
        self._place()

    def _text_width(self, lbl: QLabel, text: str) -> int:
        return lbl.fontMetrics().horizontalAdvance(text) + 2

    def _place(self):
        self.ensurePolished()
        width, h, x = self.width(), self.height(), 0
        shown = 0
        for i, (pic, name) in enumerate(self._items):
            rest = self._total - i - 1
            reserve = self.GAP + self._text_width(self._more, f"+{rest}") if rest else 0
            text_w = self._text_width(name, name.full_text())
            if i and x + self._size + self.PAD + text_w + reserve > width:
                break
            text_w = max(0, min(text_w, width - x - self._size - self.PAD - reserve))
            pic.setGeometry(x, (h - self._size) // 2, self._size, self._size)
            name.setGeometry(x + self._size + self.PAD, 0, text_w, h)
            x += self._size + self.PAD + text_w + self.GAP
            shown += 1
        for i, (pic, name) in enumerate(self._items):
            pic.setVisible(i < shown)
            name.setVisible(i < shown)
        rest = self._total - shown
        self._more.setText(f"+{rest}")
        self._more.setGeometry(x, 0, self._text_width(self._more, f"+{rest}"), h)
        self._more.setVisible(rest > 0)


def card(margins: int = 18, spacing: int = 12) -> tuple[QFrame, QVBoxLayout]:
    frame = QFrame()
    frame.setObjectName("card")
    lay = QVBoxLayout(frame)
    lay.setContentsMargins(margins, margins, margins, margins)
    lay.setSpacing(spacing)
    return frame, lay


def button(text: str, kind: str = "", icon: QIcon | None = None, tooltip: str = "") -> QPushButton:
    b = QPushButton(text)
    if kind:
        b.setObjectName(kind)
    if icon is not None:
        b.setIcon(icon)
        b.setIconSize(QSize(16, 16))
    if tooltip:
        b.setToolTip(tooltip)
    b.setCursor(Qt.CursorShape.PointingHandCursor)
    return b


class SpinBox(QSpinBox):
    """Спинбокс, который не меняет значение колесом мыши без фокуса и выделяет текст при входе."""

    def __init__(self, lo: int = 0, hi: int = 99_999, parent: QWidget | None = None):
        super().__init__(parent)
        self.setRange(lo, hi)
        self.setFocusPolicy(Qt.FocusPolicy.StrongFocus)
        self.setGroupSeparatorShown(True)
        self.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self.setButtonSymbols(QAbstractSpinBox.ButtonSymbols.NoButtons)

    def wheelEvent(self, event):
        if self.hasFocus():
            super().wheelEvent(event)
        else:
            event.ignore()

    def focusInEvent(self, event):
        super().focusInEvent(event)
        if event.reason() in (
            Qt.FocusReason.MouseFocusReason,
            Qt.FocusReason.TabFocusReason,
            Qt.FocusReason.BacktabFocusReason,
            Qt.FocusReason.ShortcutFocusReason,
        ):
            QTimer.singleShot(0, self.selectAll)


class Stepper(QFrame):
    """[−] значение [+]"""

    valueChanged = Signal(int)

    def __init__(self, lo: int, hi: int, value_width: int = 40):
        super().__init__()
        self.setObjectName("stepper")
        lay = QHBoxLayout(self)
        lay.setContentsMargins(3, 3, 3, 3)
        lay.setSpacing(0)
        self.minus = QToolButton()
        self.minus.setText("−")
        self.plus = QToolButton()
        self.plus.setText("+")
        for b in (self.minus, self.plus):
            b.setObjectName("stepBtn")
            b.setAutoRepeat(True)
            b.setCursor(Qt.CursorShape.PointingHandCursor)
        self.spin = SpinBox(lo, hi)
        self.spin.setObjectName("stepValue")
        self.spin.setFixedWidth(value_width)
        self.spin.setFrame(False)
        lay.addWidget(self.minus)
        lay.addWidget(self.spin)
        lay.addWidget(self.plus)
        self.minus.clicked.connect(self.spin.stepDown)
        self.plus.clicked.connect(self.spin.stepUp)
        self.spin.valueChanged.connect(self._changed)
        self.setSizePolicy(QSizePolicy.Policy.Fixed, QSizePolicy.Policy.Fixed)

    def _changed(self, v: int):
        self.minus.setEnabled(v > self.spin.minimum())
        self.plus.setEnabled(v < self.spin.maximum())
        self.valueChanged.emit(v)

    def value(self) -> int:
        return self.spin.value()

    def setValue(self, v: int):
        self.spin.setValue(v)
        self.minus.setEnabled(self.spin.value() > self.spin.minimum())
        self.plus.setEnabled(self.spin.value() < self.spin.maximum())

    def setMaximum(self, v: int):
        self.spin.setMaximum(v)
        self.plus.setEnabled(self.spin.value() < v)

    def maximum(self) -> int:
        return self.spin.maximum()


class Toggle(QCheckBox):
    """Переключатель-«таблетка»."""

    def __init__(self, text: str = ""):
        super().__init__(text)
        self.setCursor(Qt.CursorShape.PointingHandCursor)

    def sizeHint(self):
        fm = self.fontMetrics()
        w = 36 + (10 + fm.horizontalAdvance(self.text()) if self.text() else 0)
        return QSize(w, max(24, fm.height() + 4))

    def minimumSizeHint(self):
        return self.sizeHint()

    def hitButton(self, pos):
        return self.rect().contains(pos)

    def paintEvent(self, event):
        p = QPainter(self)
        p.setRenderHint(QPainter.RenderHint.Antialiasing)
        h = self.height()
        track = QRectF(0, (h - 20) / 2, 36, 20)
        on, enabled = self.isChecked(), self.isEnabled()
        p.setOpacity(1.0 if enabled else 0.35)
        p.setPen(Qt.PenStyle.NoPen)
        p.setBrush(QColor(ACCENT if on else BORDER_2))
        p.drawRoundedRect(track, 10, 10)
        knob_x = track.left() + (18 if on else 2)
        p.setBrush(QColor("#ffffff" if on else "#c9cede"))
        p.drawEllipse(QRectF(knob_x, track.top() + 2, 16, 16))
        if self.text():
            p.setPen(QColor(TEXT if enabled else FAINT))
            p.drawText(QRect(46, 0, self.width() - 46, h), Qt.AlignmentFlag.AlignVCenter, self.text())
        p.end()


class HelpMark(QLabel):
    """Значок «?»: объяснение показывается сразу при наведении, без обычной задержки подсказки."""

    def __init__(self, text: str, size: int = 15):
        super().__init__()
        self.setPixmap(svg_pixmap("help", FAINT, size))
        self.setFixedSize(size, size)
        self.setToolTip(text)
        self.setCursor(Qt.CursorShape.WhatsThisCursor)

    def enterEvent(self, event):
        super().enterEvent(event)
        QToolTip.showText(QCursor.pos(), self.toolTip(), self)


class Badge(QLabel):
    def __init__(self, text: str, color: str, solid: bool = False):
        super().__init__(text)
        bg = color if solid else rgba(color, 0.16)
        fg = "#ffffff" if solid else color
        self.setStyleSheet(
            f"background: {bg}; color: {fg}; border-radius: 8px; padding: 2px 8px; font-size: 8.5pt; font-weight: 600;"
        )
        self.setSizePolicy(QSizePolicy.Policy.Fixed, QSizePolicy.Policy.Fixed)


class ProgressBar(QWidget):
    def __init__(self, height: int = 6):
        super().__init__()
        self._value = 0.0
        self.setFixedHeight(height)
        self.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Fixed)

    def set_value(self, value: float):
        self._value = max(0.0, min(1.0, value))
        self.update()

    def paintEvent(self, event):
        p = QPainter(self)
        p.setRenderHint(QPainter.RenderHint.Antialiasing)
        r = QRectF(self.rect())
        radius = r.height() / 2
        p.setPen(Qt.PenStyle.NoPen)
        p.setBrush(QColor(SURFACE_2))
        p.drawRoundedRect(r, radius, radius)
        if self._value > 0:
            fill = QRectF(r.left(), r.top(), max(r.height(), r.width() * self._value), r.height())
            if self._value >= 1:
                p.setBrush(QColor(GREEN))
            else:
                g = QLinearGradient(fill.topLeft(), fill.topRight())
                g.setColorAt(0, QColor(ACCENT))
                g.setColorAt(1, QColor(ACCENT_2))
                p.setBrush(g)
            p.drawRoundedRect(fill, radius, radius)
        p.end()


class Segmented(QFrame):
    changed = Signal(int)

    def __init__(self, labels: list[str], current: int = 0):
        super().__init__()
        self.setObjectName("segmented")
        lay = QHBoxLayout(self)
        lay.setContentsMargins(3, 3, 3, 3)
        lay.setSpacing(2)
        self.group = QButtonGroup(self)
        self.group.setExclusive(True)
        for i, text in enumerate(labels):
            b = QPushButton(text)
            b.setObjectName("seg")
            b.setCheckable(True)
            b.setCursor(Qt.CursorShape.PointingHandCursor)
            b.setChecked(i == current)
            self.group.addButton(b, i)
            lay.addWidget(b)
        self.group.idClicked.connect(self.changed.emit)
        self.setSizePolicy(QSizePolicy.Policy.Fixed, QSizePolicy.Policy.Fixed)

    def current(self) -> int:
        return self.group.checkedId()


class IconLabel(QLabel):
    """Плашка-иконка. Загружает картинку при первом показе."""

    def __init__(self, icons: IconStore, size: int, parent: QWidget | None = None):
        super().__init__(parent)
        self._icons = icons
        self._size = size
        self._pending: tuple[str, int] | None = None
        self.setFixedSize(size, size)

    def set_icon(self, name: str, rarity: int) -> None:
        self._pending = (name, rarity)
        if self.isVisible():
            self._load()

    def showEvent(self, event):
        super().showEvent(event)
        self._load()

    def _load(self):
        if self._pending:
            name, rarity = self._pending
            self._pending = None
            self._icons.tile(name, rarity, self._size, self.setPixmap)


def set_item_icon(icons: IconStore, item, name: str, rarity: int, size: int, column: int | None = None) -> None:
    """Иконка для QListWidgetItem / QTreeWidgetItem."""

    def apply(pm):
        if column is None:
            item.setIcon(QIcon(pm))
        else:
            item.setIcon(column, QIcon(pm))

    icons.tile(name, rarity, size, apply)


class MaterialChip(QFrame):
    """Иконка материала с количеством и необязательной строкой статуса."""

    def __init__(self, icons: IconStore, icon: str, rarity: int, count_text: str, tooltip: str,
                 status: str = "", status_color: str = "", width: int = 86):
        super().__init__()
        self.setObjectName("chip")
        self.setFixedWidth(width)
        self.setToolTip(tooltip)
        lay = QVBoxLayout(self)
        lay.setContentsMargins(6, 8, 6, 6)
        lay.setSpacing(3)
        pic = IconLabel(icons, 54)
        pic.set_icon(icon, rarity)
        lay.addWidget(pic, alignment=Qt.AlignmentFlag.AlignHCenter)
        count = QLabel(count_text)
        count.setAlignment(Qt.AlignmentFlag.AlignCenter)
        count.setStyleSheet("font-weight: 600;")
        lay.addWidget(count)
        st = QLabel(status or " ")
        st.setAlignment(Qt.AlignmentFlag.AlignCenter)
        st.setStyleSheet(f"color: {status_color or FAINT}; font-size: 8.5pt; font-weight: 600;")
        lay.addWidget(st)
        self.setSizePolicy(QSizePolicy.Policy.Fixed, QSizePolicy.Policy.Fixed)
