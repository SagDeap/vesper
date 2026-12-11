"""Автоимпорт в окне: тумблер со строкой статуса в боковой панели и плашка «Обновлено из игры»."""

from __future__ import annotations

from datetime import datetime

from PySide6.QtCore import QEvent, QObject, Qt, QTimer, Signal
from PySide6.QtWidgets import QFrame, QHBoxLayout, QLabel, QVBoxLayout, QWidget

from ..auto_import import FAILED, LIVE, LOST, OFF, PROBLEM, READING, WAITING, WatchStatus, updated_ago
from ..i18n import tr
from .theme import ACCENT, BORDER_2, FAINT, GREEN, MUTED, ORANGE, RED, SURFACE_2, TEXT
from .widgets import Toggle, label

DOT = "●"


class AutoImportPanel(QWidget):
    """Тумблер «Автоимпорт из игры» и под ним одна строка: что сейчас делает помощник."""

    toggled = Signal(bool)
    retry = Signal()

    def __init__(self, checked: bool, available: bool):
        super().__init__()
        lay = QVBoxLayout(self)
        lay.setContentsMargins(0, 0, 0, 0)
        lay.setSpacing(2)
        self.toggle = Toggle(tr("Автоимпорт из игры"))
        self.toggle.setChecked(checked and available)
        self.toggle.setEnabled(available)
        self.toggle.setToolTip(
            tr("Пока Vesper открыт, склад, уровни и таланты сами обновляются при каждом входе в мир, "
               "как после ручного импорта. Помощнику захвата нужны права администратора: Windows спросит "
               "их при запуске Vesper.") if available else
            tr("Помощник захвата не найден. Он входит в сборку Vesper для Windows.")
        )
        self.toggle.toggled.connect(self.toggled)
        lay.addWidget(self.toggle)
        self.status = label("", "faint", wrap=True)
        self.status.setTextFormat(Qt.TextFormat.RichText)
        self.status.setContentsMargins(46, 0, 0, 0)  # под текстом тумблера, а не под «таблеткой»
        self.status.linkActivated.connect(lambda _: self.retry.emit())
        lay.addWidget(self.status)
        self.status.setVisible(False)

    def show_status(self, status: WatchStatus, updated_at: datetime | None, now: datetime | None = None) -> None:
        if status.kind == OFF or not self.toggle.isChecked():
            self.status.setVisible(False)
            return
        if status.kind == FAILED:
            html = (f"<span style='color:{RED}'>{status.text}</span><br>"
                    f"<a style='color:{ACCENT}' href='retry'>{tr('запустить снова')}</a>")
        elif status.kind in (PROBLEM, LOST):
            html = f"<span style='color:{ORANGE}'>{DOT} {status.text}</span>"
        else:
            color = {WAITING: GREEN, READING: ACCENT, LIVE: GREEN}.get(status.kind, FAINT)
            html = f"<span style='color:{color}'>{DOT}</span> {status.text}"
            if status.kind == WAITING and updated_at is not None:
                html += "<br>" + tr("обновлено в {time}", time=updated_at.strftime("%H:%M"))
        if status.kind in (LIVE, LOST) and updated_at is not None:
            html += "<br>" + updated_ago(updated_at, now or datetime.now())
        self.status.setText(html)
        self.status.setToolTip(status.detail)
        self.status.setVisible(True)


class Toast(QFrame):
    """Плашка внизу окна на несколько секунд. Дочерний виджет окна, а не отдельное окно: так она не
    перехватывает фокус и уезжает вместе с окном. Клик закрывает её сразу. Живые пачки приходят, пока
    человек в игре, поэтому в фоновом окне секунды пойдут, только когда в него вернутся."""

    def __init__(self, parent: QWidget, seconds: int = 6):
        super().__init__(parent)
        self.setObjectName("toast")
        self.setStyleSheet(
            f"QFrame#toast {{ background: {SURFACE_2}; border: 1px solid {BORDER_2}; border-radius: 12px; }}"
            "QLabel { background: transparent; border: none; }"
        )
        lay = QHBoxLayout(self)
        lay.setContentsMargins(16, 10, 16, 10)
        lay.setSpacing(10)
        icon = QLabel(DOT)
        icon.setStyleSheet(f"color: {GREEN};")
        lay.addWidget(icon)
        self.text = label("")
        self.text.setTextFormat(Qt.TextFormat.RichText)
        self.text.setStyleSheet(f"color: {TEXT};")
        lay.addWidget(self.text, 1)
        self._timer = QTimer(self, singleShot=True, interval=seconds * 1000)
        self._timer.timeout.connect(self.hide)
        self.setCursor(Qt.CursorShape.PointingHandCursor)
        parent.installEventFilter(self)
        self.hide()

    def show_message(self, title: str, text: str) -> None:
        self.text.setText(f"<b>{title}</b> <span style='color:{MUTED}'>{text}</span>")
        self._place()
        self.show()
        self.raise_()
        if self.isActiveWindow():
            self._timer.start()
        else:
            self._timer.stop()  # прошлая плашка могла уже отсчитывать

    def _place(self) -> None:
        """По ширине текста, но не шире 560: длинная сводка переносится на вторую строку."""
        area = self.parentWidget().rect()
        limit = min(560, area.width() - 48)
        self.setMinimumSize(0, 0)
        self.setMaximumSize(16777215, 16777215)
        self.text.setWordWrap(False)
        natural = self.sizeHint().width()
        self.text.setWordWrap(natural > limit)
        width = min(natural, limit)
        height = self.layout().totalHeightForWidth(width) if natural > limit else self.sizeHint().height()
        self.setFixedSize(width, height)
        self.move(area.right() - width - 24, area.bottom() - height - 24)

    def eventFilter(self, obj: QObject, event: QEvent) -> bool:
        if event.type() == QEvent.Type.Resize and self.isVisible():
            self._place()
        elif event.type() == QEvent.Type.WindowActivate and not self.isHidden() and not self._timer.isActive():
            self._timer.start()
        return False

    def mousePressEvent(self, event):
        self.hide()
