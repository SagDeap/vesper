"""Экран «События»: молитвы и события текущей версии полосками, календарь следующей версии со стрима,
новости HoYoLAB и, если включены сливы, что нового в бете. Данные качает timeline.fetch() в фоне."""

from __future__ import annotations

from datetime import datetime, timedelta, timezone
from typing import Callable

from PySide6.QtCore import QPointF, QRectF, Qt, QThread, QTimer, QUrl, Signal
from PySide6.QtGui import (
    QColor,
    QDesktopServices,
    QFont,
    QGuiApplication,
    QIcon,
    QLinearGradient,
    QPainter,
    QPainterPath,
    QPen,
    QPixmap,
)
from PySide6.QtWidgets import (
    QDialog,
    QFrame,
    QHBoxLayout,
    QLabel,
    QMenu,
    QSizePolicy,
    QTextBrowser,
    QToolTip,
    QVBoxLayout,
    QWidget,
)

from .. import farming, i18n, timeline
from ..gamedata import GameData
from ..i18n import N_, plural, tr
from ..paths import CACHE_DIR
from ..storage import UserState, planned
from ..timeline import INFO, NEWS_EVENT, NOTICE, WISH, Banner, BetaBuild, Calendar, Event, Feed, NewsItem
from .common import day_text
from .icons import IconStore, _dpr, svg_icon, svg_pixmap
from .images import ImageStore
from .result_tab import scroll_host
from .theme import ACCENT, BG, BLUE, BORDER_2, FAINT, GOLD, MUTED, ORANGE, SURFACE_3, TEXT, style_window
from .widgets import Badge, ElidedLabel, FlowLayout, IconLabel, Segmented, Toggle, button, card, clear_layout, label

UTC = timezone.utc
BETA = "beta"  # записи о сборках беты в ленте новостей
NEWS_FILTERS = (("", N_("Все")), (NOTICE, N_("Уведомления")), (NEWS_EVENT, N_("События")), (INFO, N_("Информация")))
NEWS_KINDS = {NOTICE: N_("Уведомление"), NEWS_EVENT: N_("Событие"), INFO: N_("Информация"), BETA: N_("Слив")}
NEWS_SHOWN = 30


def when_text(dt: datetime) -> str:
    return f"{day_text(dt)} {dt:%H:%M}"


def days_left(n: int) -> str:
    return plural(n, "{n} день|{n} дня|{n} дней")


def cover_pixmap(pm: QPixmap, w: int, h: int, radius: float = 8) -> QPixmap:
    """Картинка, обрезанная по размеру как CSS cover, со скруглёнными углами."""
    dpr = _dpr()
    out = QPixmap(round(w * dpr), round(h * dpr))
    out.fill(Qt.GlobalColor.transparent)
    p = QPainter(out)
    p.setRenderHint(QPainter.RenderHint.Antialiasing)
    p.setRenderHint(QPainter.RenderHint.SmoothPixmapTransform)
    shape = QPainterPath()
    shape.addRoundedRect(QRectF(0, 0, out.width(), out.height()), radius * dpr, radius * dpr)
    p.setClipPath(shape)
    p.drawPixmap(cover_rect(QRectF(0, 0, out.width(), out.height()), pm), pm, QRectF(pm.rect()))
    p.end()
    out.setDevicePixelRatio(dpr)
    return out


def alpha(color: str, a: float) -> QColor:
    c = QColor(color)
    c.setAlphaF(a)
    return c


def cover_rect(target: QRectF, pm: QPixmap, anchor_right: bool = False) -> QRectF:
    """Куда рисовать картинку, чтобы она закрыла target целиком, не теряя пропорций."""
    scale = max(target.width() / max(pm.width(), 1), target.height() / max(pm.height(), 1))
    w, h = pm.width() * scale, pm.height() * scale
    x = target.right() - w if anchor_right else target.center().x() - w / 2
    return QRectF(x, target.center().y() - h / 2, w, h)


# --- фоновая загрузка

_RUNNING: set[QThread] = set()  # живут до конца работы, даже если вкладку уже перестроили (смена языка)


class FetchWorker(QThread):
    """Качает события и новости: loaded(Feed, история беты) или failed(текст ошибки)."""

    loaded = Signal(object, object)
    failed = Signal(str)

    def __init__(self, lang: str, server: str, leaks: bool, cached: Feed | None, beta: list[BetaBuild]):
        super().__init__()
        self.lang, self.server, self.leaks, self.cached, self.beta = lang, server, leaks, cached, beta

    def run(self):
        try:
            feed, beta = timeline.fetch(self.lang, self.server, self.leaks, self.cached, self.beta)
        except timeline.FetchError as exc:
            self.failed.emit(str(exc))
        except Exception as exc:  # чужой формат ответа и т.п.: вкладка покажет кэш
            self.failed.emit(f"{type(exc).__name__}: {exc}")
        else:
            self.loaded.emit(feed, beta)


def _forget(worker: QThread):
    _RUNNING.discard(worker)
    worker.deleteLater()


def stop_workers(ms: int = 3000) -> None:
    """При выходе: дождаться загрузки, а зависшую на сети прервать, иначе Qt упадёт на закрытии."""
    for worker in list(_RUNNING):
        if not worker.wait(ms):
            worker.terminate()
            worker.wait(1000)


# --- полоски

