"""Окно «Поделиться»: карточка цели картинкой, её превью, «Скопировать» и «Сохранить PNG…».

Сначала докачивает арт и иконки (IconStore.prefetch), потом рисует: пустых квадратов на картинке быть не должно.
Что так и не скачалось (нет сети), карточка заменит сама: арт - иконкой, иконку - плашкой редкости.
На медленной сети арт может качаться до минуты (по 20 секунд на источник), поэтому через WAIT_MS рисуем
из того, что уже есть, а догрузилось остальное - рисуем заново.
"""

from __future__ import annotations

from pathlib import Path

from PySide6.QtCore import QMargins, QSize, QStandardPaths, Qt, QTimer, Signal
from PySide6.QtGui import QGuiApplication, QImage, QPixmap
from PySide6.QtWidgets import QDialog, QFileDialog, QHBoxLayout, QLabel, QMessageBox, QVBoxLayout, QWidget

from ..i18n import tr
from ..share_card import ShareCard, file_name, image_names
from .icons import IconStore, svg_icon
from .share_card import render
from .theme import BORDER, MUTED, SURFACE, TEXT, style_window
from .widgets import button, label

PREVIEW = QSize(800, 450)
COPIED_MS = 2000  # сколько кнопка показывает «Скопировано»
WAIT_MS = 10_000  # дольше картинки не ждём


class ShareDialog(QDialog):
    ready = Signal()  # картинка нарисована

    def __init__(self, parent: QWidget | None, icons: IconStore, card: ShareCard):
        super().__init__(parent)
        self.icons, self.card = icons, card
        self.image: QImage | None = None
        self._names = image_names(card)
        self._pending = len(self._names)
        self.setWindowTitle(tr("Поделиться"))

        lay = QVBoxLayout(self)
        lay.setContentsMargins(24, 22, 24, 20)
        lay.setSpacing(12)
        lay.addWidget(label(tr("Поделиться"), "h1"))
        lay.addWidget(label(tr("Картинку можно вставить в Discord или Telegram через Ctrl+V."), "muted", wrap=True))
        self.preview = QLabel(tr("Готовлю картинку…"))
        self.preview.setFixedSize(PREVIEW.grownBy(QMargins(1, 1, 1, 1)))  # рамка видна, где кончается картинка
        self.preview.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self.preview.setStyleSheet(f"background: {SURFACE}; border: 1px solid {BORDER}; color: {MUTED};")
        lay.addWidget(self.preview)
        foot = QHBoxLayout()
        foot.setSpacing(8)
        foot.addStretch(1)
        self.save_btn = button(tr("Сохранить PNG…"), "", svg_icon("download", TEXT))
        self.copy_btn = button(tr("Скопировать"), "primary", svg_icon("copy", "#ffffff"))
        for b in (self.save_btn, self.copy_btn):
            b.setEnabled(False)
            foot.addWidget(b)
        lay.addLayout(foot)
        self.save_btn.clicked.connect(self._save)
        self.copy_btn.clicked.connect(self._copy)

        if not self._names:
            QTimer.singleShot(0, self, self._render)
        else:
            QTimer.singleShot(WAIT_MS, self, self._render_if_waiting)
        for name in self._names:  # уже скачанное отвечает сразу, остальное - когда придёт из сети
            icons.prefetch(name, self._on_image)

    def showEvent(self, event):
        super().showEvent(event)
        style_window(self)

    def _on_image(self, ok: bool):
        self._pending -= 1
        if self._pending == 0:
            QTimer.singleShot(0, self, self._render)  # prefetch мог ответить синхронно, посреди цикла

    def _render_if_waiting(self):
        if self.image is None:
            self._render()

    def _render(self):
        images = {name: pm for name in self._names if (pm := self.icons.load(name)) is not None}
        self.image = render(self.card, images)
        dpr = self.devicePixelRatioF()
        pm = QPixmap.fromImage(self.image.scaled(PREVIEW * dpr, Qt.AspectRatioMode.KeepAspectRatio,
                                                 Qt.TransformationMode.SmoothTransformation))
        pm.setDevicePixelRatio(dpr)
        self.preview.setPixmap(pm)
        self.save_btn.setEnabled(True)
        self.copy_btn.setEnabled(True)
        self.ready.emit()

    def _copy(self):
        QGuiApplication.clipboard().setImage(self.image)
        self.copy_btn.setText(tr("Скопировано"))
        QTimer.singleShot(COPIED_MS, self, lambda: self.copy_btn.setText(tr("Скопировать")))

    def _save(self):
        folder = QStandardPaths.writableLocation(QStandardPaths.StandardLocation.PicturesLocation)
        path, _ = QFileDialog.getSaveFileName(self, tr("Сохранить картинку"), str(Path(folder) / file_name(self.card.name)),
                                              tr("Картинка PNG (*.png)"))
        if not path:
            return
        if not path.lower().endswith(".png"):
            path += ".png"
        if not self.image.save(path, "PNG"):
            QMessageBox.warning(self, tr("Поделиться"), tr("Не удалось сохранить файл."))
