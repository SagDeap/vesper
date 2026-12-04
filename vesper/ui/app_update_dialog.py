"""Новая версия программы: проверка на GitHub при запуске и окно «Вышла Vesper X.Y.Z»."""

from __future__ import annotations

import json
from pathlib import Path

from PySide6.QtCore import QObject, QUrl, Signal
from PySide6.QtGui import QDesktopServices
from PySide6.QtNetwork import QNetworkAccessManager, QNetworkReply, QNetworkRequest
from PySide6.QtWidgets import QDialog, QHBoxLayout, QProgressBar, QTextBrowser, QVBoxLayout, QWidget

from .. import __version__, app_update
from ..app_update import INSTALLER, PORTABLE, Release
from ..i18n import fmt_float, language, tr
from .icons import svg_icon
from .theme import BORDER, RED, SURFACE_2, style_window
from .widgets import button, label


def _request(url: str) -> QNetworkRequest:
    req = QNetworkRequest(QUrl(url))
    req.setRawHeader(b"User-Agent", f"Vesper/{__version__}".encode())
    req.setAttribute(QNetworkRequest.Attribute.RedirectPolicyAttribute,
                     QNetworkRequest.RedirectPolicy.NoLessSafeRedirectPolicy)  # GitHub отдаёт файлы через редирект
    return req


def _mb(n: int) -> str:
    return fmt_float(n / 2**20)


class UpdateChecker(QObject):
    """Один запрос к GitHub: found(Release) - есть новее, latest() - у нас последняя, failed(текст)."""

    found = Signal(object)
    latest = Signal()
    failed = Signal(str)

    def __init__(self, parent: QObject):
        super().__init__(parent)
        self.nam = QNetworkAccessManager(self)

    def check(self):
        req = _request(app_update.LATEST_URL)
        req.setRawHeader(b"Accept", b"application/vnd.github+json")
        req.setTransferTimeout(15000)
        reply = self.nam.get(req)
        reply.finished.connect(lambda: self._done(reply))

    def _done(self, reply: QNetworkReply):
        reply.deleteLater()
        if reply.error() != QNetworkReply.NetworkError.NoError:
            self.failed.emit(reply.errorString())
            return
        try:
            release = app_update.parse_release(json.loads(bytes(reply.readAll()).decode("utf-8")))
        except (ValueError, TypeError, AttributeError):
            self.failed.emit(tr("GitHub ответил что-то непонятное"))
            return
        if release and app_update.is_newer(release.tag):
            self.found.emit(release)
        else:
            self.latest.emit()