class TimelineView(QWidget):
    """Полоски молитв и событий на месяц: шкала дней по серверу, отметка «сегодня», граница версии."""

    clicked = Signal(object)  # Event
    menu_requested = Signal(object, object)  # Event и где открыть меню (QPoint на экране)

    AXIS, CAPTION, ROW, GAP, PAD = 30, 24, 42, 6, 2

    def __init__(self, icons: IconStore, images: ImageStore):
        super().__init__()
        self.icons, self.images = icons, images
        self.setMouseTracking(True)
        self.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Fixed)
        self.setMinimumWidth(320)
        self._groups: list[tuple[str, list[list[Event]]]] = []
        self._labels: dict[int, tuple[str, str]] = {}  # id -> (подпись, иконка персонажа или оружия)
        self._tips: dict[int, str] = {}
        self._banners: dict[int, QPixmap] = {}
        self._faces: dict[str, QPixmap] = {}
        self._hit: list[tuple[QRectF, Event]] = []
        self._hover: Event | None = None
        self.start = self.end = self.now = datetime.now(UTC)
        self.server = farming.DEFAULT_SERVER
        self.boundary: tuple[datetime, str] | None = None

    def set_data(self, groups, labels, tips, start, end, now, server, boundary):
        self._groups, self._labels, self._tips = groups, labels, tips
        self.start, self.end, self.now, self.server, self.boundary = start, end, now, server, boundary
        for _, rows in groups:
            for row in rows:
                for ev in row:
                    if ev.banner and ev.kind == WISH:
                        self.images.get(ev.banner, 720, lambda pm, i=ev.id: self._set_banner(i, pm))
        for _, (_, icon) in labels.items():
            if icon and icon not in self._faces:
                self.icons.tile(icon, 5, 28, lambda pm, icon=icon: self._set_face(icon, pm))
        rows = sum(len(r) for _, r in groups)
        self.setFixedHeight(self.AXIS + len(groups) * self.CAPTION + rows * (self.ROW + self.GAP) + 4)
        self.update()

    def set_now(self, now: datetime):
        self.now = now
        self.update()

    def set_tips(self, tips: dict[int, str]):
        self._tips = tips

    def _set_banner(self, eid: int, pm: QPixmap):
        self._banners[eid] = pm
        self.update()

    def _set_face(self, icon: str, pm: QPixmap):
        self._faces[icon] = pm
        self.update()

    def _x(self, t: datetime) -> float:
        span = (self.end - self.start).total_seconds() or 1
        return self.PAD + (t - self.start).total_seconds() / span * (self.width() - 2 * self.PAD)

    def paintEvent(self, event):
        p = QPainter(self)
        p.setRenderHint(QPainter.RenderHint.Antialiasing)
        bottom = self.height()
        small = QFont(self.font())
        small.setPointSizeF(8.5)
        bold = QFont(self.font())
        bold.setWeight(QFont.Weight.DemiBold)

        bx = None
        if self.boundary and self.start < self.boundary[0] < self.end:
            bx = self._x(self.boundary[0])
            p.fillRect(QRectF(bx, self.AXIS, self.width() - bx, bottom - self.AXIS), QColor(0, 0, 0, 50))

        # отметки «сегодня» и границы версии рисуются поверх, подписи дней под ними не пишем
        p.setFont(small)
        now_x = self._x(self.now)
        pills = []
        if bx is not None:
            pills.append((self._pill_rect(p, bx, self.boundary[1]), bx, self.boundary[1], GOLD))
        if self.start < self.now < self.end:
            pills.append((self._pill_rect(p, now_x, tr("сегодня")), now_x, tr("сегодня"), ACCENT))

        # дни по серверу: понедельники и первые числа подписаны, через них тонкая линия
        tz = timeline.server_tz(self.server)
        first = self.start.astimezone(tz).date()
        for i in range((self.end - self.start).days + 1):
            d = first + timedelta(days=i)
            x = self._x(datetime(d.year, d.month, d.day, tzinfo=tz))
            p.setPen(QPen(QColor(BORDER_2), 1))
            p.drawLine(int(x), self.AXIS - 5, int(x), self.AXIS - 1)
            if d.weekday() == 0 or d.day == 1:
                p.setPen(QPen(QColor(BORDER_2), 1, Qt.PenStyle.DotLine))
                p.drawLine(int(x), self.AXIS, int(x), bottom)
                text = day_text(d)
                rect = QRectF(x + 3, 0, p.fontMetrics().horizontalAdvance(text) + 2, self.AXIS - 8)
                if rect.right() < self.width() and not any(rect.adjusted(-4, 0, 4, 0).intersects(r) for r, *_ in pills):
                    p.setPen(QColor(FAINT))
                    p.drawText(rect, Qt.AlignmentFlag.AlignBottom | Qt.AlignmentFlag.AlignLeft, text)

        self._hit = []
        y = self.AXIS
        for caption, rows in self._groups:
            p.setFont(small)
            p.setPen(QColor(MUTED))
            p.drawText(QRectF(self.PAD + 2, y, 300, self.CAPTION - 4), Qt.AlignmentFlag.AlignBottom, caption)
            y += self.CAPTION
            for row in rows:
                for ev in row:
                    x0, x1 = max(self._x(ev.start), self.PAD), min(self._x(ev.end), self.width() - self.PAD)
                    if x1 - x0 < 2:
                        continue
                    rect = QRectF(x0, y, x1 - x0, self.ROW)
                    self._bar(p, ev, rect, bold, small)
                    self._hit.append((rect, ev))
                y += self.ROW + self.GAP

        p.setFont(small)
        for rect, x, text, color in pills:
            line = alpha(color, 0.55)  # линия идёт поверх полосок, текст под ней должен читаться
            p.setPen(QPen(line, 1.5, Qt.PenStyle.DashLine if color == GOLD else Qt.PenStyle.SolidLine))
            p.drawLine(QPointF(x, self.AXIS - 4), QPointF(x, bottom))
            self._pill(p, rect, text, color)
        p.end()

    def _pill_rect(self, p: QPainter, x: float, text: str) -> QRectF:
        w = p.fontMetrics().horizontalAdvance(text) + 14
        return QRectF(min(max(x - w / 2, 0), self.width() - w), 2, w, self.AXIS - 10)

    def _pill(self, p: QPainter, rect: QRectF, text: str, color: str):
        p.setPen(Qt.PenStyle.NoPen)
        p.setBrush(QColor(color))
        p.drawRoundedRect(rect, rect.height() / 2, rect.height() / 2)
        p.setPen(QColor(BG))
        p.drawText(rect, Qt.AlignmentFlag.AlignCenter, text)

    def _bar(self, p: QPainter, ev: Event, rect: QRectF, bold: QFont, small: QFont):
        shape = QPainterPath()
        shape.addRoundedRect(rect, 9, 9)
        p.save()
        p.setOpacity(0.45 if ev.end <= self.now else 1.0)
        p.setClipPath(shape)
        p.fillRect(rect, QColor(SURFACE_3))
        if ev.kind == WISH and (pm := self._banners.get(ev.id)) is not None:
            # арт молитвы - справа и крупнее полоски: видны герои, а не надпись с баннера; слева место под текст.
            # У событий справа на баннере название, оно спорило бы с подписью, их баннер - в окне объявления
            h = rect.height() * 2.6
            w = pm.width() * h / max(pm.height(), 1)
            art = QRectF(rect.right() - w, rect.center().y() - h * 0.45, w, h)
            p.setRenderHint(QPainter.RenderHint.SmoothPixmapTransform)
            p.drawPixmap(art, pm, QRectF(pm.rect()))
            left = max(art.left(), rect.left())
            shade = QLinearGradient(left, 0, rect.right(), 0)
            shade.setColorAt(0, QColor(SURFACE_3))
            shade.setColorAt(0.35, alpha(SURFACE_3, 0.85))
            shade.setColorAt(0.7, alpha(SURFACE_3, 0.4))
            shade.setColorAt(1, alpha(SURFACE_3, 0.1))
            p.fillRect(QRectF(left, rect.top(), rect.right() - left, rect.height()), shade)
        p.fillRect(QRectF(rect.left(), rect.top(), 3, rect.height()), QColor(GOLD if ev.kind == WISH else ACCENT))

        text, icon = self._labels.get(ev.id, (ev.name, ""))
        x = rect.left() + 12
        if (face := self._faces.get(icon)) is not None and rect.width() > 120:
            p.drawPixmap(QRectF(x, rect.center().y() - 14, 28, 28), face, QRectF(face.rect()))
            x += 36
        room = rect.right() - x - 8
        if room > 24:
            p.setFont(bold)
            p.setPen(QColor(TEXT))
            fm = p.fontMetrics()
            p.drawText(QRectF(x, rect.top() + 4, room, rect.height() / 2 - 2), Qt.AlignmentFlag.AlignBottom,
                       fm.elidedText(text, Qt.TextElideMode.ElideRight, int(room)))
            p.setFont(small)
            p.setPen(QColor(MUTED))
            fm = p.fontMetrics()
            p.drawText(QRectF(x, rect.center().y() + 1, room, rect.height() / 2 - 4), Qt.AlignmentFlag.AlignTop,
                       fm.elidedText(self._when(ev), Qt.TextElideMode.ElideRight, int(room)))
        p.restore()
        if ev is self._hover:
            p.setPen(QPen(QColor(ACCENT), 1.5))
            p.setBrush(Qt.BrushStyle.NoBrush)
            p.drawPath(shape)

    def _when(self, ev: Event) -> str:
        if ev.end <= self.now:
            return tr("закончилось {date}", date=day_text(timeline.local(ev.end, self.server)))
        if ev.start > self.now:
            return tr("с {date}", date=day_text(timeline.local(ev.start, self.server)))
        left = (ev.end - self.now).days
        until = tr("до {date}", date=day_text(timeline.local(ev.end, self.server)))
        return tr("{until}, ещё {left}", until=until, left=days_left(left)) if left >= 1 else until

    def _at(self, pos) -> Event | None:
        return next((ev for rect, ev in self._hit if rect.contains(pos)), None)

    def mouseMoveEvent(self, event):
        ev = self._at(event.position())
        if ev is not self._hover:
            self._hover = ev
            self.setCursor(Qt.CursorShape.PointingHandCursor if ev else Qt.CursorShape.ArrowCursor)
            self.update()
        if ev is not None:
            QToolTip.showText(event.globalPosition().toPoint(), self._tips.get(ev.id, ev.title), self)
        else:
            QToolTip.hideText()

    def leaveEvent(self, event):
        self._hover = None
        self.update()

    def mousePressEvent(self, event):
        if event.button() == Qt.MouseButton.LeftButton and (ev := self._at(event.position())) is not None:
            self.clicked.emit(ev)

    def contextMenuEvent(self, event):
        if (ev := self._at(event.pos())) is not None:
            QToolTip.hideText()
            self.menu_requested.emit(ev, event.globalPos())


