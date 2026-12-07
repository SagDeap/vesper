"""Окно «Скачать все иконки»: заранее заполняет кеш, чтобы потом всё работало без ожидания и интернета.

Открывается из меню «Ещё» и из установщика (Vesper.exe --download-icons, окно закроется само).
"""

from __future__ import annotations

from PySide6.QtCore import QTimer
from PySide6.QtWidgets import QDialog, QHBoxLayout, QProgressBar, QVBoxLayout, QWidget

from ..gamedata import GameData
from ..i18n import tr
from .icons import IconStore
from .theme import GREEN, ORANGE, style_window
from .widgets import button, label

PARALLEL = 12


def all_icon_names(gd: GameData) -> list[str]:
    names = [m.icon for m in gd.materials.values()]
    for c in gd.characters.values():
        names.append(c.icon)
        names.extend(c.talent_icons)
    names.extend(w.icon for w in gd.weapons.values())
    names.extend(e.icon for e in gd.enemies.values())
    return list(dict.fromkeys(n for n in names if n))


class IconDownloadDialog(QDialog):
    def __init__(self, parent: QWidget | None, gd: GameData, icons: IconStore, auto_close: bool = False):
        super().__init__(parent)
        self.icons = icons
        self.auto_close = auto_close
        self.setWindowTitle(tr("Загрузка иконок"))
        self.setMinimumWidth(480)

        names = all_icon_names(gd)
        self.queue = [n for n in names if not icons.is_cached(n)]
        self.total = len(names)
        self.completed = self.total - len(self.queue)
        self.failed = 0
        self.in_flight = 0
        self.finished_all = False

        lay = QVBoxLayout(self)
        lay.setContentsMargins(24, 22, 24, 20)
        lay.setSpacing(12)
        lay.addWidget(label(tr("Загрузка иконок"), "h1"))
        lay.addWidget(label(tr("Скачаем иконки персонажей, оружия, материалов и врагов на диск, "
                               "чтобы потом всё открывалось сразу и без интернета."), "muted", wrap=True))
        self.bar = QProgressBar()
        self.bar.setRange(0, max(1, self.total))
        self.bar.setTextVisible(False)
        lay.addWidget(self.bar)
        self.status = label("", wrap=True)
        lay.addWidget(self.status)
        foot = QHBoxLayout()
        foot.addStretch(1)
        self.close_btn = button(tr("Отмена"))
        self.close_btn.clicked.connect(self.reject)
        foot.addWidget(self.close_btn)
        lay.addLayout(foot)
        self._update()
        QTimer.singleShot(0, self._pump)

    def showEvent(self, event):
        super().showEvent(event)
        style_window(self)

    def _pump(self):
        while self.in_flight < PARALLEL and self.queue:
            name = self.queue.pop()
            self.in_flight += 1
            self.icons.prefetch(name, self._on_done)
        if not self.queue and self.in_flight == 0:
            self._finish()

    def _on_done(self, ok: bool):
        self.in_flight -= 1
        self.completed += 1
        self.failed += 0 if ok else 1
        self._update()
        QTimer.singleShot(0, self._pump)  # не углубляем стек, если ответ пришёл синхронно

    def _update(self):
        self.bar.setValue(self.completed)
        text = tr("Скачано {done} из {total}", done=self.completed, total=self.total)
        if self.failed:
            text += tr(" · не удалось: {n}", n=self.failed)
        self.status.setText(text)

    def _finish(self):
        if self.finished_all:
            return
        self.finished_all = True
        if self.failed:
            self.status.setText(tr("Готово: {done} из {total}. {failed} не скачались, программа догрузит их позже, "
                                   "когда понадобятся.", done=self.completed - self.failed, total=self.total,
                                   failed=self.failed))
            self.status.setStyleSheet(f"color: {ORANGE};")
        else:
            self.status.setText(tr("Готово, все {total} иконок скачаны.", total=self.total))
            self.status.setStyleSheet(f"color: {GREEN};")
        self.close_btn.setText(tr("Готово"))
        self.close_btn.setObjectName("primary")
        self.close_btn.style().unpolish(self.close_btn)
        self.close_btn.style().polish(self.close_btn)
        self.close_btn.clicked.disconnect()
        self.close_btn.clicked.connect(self.accept)
        if self.auto_close:
            QTimer.singleShot(1500, self.accept)

    def reject(self):
        self.queue.clear()  # уже начатые загрузки досохранятся сами
        super().reject()