class AppUpdateDialog(QDialog):
    """После exec(): skipped - «Пропустить эту версию», ready - путь к скачанному файлу, который пора запускать."""

    def __init__(self, parent: QWidget, release: Release, kind: str | None):
        super().__init__(parent)
        self.release, self.kind = release, kind
        self.asset = release.assets.get(kind) if kind else None
        self.target = app_update.download_path(kind, self.asset) if self.asset else None
        self.skipped = False
        self.ready: Path | None = None
        self._reply: QNetworkReply | None = None
        self._file = None
        self.nam = QNetworkAccessManager(self)
        self.setWindowTitle(tr("Обновление Vesper"))
        self.resize(600, 520)

        lay = QVBoxLayout(self)
        lay.setContentsMargins(24, 22, 24, 20)
        lay.setSpacing(12)
        lay.addWidget(label(tr("Вышла Vesper {version}", version=release.version), "h1"))
        lay.addWidget(label(tr("У вас {version}. Что нового:", version=__version__), "muted"))
        notes = QTextBrowser()
        notes.setOpenExternalLinks(True)
        notes.setMarkdown(release.notes_for(language()) or tr("Описания нет, подробности на странице релиза."))
        notes.setStyleSheet(f"QTextBrowser {{ background: {SURFACE_2}; border: 1px solid {BORDER}; "
                            "border-radius: 10px; padding: 8px 10px; }")
        lay.addWidget(notes, 1)

        if self.target is None:
            how = (tr("Обновиться само не получится: папка с программой закрыта на запись. Скачайте новую версию "
                      "со страницы релиза.") if kind == PORTABLE else
                   tr("Вы запустили Vesper из исходников: подтяните изменения из git.") if kind is None else
                   tr("Скачайте новую версию со страницы релиза."))
        elif kind == INSTALLER:
            how = tr("Vesper скачает установщик, поставит его поверх и откроется снова. План и склад сохранятся.")
        else:
            how = tr("Vesper скачает {name} в ту же папку, откроет его, а старый файл удалит. "
                     "План и склад сохранятся.", name=self.asset.name)
        self.status = label(how, "muted", wrap=True)
        lay.addWidget(self.status)
        self.bar = QProgressBar()
        self.bar.setRange(0, 1000)
        self.bar.setTextVisible(False)
        self.bar.setVisible(False)
        lay.addWidget(self.bar)

        foot = QHBoxLayout()
        self.skip_btn = button(tr("Пропустить эту версию"), "ghost")
        self.skip_btn.clicked.connect(self._skip)
        foot.addWidget(self.skip_btn)
        foot.addStretch(1)
        self.later_btn = button(tr("Позже"))
        self.later_btn.clicked.connect(self.reject)
        foot.addWidget(self.later_btn)
        if self.target is None:
            self.go_btn = button(tr("Открыть страницу релиза"), "primary")
            self.go_btn.clicked.connect(self._open_page)
        else:
            self.go_btn = button(tr("Обновить"), "primary", svg_icon("download", "#ffffff"))
            self.go_btn.clicked.connect(self._download)
        self.go_btn.setDefault(True)
        foot.addWidget(self.go_btn)
        lay.addLayout(foot)

    def showEvent(self, event):
        super().showEvent(event)
        style_window(self)

    def _skip(self):
        self.skipped = True
        self.reject()

    def _open_page(self):
        QDesktopServices.openUrl(QUrl(self.release.page))
        self.reject()

    # --- скачивание

    def _download(self):
        part = self.target.with_name(self.target.name + ".part")
        try:
            self._file = part.open("wb")
        except OSError as exc:
            self._fail(tr("Не получилось создать файл: {error}", error=exc))
            return
        self.go_btn.setEnabled(False)
        self.skip_btn.setEnabled(False)
        self.later_btn.setText(tr("Отмена"))
        self.bar.setVisible(True)
        self.bar.setValue(0)
        self.status.setStyleSheet("")
        self.status.setText(tr("Скачиваю {name}…", name=self.asset.name))
        self._reply = self.nam.get(_request(self.asset.url))
        self._reply.readyRead.connect(self._write)
        self._reply.downloadProgress.connect(self._progress)
        self._reply.finished.connect(self._finished)

    def _write(self):
        if self._file and self._reply:
            self._file.write(bytes(self._reply.readAll()))

    def _progress(self, got: int, total: int):
        total = total if total > 0 else self.asset.size
        if total > 0:
            self.bar.setValue(int(got * 1000 / total))
            self.status.setText(tr("Скачиваю {name}: {done} из {total} МБ", name=self.asset.name, done=_mb(got),
                                   total=_mb(total)))

    def _finished(self):
        reply, self._reply = self._reply, None
        self._write_rest(reply)
        part = Path(self._file.name)
        self._file.close()
        self._file = None
        reply.deleteLater()
        if reply.error() != QNetworkReply.NetworkError.NoError:
            part.unlink(missing_ok=True)
            if reply.error() != QNetworkReply.NetworkError.OperationCanceledError:
                self._fail(tr("Не получилось скачать: {error}", error=reply.errorString()))
            return
        problem = app_update.check_file(part, self.asset)
        if problem:
            part.unlink(missing_ok=True)
            self._fail(tr("Скачанный файл повреждён: {problem}. Попробуйте ещё раз.", problem=problem))
            return
        try:
            part.replace(self.target)
        except OSError as exc:
            part.unlink(missing_ok=True)
            self._fail(tr("Не получилось сохранить файл: {error}", error=exc))
            return
        self.ready = self.target
        self.accept()

    def _write_rest(self, reply: QNetworkReply):
        if self._file:
            self._file.write(bytes(reply.readAll()))

    def _fail(self, text: str):
        self.bar.setVisible(False)
        self.status.setText(text)
        self.status.setStyleSheet(f"color: {RED};")
        self.go_btn.setEnabled(True)
        self.go_btn.setText(tr("Попробовать снова"))
        self.skip_btn.setEnabled(True)
        self.later_btn.setText(tr("Позже"))

    def reject(self):
        if self._reply is not None:  # «Отмена» во время скачивания
            self._reply.abort()
            self._fail(tr("Скачивание отменено."))
            self.status.setStyleSheet("")
            return
        super().reject()
