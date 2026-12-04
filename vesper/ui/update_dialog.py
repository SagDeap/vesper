"""Окно «Обновить базу»: загрузка свежих данных в фоновом потоке."""

from __future__ import annotations

from PySide6.QtCore import QThread, Signal
from PySide6.QtWidgets import QDialog, QHBoxLayout, QPlainTextEdit, QProgressBar, QVBoxLayout, QWidget

from .. import updater
from ..i18n import is_en, tr
from .icons import svg_icon
from .theme import GREEN, RED, style_window
from .widgets import Toggle, button, label


class UpdateWorker(QThread):
    progress = Signal(str, float)  # текст, доля (-1 - неизвестно)
    finished_ok = Signal(dict)
    failed = Signal(str)

    def __init__(self, force: bool):
        super().__init__()
        self.force = force

    def run(self):
        try:
            result = updater.update_all(lambda text, frac: self.progress.emit(text, -1.0 if frac is None else frac), self.force)
        except Exception as exc:
            self.failed.emit(str(exc))
        else:
            self.finished_ok.emit(result)


class UpdateDialog(QDialog):
    updated = Signal()

    def __init__(self, parent: QWidget | None = None, first_run: bool = False):
        super().__init__(parent)
        self.setWindowTitle(tr("Обновление базы"))
        self.resize(620, 540)
        self._worker: UpdateWorker | None = None

        lay = QVBoxLayout(self)
        lay.setContentsMargins(24, 22, 24, 20)
        lay.setSpacing(12)
        lay.addWidget(label(tr("Обновление базы"), "h1"))
        intro = (
            tr("Сначала нужно скачать игровые данные, это около 40 МБ.") + "\n\n" if first_run else ""
        ) + tr(
            "Вышедшие персонажи и оружие берутся из genshin-db, оттуда же русские названия и рецепты алхимии. "
            "Их качаем, только если вышла новая версия."
        ) + "\n\n" + tr(
            "Бета приходит с nanoka.cc: персонажи, оружие и материалы из утечек. Названия там пока на английском."
        )
        lay.addWidget(label(intro, "muted", wrap=True))
        self.force = Toggle(tr("Скачать genshin-db заново, даже если версия та же"))
        lay.addWidget(self.force)

        self.bar = QProgressBar()
        self.bar.setRange(0, 1000)
        self.bar.setValue(0)
        self.bar.setTextVisible(False)
        lay.addWidget(self.bar)
        self.status = label("", "muted", wrap=True)
        lay.addWidget(self.status)
        self.log = QPlainTextEdit()
        self.log.setReadOnly(True)
        self.log.setMaximumBlockCount(500)
        lay.addWidget(self.log, 1)

        buttons = QHBoxLayout()
        buttons.addStretch(1)
        self.close_btn = button(tr("Закрыть"))
        self.start_btn = button(tr("Обновить"), "primary", svg_icon("refresh", "#ffffff"))
        buttons.addWidget(self.close_btn)
        buttons.addWidget(self.start_btn)
        lay.addLayout(buttons)
        self.close_btn.clicked.connect(self.reject)
        self.start_btn.clicked.connect(self.start)

    def showEvent(self, event):
        super().showEvent(event)
        style_window(self)

    def start(self):
        self.start_btn.setEnabled(False)
        self.close_btn.setEnabled(False)
        self.force.setEnabled(False)
        self.bar.setRange(0, 0)
        self.log.clear()
        self._worker = UpdateWorker(self.force.isChecked())
        self._worker.progress.connect(self._on_progress)
        self._worker.finished_ok.connect(self._on_done)
        self._worker.failed.connect(self._on_failed)
        self._worker.start()

    def _on_progress(self, text: str, frac: float):
        if frac < 0:
            self.bar.setRange(0, 0)
            self.log.appendPlainText(text)
        else:
            self.bar.setRange(0, 1000)
            self.bar.setValue(int(frac * 1000))
        self.status.setText(text)

    def _finish(self):
        self.bar.setRange(0, 1000)
        self.close_btn.setEnabled(True)
        self.start_btn.setEnabled(True)
        self.force.setEnabled(True)

    def _on_done(self, result: dict):
        self._finish()
        self.bar.setValue(1000)
        rel = result["released"]
        text = tr("Готово. Релиз: игра {game} (genshin-db {db}).", game=rel.get("game_version", "?"),
                  db=rel.get("genshin_db", "?"))
        if beta := result.get("beta"):
            suffix = "_en" if is_en() else ""
            names = ", ".join(beta["characters" + suffix] + beta["weapons" + suffix]) or tr("нет новых")
            text += "\n" + tr("Бета {version}: {names}.", version=beta["version"], names=names)
        elif result.get("beta_error"):
            text += "\n" + tr("Бету загрузить не удалось: {error}", error=result["beta_error"])
        self.status.setText(text)
        self.status.setStyleSheet(f"color: {GREEN};")
        self.start_btn.setVisible(False)
        self.close_btn.setText(tr("Готово"))
        self.close_btn.setObjectName("primary")
        self.close_btn.style().unpolish(self.close_btn)
        self.close_btn.style().polish(self.close_btn)
        self.close_btn.clicked.disconnect()
        self.close_btn.clicked.connect(self.accept)
        self.updated.emit()

    def _on_failed(self, error: str):
        self._finish()
        self.status.setText(tr("Не получилось: {error}\nПроверьте интернет и попробуйте ещё раз.", error=error))
        self.status.setStyleSheet(f"color: {RED};")

    def reject(self):
        if self._worker and self._worker.isRunning():
            return  # не закрываем посреди записи файлов
        super().reject()