# --- мелкие виджеты

class CoverLabel(QLabel):
    """Место под картинку заданного размера: пока она грузится - серая плашка."""

    def __init__(self, w: int, h: int):
        super().__init__()
        self.setFixedSize(w, h)
        self.setStyleSheet(f"background: {SURFACE_3}; border-radius: 8px;")

    def set_cover(self, pm: QPixmap):
        self.setPixmap(cover_pixmap(pm, self.width(), self.height()))


class ClickableImage(CoverLabel):
    clicked = Signal()

    def __init__(self, w: int, h: int):
        super().__init__(w, h)
        self.setCursor(Qt.CursorShape.PointingHandCursor)

    def mousePressEvent(self, event):
        if event.button() == Qt.MouseButton.LeftButton:
            self.clicked.emit()


class NewsRow(QFrame):
    """Строка новости: обложка, заголовок, дата и лента. По клику открывается в браузере."""

    def __init__(self, item: NewsItem, images: ImageStore, icons: IconStore, face: tuple[str, int] | None):
        super().__init__()
        self.setObjectName("row")
        self.url = item.url
        h = QHBoxLayout(self)
        h.setContentsMargins(10, 8, 14, 8)
        h.setSpacing(12)
        if face is not None:
            thumb = IconLabel(icons, 56)
            h.addWidget(thumb)
            thumb.set_icon(*face)
        else:
            thumb = CoverLabel(100, 56)
            h.addWidget(thumb)
            if item.cover:
                images.get(item.cover, 200, thumb.set_cover)
        texts = QVBoxLayout()
        texts.setSpacing(1)
        title = ElidedLabel(item.title)
        title.setStyleSheet("font-weight: 600;")
        texts.addWidget(title)
        meta = f"{day_text(item.date.astimezone())} · {tr(NEWS_KINDS.get(item.kind, ''))}"
        texts.addWidget(ElidedLabel(meta, "faint"))
        if item.text:
            texts.addWidget(ElidedLabel(item.text, "faint"))
        h.addLayout(texts, 1)
        if self.url:
            go = QLabel()
            go.setPixmap(svg_pixmap("external", FAINT, 16))
            h.addWidget(go)
            self.setCursor(Qt.CursorShape.PointingHandCursor)
            self.setToolTip(tr("{title}\n\nОткроется в браузере", title=item.title))
        else:
            self.setToolTip("\n".join(x for x in (item.title, item.text) if x))

    def mousePressEvent(self, event):
        if event.button() == Qt.MouseButton.LeftButton and self.url:
            QDesktopServices.openUrl(QUrl(self.url))


