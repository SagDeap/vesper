"""Картинки по адресу: баннеры событий, обложки новостей, календарь со стрима.

Качаются, когда их надо показать, и ложатся на диск уменьшенными (баннер в игре весит около мегабайта).
Что не открывали несколько месяцев, удаляется: события уходят, их картинки больше не нужны.
"""

from __future__ import annotations

import hashlib
import os
import time
from pathlib import Path
from typing import Callable

from PySide6.QtCore import QObject, QUrl, Qt
from PySide6.QtGui import QColor, QImage, QPainter, QPixmap
from PySide6.QtNetwork import QNetworkAccessManager, QNetworkReply, QNetworkRequest

from ..updater import USER_AGENT
from .icons import _dpr, _safe_call
from .theme import SURFACE_2

KEEP_DAYS = 120
OSS_HOSTS = ("upload-os-bbs.hoyolab.com",)  # HoYoLAB умеет отдавать картинку сразу нужной ширины

PixmapCallback = Callable[[QPixmap], None]


def sized_url(url: str, width: int) -> str:
    if any(host in url for host in OSS_HOSTS) and "?" not in url:
        return f"{url}?x-oss-process=image/resize,w_{width}"
    return url


class ImageStore(QObject):
    def __init__(self, folder: Path, parent: QObject | None = None):
        super().__init__(parent)
        self._dir = folder
        self._nam = QNetworkAccessManager(self)
        self._mem: dict[str, QPixmap] = {}
        self._waiting: dict[str, list[PixmapCallback]] = {}
        self._failed: set[str] = set()
        try:
            self._dir.mkdir(parents=True, exist_ok=True)
            self._prune()
        except OSError:
            pass

    def _prune(self):
        old = time.time() - KEEP_DAYS * 86400
        for path in self._dir.glob("*.jpg"):
            if path.stat().st_mtime < old:
                path.unlink(missing_ok=True)

    def get(self, url: str, width: int, callback: PixmapCallback) -> None:
        """Картинка не шире width (в точках интерфейса). Колбэк зовётся, когда она есть: сразу или после загрузки."""
        px = round(width * min(_dpr(), 2.0))
        key = f"{url}@{px}"
        if not url or key in self._failed:
            return
        if key in self._mem:
            _safe_call(callback, self._mem[key])
            return
        if key in self._waiting:
            self._waiting[key].append(callback)
            return
        path = self._dir / f"{hashlib.sha1(key.encode()).hexdigest()}.jpg"
        if path.exists():
            pm = QPixmap(str(path))
            if not pm.isNull():
                try:
                    os.utime(path)  # открывали - значит, ещё нужна
                except OSError:
                    pass
                self._mem[key] = pm
                _safe_call(callback, pm)
                return
        self._waiting[key] = [callback]
        req = QNetworkRequest(QUrl(sized_url(url, px)))
        req.setHeader(QNetworkRequest.KnownHeaders.UserAgentHeader, USER_AGENT)
        req.setTransferTimeout(30000)
        reply = self._nam.get(req)
        reply.finished.connect(lambda: self._on_reply(reply, key, px, path))

    def _on_reply(self, reply: QNetworkReply, key: str, px: int, path: Path) -> None:
        data = bytes(reply.readAll().data())
        ok = reply.error() == QNetworkReply.NetworkError.NoError
        reply.deleteLater()
        img = QImage()
        if not ok or not img.loadFromData(data):
            self._failed.add(key)
            self._waiting.pop(key, None)
            return
        if img.width() > px:
            img = img.scaledToWidth(px, Qt.TransformationMode.SmoothTransformation)
        flat = QImage(img.size(), QImage.Format.Format_RGB32)  # в JPEG нет прозрачности: подложка как у карточек
        flat.fill(QColor(SURFACE_2))
        p = QPainter(flat)
        p.drawImage(0, 0, img)
        p.end()
        try:
            flat.save(str(path), "JPG", 88)
        except OSError:
            pass
        pm = QPixmap.fromImage(flat)
        self._mem[key] = pm
        for cb in self._waiting.pop(key, []):
            _safe_call(cb, pm)
