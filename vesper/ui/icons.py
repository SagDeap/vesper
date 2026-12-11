"""Иконки: игровые (из сети с кешем на диске, на плашке редкости) и векторные значки интерфейса."""

from __future__ import annotations

from pathlib import Path
from typing import Callable

from PySide6.QtCore import QByteArray, QObject, QRectF, Qt, QUrl
from PySide6.QtGui import QColor, QGuiApplication, QIcon, QLinearGradient, QPainter, QPainterPath, QPixmap
from PySide6.QtNetwork import QNetworkAccessManager, QNetworkReply, QNetworkRequest
from PySide6.QtSvg import QSvgRenderer

from .theme import RARITY_BG

# Порядок важен: yatta/enka - вышедший контент, nanoka - бета
SOURCES = (
    "https://gi.yatta.moe/assets/UI/{}.png",
    "https://enka.network/ui/{}.png",
    "https://static.nanoka.cc/assets/gi/{}.webp",
)
# Враги у yatta лежат в своей папке, у enka их нет
MONSTER_SOURCES = (
    "https://gi.yatta.moe/assets/UI/monster/{}.png",
    "https://static.nanoka.cc/assets/gi/{}.webp",
)

PixmapCallback = Callable[[QPixmap], None]


def sources_for(name: str) -> tuple[str, ...]:
    return MONSTER_SOURCES if name.startswith("UI_MonsterIcon_") else SOURCES


def _safe_call(cb: PixmapCallback, pm: QPixmap) -> None:
    try:
        cb(pm)
    except RuntimeError:  # виджет уже удалён
        pass


def _dpr() -> float:
    screen = QGuiApplication.primaryScreen()
    return screen.devicePixelRatio() if screen else 1.0


class IconStore(QObject):
    def __init__(self, cache_dir: Path, parent: QObject | None = None):
        super().__init__(parent)
        self._dir = cache_dir
        self._dir.mkdir(parents=True, exist_ok=True)
        self._nam = QNetworkAccessManager(self)
        self._raw: dict[str, QPixmap] = {}
        self._failed: set[str] = set()
        self._waiting: dict[str, list[PixmapCallback]] = {}
        self._done: dict[str, list[Callable[[bool], None]]] = {}  # ждут только факта загрузки (prefetch)
        self._tiles: dict[tuple[str, int, int], QPixmap] = {}

    # --- исходные картинки

    def raw(self, name: str, callback: PixmapCallback) -> None:
        if not name or name in self._failed:
            return
        if name in self._raw:
            _safe_call(callback, self._raw[name])
            return
        if name in self._waiting:
            self._waiting[name].append(callback)
            return
        for ext in ("png", "webp"):
            path = self._dir / f"{name}.{ext}"
            if path.exists():
                pm = QPixmap(str(path))
                if not pm.isNull():
                    self._raw[name] = pm
                    _safe_call(callback, pm)
                    return
        self._waiting[name] = [callback]
        self._fetch(name, 0)

    def load(self, name: str) -> QPixmap | None:
        """Картинка из памяти или с диска, без сети. В память не кладём: арт с молитвы занимает до 8 МБ."""
        if name in self._raw:
            return self._raw[name]
        for ext in ("png", "webp"):
            path = self._dir / f"{name}.{ext}"
            if name and path.exists():
                pm = QPixmap(str(path))
                if not pm.isNull():
                    return pm
        return None

    def is_cached(self, name: str) -> bool:
        return name in self._raw or any((self._dir / f"{name}.{ext}").exists() for ext in ("png", "webp"))

    def prefetch(self, name: str, done: Callable[[bool], None]) -> None:
        """Скачать иконку на диск, не держа её в памяти; done(успех) вызывается по завершении."""
        if not name or name in self._failed:
            done(False)
            return
        if self.is_cached(name):
            done(True)
            return
        self._done.setdefault(name, []).append(done)
        if name not in self._waiting:
            self._waiting[name] = []
            self._fetch(name, 0)

    def _fetch(self, name: str, source: int) -> None:
        req = QNetworkRequest(QUrl(sources_for(name)[source].format(name)))
        req.setHeader(QNetworkRequest.KnownHeaders.UserAgentHeader, "Mozilla/5.0 (vesper)")
        req.setTransferTimeout(20000)
        reply = self._nam.get(req)
        reply.finished.connect(lambda: self._on_reply(reply, name, source))

    def _on_reply(self, reply: QNetworkReply, name: str, source: int) -> None:
        data = bytes(reply.readAll().data())
        ok = reply.error() == QNetworkReply.NetworkError.NoError
        reply.deleteLater()
        pm = QPixmap()
        if ok and pm.loadFromData(data):
            ext = "webp" if data[:4] == b"RIFF" and data[8:12] == b"WEBP" else "png"
            try:
                (self._dir / f"{name}.{ext}").write_bytes(data)
            except OSError:
                pass
            waiters = self._waiting.pop(name, [])
            if waiters:  # в памяти держим только то, что сейчас показывается
                self._raw[name] = pm
            for cb in waiters:
                _safe_call(cb, pm)
            self._notify_done(name, True)
        elif source + 1 < len(sources_for(name)):
            self._fetch(name, source + 1)
        else:
            self._failed.add(name)
            self._waiting.pop(name, None)
            self._notify_done(name, False)

    def _notify_done(self, name: str, ok: bool) -> None:
        for cb in self._done.pop(name, []):
            try:
                cb(ok)
            except RuntimeError:  # окно загрузки уже закрыто
                pass

    # --- плашки с фоном редкости

    def tile(self, name: str, rarity: int, size: int, callback: PixmapCallback, radius: float = 0.22) -> None:
        """Сразу отдаёт плашку (без иконки, если её ещё нет) и повторно - когда иконка загрузится."""
        key = (name, rarity, size)
        if key in self._tiles:
            _safe_call(callback, self._tiles[key])
            return
        if name not in self._raw:
            _safe_call(callback, compose_tile(None, rarity, size, radius))

        def done(pm: QPixmap) -> None:
            tile = self._tiles.get(key)
            if tile is None:
                tile = self._tiles[key] = compose_tile(pm, rarity, size, radius)
            _safe_call(callback, tile)

        self.raw(name, done)