class HeroChip(QFrame):
    """Персонаж или оружие с молитвы или из беты: иконка, имя и кнопка «В план»."""

    def __init__(self, icons: IconStore, obj, sub: str, is_planned: Callable[[], bool], add: Callable[[], None]):
        super().__init__()
        self.setObjectName("chip")
        self.setFixedWidth(104)
        self.setToolTip(f"{obj.name}\n{sub}")
        self._planned, self._add = is_planned, add
        lay = QVBoxLayout(self)
        lay.setContentsMargins(6, 8, 6, 6)
        lay.setSpacing(2)
        pic = IconLabel(icons, 54)
        lay.addWidget(pic, alignment=Qt.AlignmentFlag.AlignHCenter)
        pic.set_icon(obj.icon, obj.rarity)
        n = ElidedLabel(obj.name)
        n.setAlignment(Qt.AlignmentFlag.AlignCenter)
        n.setStyleSheet("font-weight: 600;")
        lay.addWidget(n)
        s = ElidedLabel(sub, "faint")
        s.setAlignment(Qt.AlignmentFlag.AlignCenter)
        lay.addWidget(s)
        lay.addSpacing(4)
        self.btn = button("", "pill")
        self.btn.setStyleSheet("padding: 3px 8px;")
        self.btn.clicked.connect(self._on_add)
        lay.addWidget(self.btn, alignment=Qt.AlignmentFlag.AlignHCenter)
        self.refresh()
        self.setSizePolicy(QSizePolicy.Policy.Fixed, QSizePolicy.Policy.Fixed)

    def _on_add(self):
        self._add()
        self.refresh()

    def refresh(self):
        done = self._planned()
        self.btn.setEnabled(not done)
        self.btn.setText(tr("✓ В плане") if done else tr("В план"))
        self.btn.setIcon(QIcon() if done else svg_icon("plus", TEXT, 14))
        self.btn.setToolTip(tr("Уже есть в плане") if done else
                            tr("Добавить в конец плана с целями по умолчанию, поменять их можно на экране «План»."))


# --- диалоги

class EventDialog(QDialog):
    """Текст объявления о событии или молитве, как в игре."""

    def __init__(self, parent: QWidget, ev: Event, dates: str, images: ImageStore, chips: list[QWidget]):
        super().__init__(parent)
        self.setWindowTitle(ev.name)
        screen = QGuiApplication.primaryScreen().availableGeometry()
        tall = min(860, max(700, int(screen.height() * 0.9)))  # героям с кнопками нужно место под баннером
        self.resize(720, tall if chips else 700)
        self._heroes = bool(chips)
        lay = QVBoxLayout(self)
        lay.setContentsMargins(20, 20, 20, 16)
        lay.setSpacing(10)
        if ev.banner:
            self.banner = QLabel()
            self.banner.setFixedHeight(0)
            lay.addWidget(self.banner)
            images.get(ev.banner, 720, self._set_banner)
        lay.addWidget(label(ev.title, "h2", wrap=True))
        lay.addWidget(label(dates, "muted", wrap=True))
        if chips:  # кто на молитве - сразу с кнопкой «В план»
            host = QWidget()
            flow = FlowLayout(host)
            for chip in chips:
                flow.addWidget(chip)
            lay.addWidget(host)
        text = QTextBrowser()
        text.setOpenExternalLinks(True)
        text.setStyleSheet("QTextBrowser { background: transparent; border: none; }")
        text.document().setDefaultStyleSheet(f"a {{ color: {BLUE}; }} p {{ margin: 0 0 6px 0; }}")
        text.setHtml(ev.content or ev.title)
        text.setMinimumHeight(140)
        lay.addWidget(text, 1)
        foot = QHBoxLayout()
        foot.addStretch(1)
        close = button(tr("Закрыть"), "primary")
        close.clicked.connect(self.reject)
        foot.addWidget(close)
        lay.addLayout(foot)

    def _set_banner(self, pm: QPixmap):
        w = self.width() - 40
        h = round(w * pm.height() / max(pm.width(), 1))
        if self._heroes:  # на невысоком экране баннер ниже (обрезается, как cover), иначе он налезет на текст
            h = min(h, int(self.height() * 0.38))
        self.banner.setFixedHeight(h)
        self.banner.setPixmap(cover_pixmap(pm, w, h, 10))

    def showEvent(self, event):
        super().showEvent(event)
        style_window(self)


class PictureDialog(QDialog):
    """Календарь со стрима крупно: картинка вписывается в окно."""

    def __init__(self, parent: QWidget, title: str, url: str, images: ImageStore):
        super().__init__(parent)
        self.setWindowTitle(title)
        screen = QGuiApplication.primaryScreen().availableGeometry()
        self.resize(min(1600, int(screen.width() * 0.9)), min(940, int(screen.height() * 0.9)))
        lay = QVBoxLayout(self)
        lay.setContentsMargins(12, 12, 12, 12)
        self.pic = QLabel(tr("Загружаю картинку…"))
        self.pic.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self.pic.setSizePolicy(QSizePolicy.Policy.Ignored, QSizePolicy.Policy.Ignored)
        lay.addWidget(self.pic, 1)
        self._pm: QPixmap | None = None
        images.get(url, 1920, self._set)

    def _set(self, pm: QPixmap):
        self._pm = pm
        self._fit()

    def resizeEvent(self, event):
        super().resizeEvent(event)
        self._fit()

    def _fit(self):
        if self._pm is None:
            return
        dpr = _dpr()
        scaled = self._pm.scaled(round(self.pic.width() * dpr), round(self.pic.height() * dpr),
                                 Qt.AspectRatioMode.KeepAspectRatio, Qt.TransformationMode.SmoothTransformation)
        scaled.setDevicePixelRatio(dpr)
        self.pic.setPixmap(scaled)

    def showEvent(self, event):
        super().showEvent(event)
        style_window(self)


# --- вкладка