def compose_tile(icon: QPixmap | None, rarity: int, size: int, radius: float = 0.22) -> QPixmap:
    dpr = _dpr()
    px = max(1, round(size * dpr))
    out = QPixmap(px, px)
    out.fill(Qt.GlobalColor.transparent)

    p = QPainter(out)
    p.setRenderHint(QPainter.RenderHint.Antialiasing)
    p.setRenderHint(QPainter.RenderHint.SmoothPixmapTransform)
    top, bottom = RARITY_BG.get(rarity, RARITY_BG[0])
    grad = QLinearGradient(0, 0, px, px)
    grad.setColorAt(0, QColor(top))
    grad.setColorAt(1, QColor(bottom))
    shape = QPainterPath()
    shape.addRoundedRect(QRectF(0, 0, px, px), px * radius, px * radius)
    p.fillPath(shape, grad)
    if icon is not None and not icon.isNull():
        p.setClipPath(shape)
        scaled = icon.scaled(px, px, Qt.AspectRatioMode.KeepAspectRatio, Qt.TransformationMode.SmoothTransformation)
        p.drawPixmap((px - scaled.width()) // 2, (px - scaled.height()) // 2, scaled)
    p.end()
    out.setDevicePixelRatio(dpr)
    return out


# --- векторные значки интерфейса (в стиле lucide)

_SVG = {
    "plan": '<path d="M9 6h11"/><path d="M9 12h11"/><path d="M9 18h11"/><path d="m3 6 1 1 2-2"/>'
            '<path d="m3 12 1 1 2-2"/><path d="m3 18 1 1 2-2"/>',
    "box": '<path d="M21 16V8a2 2 0 0 0-1-1.73l-7-4a2 2 0 0 0-2 0l-7 4A2 2 0 0 0 3 8v8a2 2 0 0 0 1 1.73l7 4'
           'a2 2 0 0 0 2 0l7-4A2 2 0 0 0 21 16z"/><path d="M3.3 7 12 12l8.7-5"/><path d="M12 22V12"/>',
    "pie": '<path d="M21.2 15.9A10 10 0 1 1 8 2.8"/><path d="M22 12A10 10 0 0 0 12 2v10z"/>',
    "calendar": '<rect width="18" height="18" x="3" y="4" rx="2"/><path d="M16 2v4"/><path d="M8 2v4"/>'
                '<path d="M3 10h18"/>',
    "refresh": '<path d="M3 12a9 9 0 0 1 9-9 9.8 9.8 0 0 1 6.7 2.7L21 8"/><path d="M21 3v5h-5"/>'
               '<path d="M21 12a9 9 0 0 1-9 9 9.8 9.8 0 0 1-6.7-2.7L3 16"/><path d="M8 16H3v5"/>',
    "plus": '<path d="M5 12h14"/><path d="M12 5v14"/>',
    "search": '<circle cx="11" cy="11" r="7"/><path d="m21 21-4.3-4.3"/>',
    "copy": '<rect width="13" height="13" x="9" y="9" rx="2"/><path d="M5 15H4a2 2 0 0 1-2-2V4a2 2 0 0 1 2-2h9'
            'a2 2 0 0 1 2 2v1"/>',
    "trash": '<path d="M3 6h18"/><path d="M19 6v14a2 2 0 0 1-2 2H7a2 2 0 0 1-2-2V6"/><path d="M8 6V4a2 2 0 0 1 2-2h4'
             'a2 2 0 0 1 2 2v2"/>',
    "up": '<path d="m18 15-6-6-6 6"/>',
    "down": '<path d="m6 9 6 6 6-6"/>',
    "right": '<path d="m9 6 6 6-6 6"/>',
    "sparkle": '<path d="M12 3l1.9 5.8L20 10.5l-6.1 1.7L12 18l-1.9-5.8L4 10.5l6.1-1.7z"/>',
    "flask": '<path d="M10 2v7.3"/><path d="M14 9.3V2"/><path d="M8.5 2h7"/><path d="M14 9.3a6.5 6.5 0 1 1-4 0"/>'
             '<path d="M5.5 16h13"/>',
    "more": '<circle cx="12" cy="12" r="1"/><circle cx="19" cy="12" r="1"/><circle cx="5" cy="12" r="1"/>',
    "sword": '<path d="M14.5 17.5 3 6V3h3l11.5 11.5"/><path d="m13 19 6-6"/><path d="m16 16 4 4"/><path d="m19 21 2-2"/>',
    "user": '<circle cx="12" cy="8" r="5"/><path d="M20 21a8 8 0 0 0-16 0"/>',
    "download": '<path d="M21 15v4a2 2 0 0 1-2 2H5a2 2 0 0 1-2-2v-4"/><path d="m7 10 5 5 5-5"/><path d="M12 15V3"/>',
    "clipboard": '<rect width="8" height="4" x="8" y="2" rx="1"/><path d="M16 4h2a2 2 0 0 1 2 2v14a2 2 0 0 1-2 2H6'
                 'a2 2 0 0 1-2-2V6a2 2 0 0 1 2-2h2"/>',
    "file": '<path d="M15 2H6a2 2 0 0 0-2 2v16a2 2 0 0 0 2 2h12a2 2 0 0 0 2-2V7Z"/><path d="M14 2v4a2 2 0 0 0 2 2h4"/>',
    "help": '<circle cx="12" cy="12" r="10"/><path d="M9.1 9a3 3 0 0 1 5.8 1c0 2-3 3-3 3"/><path d="M12 17h.01"/>',
    "megaphone": '<path d="m3 11 18-5v12L3 14v-3z"/><path d="M11.6 16.8a3 3 0 1 1-5.8-1.6"/>',
    "share": '<path d="M4 12v8a2 2 0 0 0 2 2h12a2 2 0 0 0 2-2v-8"/><path d="m16 6-4-4-4 4"/><path d="M12 2v13"/>',
    "external": '<path d="M15 3h6v6"/><path d="M10 14 21 3"/><path d="M18 13v6a2 2 0 0 1-2 2H5a2 2 0 0 1-2-2V8'
                'a2 2 0 0 1 2-2h6"/>',
}
_svg_cache: dict[tuple[str, str, int], QIcon] = {}


def svg_pixmap(name: str, color: str, size: int = 18, stroke: float = 2.0) -> QPixmap:
    body = _SVG[name]
    svg = (
        f'<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 24 24" fill="none" stroke="{color}" '
        f'stroke-width="{stroke}" stroke-linecap="round" stroke-linejoin="round">{body}</svg>'
    )
    dpr = _dpr()
    px = max(1, round(size * dpr))
    pm = QPixmap(px, px)
    pm.fill(Qt.GlobalColor.transparent)
    p = QPainter(pm)
    p.setRenderHint(QPainter.RenderHint.Antialiasing)
    QSvgRenderer(QByteArray(svg.encode())).render(p, QRectF(0, 0, px, px))
    p.end()
    pm.setDevicePixelRatio(dpr)
    return pm


def logo_pixmap(size: int, dpr: float = 1.0) -> QPixmap:
    """Логотип: фиолетовый градиентный квадрат со звёздочкой."""
    px = max(1, round(size * dpr))
    pm = QPixmap(px, px)
    pm.fill(Qt.GlobalColor.transparent)
    p = QPainter(pm)
    p.setRenderHint(QPainter.RenderHint.Antialiasing)
    grad = QLinearGradient(0, 0, px, px)
    grad.setColorAt(0, QColor("#8b7cff"))
    grad.setColorAt(1, QColor("#6a8dff"))
    shape = QPainterPath()
    shape.addRoundedRect(QRectF(0, 0, px, px), px * 0.24, px * 0.24)
    p.fillPath(shape, grad)
    star = ('<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 24 24" fill="#ffffff" stroke="#ffffff" '
            f'stroke-width="1.5" stroke-linejoin="round">{_SVG["sparkle"]}</svg>')
    QSvgRenderer(QByteArray(star.encode())).render(p, QRectF(px * 0.18, px * 0.18, px * 0.64, px * 0.64))
    p.end()
    pm.setDevicePixelRatio(dpr)
    return pm


def app_icon() -> QIcon:
    icon = QIcon()
    for size in (16, 24, 32, 48, 64, 128, 256):
        icon.addPixmap(logo_pixmap(size))
    return icon


def svg_icon(name: str, color: str, size: int = 18) -> QIcon:
    key = (name, color, size)
    if key not in _svg_cache:
        _svg_cache[key] = QIcon(svg_pixmap(name, color, size))
    return _svg_cache[key]