class TimelineTab(QWidget):
    changed = Signal()  # включили или выключили сливы - надо сохранить
    add_requested = Signal(str, str)  # «В план»: kind и key персонажа или оружия
    feed_updated = Signal()  # скачали и сохранили свежую ленту: даты молитв для «успеваете ли»

    def __init__(self, gd: GameData, state: UserState, icons: IconStore):
        super().__init__()
        self.gd, self.state, self.icons = gd, state, icons
        self.folder = CACHE_DIR / "timeline"
        self.images = ImageStore(self.folder / "img", self)
        self._worker: FetchWorker | None = None
        self._again = False  # пока качали, включили сливы: скачать ещё раз, уже с бетой
        self._error = ""
        self._filter = ""
        self._feed: Feed | None = None
        self._beta = timeline.load_beta(self.folder / "beta.json")
        self._shown: list[Event] = []
        self._wishes: dict[int, Banner] = {}  # id молитвы -> кто на ней
        self._chips: list[HeroChip] = []
        self._load_cached()

        lay = QVBoxLayout(self)
        lay.setContentsMargins(28, 24, 28, 20)
        lay.setSpacing(14)
        head = QHBoxLayout()
        head.setSpacing(12)
        texts = QVBoxLayout()
        texts.setSpacing(2)
        texts.addWidget(label(tr("Что происходит в игре"), "h1"))
        self.subtitle = ElidedLabel("", "muted")
        texts.addWidget(self.subtitle)
        head.addLayout(texts, 1)
        self.status = label("", "faint")
        head.addWidget(self.status)
        self.leaks = Toggle(tr("Сливы"))
        self.leaks.setChecked(state.show_leaks)
        self.leaks.setToolTip(tr("Показывать будущих персонажей и оружие из беты и записи о новых сборках.\n"
                                 "Это утечки: до выхода всё может поменяться."))
        self.leaks.toggled.connect(self._on_leaks)
        head.addWidget(self.leaks)
        self.refresh_btn = button(tr("Обновить"), "", svg_icon("refresh", TEXT, 16))
        self.refresh_btn.clicked.connect(self.refresh)
        head.addWidget(self.refresh_btn)
        lay.addLayout(head)

        scroll, self.body = scroll_host(14)
        lay.addWidget(scroll, 1)
        self.view: TimelineView | None = None
        self.news_lay: QVBoxLayout | None = None

        self._clock = QTimer(self, interval=60_000)
        self._clock.timeout.connect(self._tick)
        self._clock.start()
        self._render()

    # --- данные

    def _key(self) -> tuple[str, str]:
        return i18n.language(), self.state.server

    def _load_cached(self):
        self._feed = timeline.load_feed(timeline.feed_path(self.folder, *self._key()))
        self._error = ""

    def showEvent(self, event):
        super().showEvent(event)
        if self._feed is not None and (self._feed.lang, self._feed.server) != self._key():  # сменили сервер
            self._load_cached()
            self._render()
        if timeline.is_stale(self._feed, datetime.now(UTC)):
            self.refresh()

    def refresh(self):
        if self._worker is not None:
            return
        lang, server = self._key()
        worker = FetchWorker(lang, server, self.state.show_leaks, self._feed, list(self._beta))
        _RUNNING.add(worker)
        worker.loaded.connect(self._on_loaded)
        worker.failed.connect(self._on_failed)
        worker.finished.connect(lambda w=worker: _forget(w))
        self._worker = worker
        self._again = False
        worker.start()
        self._update_status()
        if self._feed is None:
            self._render()

    def _on_loaded(self, feed: Feed, beta: list[BetaBuild]):
        self._worker = None
        try:
            timeline.save_feed(timeline.feed_path(self.folder, feed.lang, feed.server), feed)
            timeline.save_beta(self.folder / "beta.json", beta)
        except OSError:
            pass  # не сохранилось - в следующий раз скачаем заново
        else:
            self.feed_updated.emit()
        self._beta = beta
        if (feed.lang, feed.server) == self._key():
            self._feed, self._error = feed, ""
            self._render()
        if self._again or (feed.lang, feed.server) != self._key():
            QTimer.singleShot(0, self.refresh)

    def _on_failed(self, error: str):
        self._worker = None
        self._error = error
        if self._feed is None:
            self._render()
        else:
            self._update_status()

    def _on_leaks(self, checked: bool):
        self.state.show_leaks = checked
        self.changed.emit()
        if checked:
            if self._worker is not None:
                self._again = True
            else:
                self.refresh()
        self._render()

    def _tick(self):
        now = datetime.now(UTC)
        if self.view is not None:
            self.view.set_now(now)
        self._update_header()
        if self.isVisible() and timeline.is_stale(self._feed, now):
            self.refresh()

    # --- шапка

    def _update_header(self):
        self._update_status()
        server = tr(farming.SERVERS.get(self.state.server, farming.SERVERS[farming.DEFAULT_SERVER])[0])
        parts = []
        feed, now = self._feed, datetime.now(UTC)
        if feed is not None and (cur := timeline.current_version(feed.versions, now)) is not None:
            nxt = timeline.next_version(feed.versions, now)
            end = nxt.start if nxt else cur.end
            left = (end - now).days
            text = tr("Версия {name} до {date}", name=cur.name, date=day_text(timeline.local(end, self.state.server)))
            parts.append(tr("{what}, ещё {left}", what=text, left=days_left(left)) if left >= 1 else text)
        parts.append(tr("сервер {server}", server=server))
        self.subtitle.setText(" · ".join(parts))

    def _update_status(self):
        self.refresh_btn.setEnabled(self._worker is None)
        self.status.setToolTip("")
        self.status.setStyleSheet("")
        if self._worker is not None:
            self.status.setText(tr("Обновляю…"))
        elif self._feed is None:
            self.status.setText("")
        elif self._error:
            self.status.setText(tr("Нет связи, данные от {time}", time=self._stamp(self._feed.fetched)))
            self.status.setStyleSheet(f"color: {ORANGE};")
            self.status.setToolTip(self._error)
        else:
            self.status.setText(tr("Обновлено {time}", time=self._stamp(self._feed.fetched)))

    @staticmethod
    def _stamp(dt: datetime) -> str:
        mine = dt.astimezone()
        if mine.date() == datetime.now().astimezone().date():
            return tr("сегодня в {time}", time=f"{mine:%H:%M}")
        return tr("{date} в {time}", date=day_text(mine), time=f"{mine:%H:%M}")

    # --- содержимое

    def _render(self):
        clear_layout(self.body)
        self.view = self.news_lay = None
        self._shown, self._chips = [], []
        self._update_header()
        feed = self._feed
        if feed is None:
            frame, lay = card(18, 6)
            self.body.addWidget(frame)
            if self._worker is not None or not self._error:
                lay.addWidget(label(tr("Загружаю объявления игры и новости…"), "muted"))
            else:
                lay.addWidget(label(tr("Не получилось загрузить события"), "h2"))
                lay.addWidget(label(tr("Нужен интернет: события берутся из объявлений игры, новости - с HoYoLAB."),
                                    "muted", wrap=True))
                lay.addWidget(label(self._error, "faint", wrap=True))
                again = button(tr("Повторить"), "primary")
                again.clicked.connect(self.refresh)
                lay.addWidget(again, alignment=Qt.AlignmentFlag.AlignLeft)
            self.body.addStretch(1)
            return
        now = datetime.now(UTC)
        self._timeline_card(feed, now)
        if (cal := timeline.useful_calendar(feed, now)) is not None:
            self._calendar_card(cal)
        if self.state.show_leaks:
            self._beta_card(feed, now)
        self._news_section()
        self.body.addStretch(1)

    def _timeline_card(self, feed: Feed, now: datetime):
        frame, lay = card(16, 6)
        self.body.addWidget(frame)
        head = QHBoxLayout()
        head.addWidget(label(tr("Молитвы и события"), "h2"))
        head.addStretch(1)
        head.addWidget(label(tr("время сервера, по клику - объявление целиком"), "faint"))
        lay.addLayout(head)
        start, end = timeline.window(now, self.state.server)
        shown = timeline.visible(feed.events, start, end)
        if not shown:
            lay.addWidget(label(tr("В объявлениях игры сейчас нет событий."), "muted"))
            return
        groups = []
        if wishes := [[e] for e in shown if e.kind == WISH]:
            groups.append((tr("Молитвы"), wishes))
        if events := timeline.pack([e for e in shown if e.kind != WISH]):
            groups.append((tr("События"), events))
        self._shown = shown
        self._wishes = {ev.id: timeline.banner(ev, self.gd) for ev in shown if ev.kind == WISH}
        labels, tips = {}, {}
        for ev in shown:
            labels[ev.id], tips[ev.id] = self._describe(ev)
        self.view = TimelineView(self.icons, self.images)
        lay.addWidget(self.view)
        self.view.set_data(groups, labels, tips, start, end, now, self.state.server, self._boundary(feed, now))
        self.view.clicked.connect(self._open_event)
        self.view.menu_requested.connect(self._wish_menu)

    def _boundary(self, feed: Feed, now: datetime) -> tuple[datetime, str] | None:
        """Где на полосках кончается текущая версия и как подписать следующую."""
        if (nxt := timeline.next_version(feed.versions, now)) is not None:
            return nxt.start, tr("версия {name}", name=nxt.name)
        if (cur := timeline.current_version(feed.versions, now)) is None:
            return None
        cal = timeline.useful_calendar(feed, now)
        return cur.end, tr("версия {name}", name=cal.version) if cal else tr("новая версия")

    def _dates(self, ev: Event) -> str:
        server = self.state.server
        text = f"{when_text(timeline.local(ev.start, server))} - {when_text(timeline.local(ev.end, server))}"
        name = tr(farming.SERVERS.get(server, farming.SERVERS[farming.DEFAULT_SERVER])[0])
        text = tr("{dates}, время сервера {server}", dates=text, server=name)
        if ev.from_update:
            text += "\n" + tr("Начинается с выходом обновления.")
        return text

    def _describe(self, ev: Event) -> tuple[tuple[str, str], str]:
        """Подпись полоски (с иконкой героя молитвы) и подсказка: кто на баннере и есть ли он в плане."""
        lines = [ev.title, self._dates(ev)]
        text, icon = ev.name, ""
        if (b := self._wishes.get(ev.id)) is not None:
            if b.main:
                text, icon = ", ".join(o.name for o in b.main), b.main[0].icon
            if b.five:
                lines.append(tr("5★: {names}", names=", ".join(o.name for o in b.five)))
            if b.four:
                lines.append(tr("4★: {names}", names=", ".join(o.name for o in b.four)))
            if mine := [o.name for o in b.featured if self._planned(o)]:
                lines.append(tr("Есть в вашем плане: {names}", names=", ".join(mine)))
            if b.featured:
                lines.append(tr("Правый клик - добавить в план"))
        return (text, icon), "\n".join(lines)

    # --- «Добавить в план»

    def _planned(self, obj) -> bool:
        return planned(self.state, obj.kind, obj.key) is not None

    def _chip(self, obj) -> HeroChip:
        sub = obj.element if obj.kind == "character" else obj.weapon
        return HeroChip(self.icons, obj, sub, lambda: self._planned(obj),
                        lambda: self.add_requested.emit(obj.kind, obj.key))

    def plan_changed(self):
        """План поменялся (здесь или на других экранах): отметки «в плане» и подсказки полосок."""
        for chip in self._chips:
            chip.refresh()
        if self.view is not None:
            self.view.set_tips({ev.id: self._describe(ev)[1] for ev in self._shown})

    def _wish_menu(self, ev: Event, pos):
        b = self._wishes.get(ev.id)
        if b is None or not b.featured:
            return
        menu = QMenu(self)
        head = menu.addAction(tr("Добавить в план"))
        head.setEnabled(False)
        for i, obj in enumerate(b.featured):
            if i and i == len(b.five):  # 4★ - отдельно
                menu.addSeparator()
            done = self._planned(obj)
            act = menu.addAction(tr("{name} - уже в плане", name=obj.name) if done else obj.name)
            act.setEnabled(not done)
            act.triggered.connect(lambda _=False, o=obj: self.add_requested.emit(o.kind, o.key))
            self.icons.tile(obj.icon, obj.rarity, 24, lambda pm, act=act: act.setIcon(QIcon(pm)))
        menu.exec(pos)
        menu.deleteLater()

    def _open_event(self, ev: Event):
        b = self._wishes.get(ev.id)
        chips = [self._chip(obj) for obj in b.featured] if b else []
        EventDialog(self, ev, self._dates(ev), self.images, chips).exec()
        self.plan_changed()  # подсказки полосок: кого добавили из окна

    def _calendar_card(self, cal: Calendar):
        frame, lay = card(16, 10)
        self.body.addWidget(frame)
        row = QHBoxLayout()
        row.setSpacing(16)
        lay.addLayout(row)
        title = tr("Версия {version}: календарь со стрима", version=cal.version)
        thumb = ClickableImage(320, 180)
        row.addWidget(thumb)
        self.images.get(cal.image, 640, thumb.set_cover)
        thumb.clicked.connect(lambda: PictureDialog(self, title, cal.image, self.images).exec())
        texts = QVBoxLayout()
        texts.setSpacing(6)
        texts.addWidget(label(title, "h2", wrap=True))
        texts.addWidget(label(tr("Картинка из конца стрима с официального HoYoLAB, опубликована {date}. Точные даты "
                                 "событий и молитв появятся в объявлениях игры за пару дней до обновления, "
                                 "тогда они встанут на полоски выше.", date=day_text(cal.date.astimezone())),
                              "muted", wrap=True))
        buttons = QHBoxLayout()
        big = button(tr("Открыть крупно"), "primary")
        big.clicked.connect(lambda: PictureDialog(self, title, cal.image, self.images).exec())
        buttons.addWidget(big)
        site = button(tr("На HoYoLAB"), "ghost", svg_icon("external", MUTED, 16))
        site.clicked.connect(lambda: QDesktopServices.openUrl(QUrl(cal.url)))
        buttons.addWidget(site)
        buttons.addStretch(1)
        texts.addLayout(buttons)
        texts.addStretch(1)
        row.addLayout(texts, 1)

    def _beta_card(self, feed: Feed, now: datetime):
        frame, lay = card(16, 10)
        self.body.addWidget(frame)
        head = QHBoxLayout()
        head.setSpacing(10)
        head.addWidget(label(tr("В бете {version}", version=self.gd.beta_meta.get("version", "?")), "h2"))
        head.addWidget(Badge(tr("слив"), ORANGE))
        head.addStretch(1)
        lay.addLayout(head)
        note = tr("Из утечек бета-версии (nanoka.cc), до релиза всё может поменяться.")
        if (guess := timeline.beta_release(feed, self.gd.beta_meta.get("live", ""), now)) is None:
            note += " " + tr("Когда выйдут, неизвестно.")
        else:  # та же примерная дата, что у беты в «успеваете ли» на «Плане»
            date = day_text(timeline.local(guess.start, self.state.server))
            note += " " + (tr("Скорее всего, выйдут с версией {version}, примерно {date}.", version=guess.version,
                              date=date) if guess.version else
                           tr("Скорее всего, выйдут со следующей версией, примерно {date}.", date=date))
        lay.addWidget(label(note, "faint", wrap=True))
        chars = sorted((c for c in self.gd.characters.values() if c.beta), key=lambda c: (-c.rarity, c.name))
        weapons = sorted((w for w in self.gd.weapons.values() if w.beta), key=lambda w: (-w.rarity, w.name))
        if not chars and not weapons:
            lay.addWidget(label(tr("Бета ещё не загружена: Vesper скачивает её при запуске раз в сутки."), "muted"))
            return
        chips = QWidget()
        flow = FlowLayout(chips)
        lay.addWidget(chips)
        for obj in chars + weapons:
            chip = self._chip(obj)
            flow.addWidget(chip)
            self._chips.append(chip)

    # --- новости

    def _news_section(self):
        head = QHBoxLayout()
        head.setContentsMargins(2, 6, 2, 0)
        head.addWidget(label(tr("Новости"), "h2"))
        head.addStretch(1)
        filters = list(NEWS_FILTERS) + ([(BETA, N_("Сливы"))] if self.state.show_leaks else [])
        keys = [k for k, _ in filters]
        if self._filter not in keys:
            self._filter = ""
        seg = Segmented([tr(t) for _, t in filters], keys.index(self._filter))
        seg.changed.connect(lambda i: self._set_filter(keys[i]))
        head.addWidget(seg)
        self.body.addLayout(head)
        self.news_lay = QVBoxLayout()
        self.news_lay.setSpacing(8)
        self.body.addLayout(self.news_lay)
        self._fill_news()

    def _set_filter(self, key: str):
        self._filter = key
        self._fill_news()

    def _fill_news(self):
        lay = self.news_lay
        clear_layout(lay)
        items = list(self._feed.news)
        faces: dict[str, tuple[str, int]] = {}
        if self.state.show_leaks:
            for build in self._beta:
                item, face = self._beta_news(build)
                items.append(item)
                if face:
                    faces[item.id] = face
        items = [n for n in sorted(items, key=lambda n: n.date, reverse=True) if not self._filter or n.kind == self._filter]
        if not items:
            frame, f = card(18, 4)
            lay.addWidget(frame)
            f.addWidget(label(tr("Пока пусто"), "muted"))
            return
        for item in items[:NEWS_SHOWN]:
            lay.addWidget(NewsRow(item, self.images, self.icons, faces.get(item.id)))

    def _beta_news(self, build: BetaBuild) -> tuple[NewsItem, tuple[str, int] | None]:
        """Запись ленты о сборке беты: кто появился, с именами из базы Vesper, если они там уже есть."""
        chars = [self.gd.character_by_id(i.id) or i for i in build.characters]
        weapons = [self.gd.weapon_by_id(i.id) or i for i in build.weapons]
        names = [c.name for c in chars]
        parts = []
        if weapons:
            what = ", ".join(w.name for w in weapons)
            parts.append(tr("оружие: {names}", names=what) if names else what)
        if build.artifacts:
            parts.append(plural(build.artifacts, "{n} набор артефактов|{n} набора артефактов|{n} наборов артефактов"))
        if build.monsters:
            parts.append(plural(build.monsters, "{n} новый враг|{n} новых врага|{n} новых врагов"))
        if names:
            title = tr("Бета {build}: {names}", build=build.build, names=", ".join(names))
        else:
            title = tr("Бета {build}: {what}", build=build.build, what=parts.pop(0) if parts else "")
        face = next(((c.icon, c.rarity) for c in chars + weapons if getattr(c, "icon", "")), None)
        return NewsItem(f"beta-{build.build}", BETA, title, build.seen, "", "", " · ".join(parts)), face
