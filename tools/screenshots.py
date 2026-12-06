"""Снимки экранов для README и сайта, кадры и сборка роликов.

    python tools/screenshots.py [--video ПРОЕКТ_REMOTION] [--site ПАПКА] [--lang ru|en] [--cache ПАПКА]

Снимает окно Vesper без показа на экране, на русском и английском, с демо-планом из вышедших персонажей:
без беты, без user_data.json и без настоящего захвата. Готовые снимки ложатся в docs/screenshots/
(name.png - русский, name.en.png - английский), в рамке окна с подписью «Vesper 2.0».

«События» берут свежие объявления из сети, как сама программа. Без сети останется то, что лежит в кеше.
Кеш программы (cache/icons, cache/timeline) копируется во временную папку, сам он не меняется.
Чего нет в кеше иконок, докачивается.

--video - проект Remotion с композициями Tour, TourGif, TodayGif и AutoGif (он лежит вне репозитория).
Скрипт кладёт туда кадры (public/v2/<язык>/), рендерит ролики и собирает из них гифки для README:
demo.gif (тур по вкладкам), today.gif (план на день), auto-import.gif (автоимпорт с плашкой).
Без --video снимаются только статичные снимки. Нужны Node.js и npm install в папке проекта,
ffmpeg Remotion приносит с собой.

--site - куда сложить файлы для vesper-app.ru: видео-тур в webm и mp4 с постером, снимки в webp
(полные и шириной 800) и tour.md с границами шагов тура в секундах. Работает вместе с --video.
"""

from __future__ import annotations

import argparse
import json
import math
import os
import random
import shutil
import subprocess
import sys
import tempfile
import time
from datetime import datetime
from pathlib import Path

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
os.environ.setdefault("QT_QPA_FONTDIR", "C:/Windows/Fonts")
os.environ["QT_SCALE_FACTOR"] = "2"  # снимаем в 2x и уменьшаем: текст выходит чётче

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

if hasattr(sys.stdout, "reconfigure"):  # консоль может быть не в UTF-8
    sys.stdout.reconfigure(encoding="utf-8", errors="replace")

from PySide6.QtCore import QEvent, QPoint, QPointF, QRect, QRectF, Qt  # noqa: E402
from PySide6.QtGui import QColor, QFont, QImage, QLinearGradient, QPainter, QPainterPath, QPen  # noqa: E402
from PySide6.QtWidgets import QApplication, QMenu, QPushButton, QScrollArea, QWidget  # noqa: E402

from vesper import __version__, capture, farming, gamedata, i18n  # noqa: E402
from vesper.auto_import import STARTING, WAITING, watch_status  # noqa: E402
from vesper.gamedata import MORA, GameData  # noqa: E402
from vesper.i18n import tr  # noqa: E402
from vesper.netcheck import RouteInfo  # noqa: E402
from vesper.storage import UserState, new_entry, requirements_for  # noqa: E402
from vesper.ui import (app_update_dialog, icon_download, import_dialog, main_window, onboarding,  # noqa: E402
                       pickers, theme, timeline_tab, update_dialog)
from vesper.ui.auto_import import WatchStatus  # noqa: E402
from vesper.ui.icons import IconStore, logo_pixmap  # noqa: E402
from vesper.ui.language import apply_language  # noqa: E402

OUT = ROOT / "docs" / "screenshots"
K = 2  # масштаб съёмки
WINDOW = (1280, 800)  # окно в логических пикселях
TITLE_H = 32  # заголовок окна в рамке
WIDTH = 1440  # ширина готовых снимков
DAY = 1  # «сегодня» на снимках - вторник: открыты два нужных плану подземелья, и снимки не зависят от дня съёмки
VERSION = ".".join(__version__.split(".")[:2])
LANGS = ("ru", "en")
SCROLL_STEPS = 32  # кадров на плавную прокрутку «Событий»
GIF_NAMES = {"TourGif": "demo", "TodayGif": "today", "AutoGif": "auto-import"}  # композиция → имя гифки
GIF_FPS = 15  # как у гифочных композиций в Remotion
README_STILLS = ("plan", "picker", "inventory", "allocation", "timeline", "import", "onboarding")
# снимки для сайта и что на них
SITE_STILLS = {
    "plan": "план прокачки: карточки по приоритету, справа уровни и таланты выбранной цели",
    "inventory": "склад: сколько каждого материала есть и сколько нужно по плану",
    "allocation": "распределение: кому чего хватает, что докрафтить, справа список крафтов",
    "today": "«Сегодня»: план на день с густой смолой, открытые подземелья, смола на весь план",
    "timeline": "«События»: молитвы и события текущей версии полосками по датам",
    "import": "импорт из игры: данные получены, видно, что изменится",
}


def suffix(lang: str) -> str:
    return "" if lang == "ru" else f".{lang}"


# --- демо-данные


def demo_plan(gd: GameData) -> UserState:
    """Только вышедшие персонажи: Мавуика с оружием, Коломбина, Ситлали, Беннет."""
    state = UserState(onboarded=True, server="eu", auto_import=False, show_leaks=False)

    def char(key, cur, cur_asc, tgt, talents):
        e = new_entry(gd, "character", key)
        e.cur_level, e.cur_ascended, e.tgt_level = cur, cur_asc, tgt
        e.talents = [list(t) for t in talents]
        state.plan.append(e)
        return e

    mavuika = char("mavuika", 1, False, 90, [(1, 9), (1, 10), (1, 10)])
    suns = new_entry(gd, "weapon", "athousandblazingsuns")
    suns.owner = mavuika.uid
    state.plan.append(suns)
    char("columbina", 1, False, 90, [(1, 8), (1, 9), (1, 9)])
    char("citlali", 80, True, 90, [(6, 8), (8, 10), (8, 10)])
    char("bennett", 70, True, 80, [(6, 8), (6, 8), (6, 8)])
    return state


COVER = (1.0, 1.0, 0.8, 0.45, 0.3)  # насколько склад покрывает цели плана по порядку


def demo_inventory(gd: GameData, state: UserState) -> dict[int, int]:
    """Склад «как у живого игрока»: на первые цели хватает, дальше всё меньше, часть старших ступеней
    лежит младшими, чтобы было что крафтить."""
    rnd = random.Random(7)
    inv: dict[int, float] = {}
    exp = {"character": 0.0, "weapon": 0.0}
    for e, cover in zip(state.plan, COVER):
        req = requirements_for(gd, e)
        for mid, n in req.materials.items():
            spread = 1 if mid == MORA else rnd.uniform(1.0 if cover == 1 else 0.85, 1.15)
            inv[mid] = inv.get(mid, 0) + n * cover * spread
        exp[req.exp_kind] += req.exp * cover
    for mid in sorted(inv, key=lambda m: -gd.family(m).index(m)):  # от старших ступеней к младшим
        family = gd.family(mid)
        tier = family.index(mid)
        if tier and mid != MORA:
            moved = inv[mid] * 0.3
            inv[mid] -= moved
            inv[family[tier - 1]] = inv.get(family[tier - 1], 0) + moved * 3
    inv[MORA] = inv.get(MORA, 0) * 1.05
    inv[104003] = exp["character"] / 20000  # Опыт героя
    inv[104002] = 31  # Опыт искателя приключений
    inv[104001] = 46  # Опыт странника
    inv[104013] = exp["weapon"] / 10000  # Волшебная руда усиления
    inv[104012] = 72  # Превосходная руда усиления
    inv[104011] = 38  # Обычная руда усиления
    return {k: math.ceil(v) for k, v in inv.items() if v > 0}


def demo_good(gd: GameData, inventory: dict[int, int]) -> dict:
    """GOOD-экспорт, как его отдаёт помощник после вечера в игре: Ситлали подняли до 90, Беннету - таланты,
    нафармили книг, материалов и моры."""
    inv = dict(inventory)
    rnd = random.Random(3)
    for mid in sorted(inv)[::4]:
        if mid != MORA:
            inv[mid] += rnd.randint(2, 9)
    inv[MORA] = inv.get(MORA, 0) + 126_400
    return {
        "format": "GOOD", "version": 2, "source": "Vesper",
        "characters": [
            {"key": "Citlali", "level": 90, "ascension": 6, "constellation": 0,
             "talent": {"auto": 6, "skill": 8, "burst": 8}},
            {"key": "Bennett", "level": 70, "ascension": 5, "constellation": 6,
             "talent": {"auto": 6, "skill": 7, "burst": 7}},
            {"key": "Furina", "level": 90, "ascension": 6, "constellation": 1,
             "talent": {"auto": 1, "skill": 10, "burst": 10}},
        ],
        "weapons": [], "artifacts": [],
        "materials": {gd.material(mid).name_en: n for mid, n in inv.items()},
    }


# --- окно без экрана, сети и UAC


def stub(cache: Path, tmp: Path) -> None:
    """Без беты, обновлений, проверки VPN и помощника захвата. «Сегодня» - всегда DAY.
    Лента «Событий» - копия кеша, которую окно само обновит из сети, как программа."""
    real_data_file = gamedata.data_file
    gamedata.data_file = lambda name: tmp / "no-beta.json" if name == "beta.json" else real_data_file(name)
    main_window.MainWindow._auto_update_beta = lambda self: None
    real_version = main_window.MainWindow._update_version_label

    def release_only(self):  # «Бета не загружена» на снимках ни к чему: бету мы убрали сами
        real_version(self)
        self.version_label.setText(self.version_label.text().split("<br>")[0])

    main_window.MainWindow._update_version_label = release_only
    for mod in (main_window, import_dialog, pickers, onboarding, timeline_tab, app_update_dialog, icon_download,
                update_dialog):
        mod.style_window = lambda w: None
    import_dialog.ImportDialog._check_network = lambda self: self._on_network(RouteInfo(False, "Ethernet", "", True))
    # помощник захвата «есть», как у любого, кто поставил Vesper, но запускать его некому: тумблер
    # автоимпорта переключается без сигналов, кнопку «Начать» никто не жмёт
    helper = tmp / capture.HELPER_NAME
    helper.touch()
    capture.find_helper = lambda: helper
    capture.helper_available = lambda: True
    farming.server_weekday = lambda server, now=None: DAY
    if (cache / "timeline").is_dir():
        shutil.copytree(cache / "timeline", tmp / "cache" / "timeline")
    timeline_tab.CACHE_DIR = tmp / "cache"


def settle(win: QWidget | None = None, seconds: float = 0.5, timeout: float = 60) -> None:
    """Крутим цикл событий, пока не докачаются иконки, лента «Событий» и её картинки, и ещё немного."""
    app = QApplication.instance()
    deadline = time.monotonic() + timeout

    def busy() -> bool:
        if win is None:
            return False
        tl = getattr(win, "timeline", None)
        return bool(win.icons._waiting or (tl is not None and (tl._worker is not None or tl.images._waiting)))

    while busy() and time.monotonic() < deadline:
        app.processEvents()
        time.sleep(0.02)
    end = time.monotonic() + seconds
    while time.monotonic() < end:
        app.processEvents()
        app.sendPostedEvents(None, QEvent.Type.DeferredDelete)
        time.sleep(0.02)


def open_window(gd: GameData, state: UserState, icons: IconStore, tmp: Path) -> main_window.MainWindow:
    path = tmp / f"user_data_{len(list(tmp.glob('user_data_*')))}.json"
    win = main_window.MainWindow(gd, state, path, icons, tmp)
    win.resize(*WINDOW)
    win.show()
    settle(win)
    return win


def demo_window(lang: str, icons: IconStore, tmp: Path) -> tuple[main_window.MainWindow, GameData]:
    apply_language(lang)
    gd = GameData.load()
    if gd.beta_count:
        raise SystemExit("в демо-план попала бета - так быть не должно")
    state = demo_plan(gd)
    state.language = lang
    state.inventory = demo_inventory(gd, state)
    win = open_window(gd, state, icons, tmp)
    win.timeline.refresh()  # свежие объявления, пока снимаем остальное
    return win, gd


# --- рисование


def grab(widget: QWidget) -> QImage:
    img = widget.grab().toImage().convertToFormat(QImage.Format.Format_ARGB32_Premultiplied)
    img.setDevicePixelRatio(1)  # дальше всё в пикселях снимка
    return img


def font(px: float, weight: QFont.Weight = QFont.Weight.Normal) -> QFont:
    f = QFont(theme.FONT_FAMILIES[1])
    f.setPixelSize(round(px))
    f.setWeight(weight)
    return f


def chrome(shot: QImage) -> QImage:
    """Окно в рамке: тёмный заголовок с логотипом и «Vesper 2.0», скруглённые углы, тонкая граница."""
    w, th = shot.width(), TITLE_H * K
    out = QImage(w, shot.height() + th, QImage.Format.Format_ARGB32_Premultiplied)
    out.fill(Qt.GlobalColor.transparent)
    p = QPainter(out)
    p.setRenderHints(QPainter.RenderHint.Antialiasing | QPainter.RenderHint.TextAntialiasing
                     | QPainter.RenderHint.SmoothPixmapTransform)
    shape = QPainterPath()
    shape.addRoundedRect(QRectF(0.5, 0.5, w - 1, out.height() - 1), 10 * K, 10 * K)
    p.setClipPath(shape)
    p.fillRect(0, 0, w, th, QColor(theme.SIDEBAR))
    p.drawImage(0, th, shot)
    p.fillRect(0, th - 1, w, 1, QColor(theme.BORDER))

    x, mid = 12 * K, th / 2
    p.drawPixmap(x, round(mid - 8 * K), logo_pixmap(16 * K))
    x += 24 * K
    p.setFont(font(12.5 * K))
    p.setPen(QColor(theme.TEXT))
    name_w = p.fontMetrics().horizontalAdvance("Vesper")
    p.drawText(QRectF(x, 0, name_w + 2, th), Qt.AlignmentFlag.AlignVCenter, "Vesper")
    x += name_w + 8 * K
    p.setFont(font(11 * K, QFont.Weight.Bold))
    pill = QRectF(x, mid - 9 * K, p.fontMetrics().horizontalAdvance(VERSION) + 14 * K, 18 * K)
    grad = QLinearGradient(pill.topLeft(), pill.topRight())
    grad.setColorAt(0, QColor(theme.ACCENT))
    grad.setColorAt(1, QColor(theme.ACCENT_2))
    p.setPen(Qt.PenStyle.NoPen)
    p.setBrush(grad)
    p.drawRoundedRect(pill, 9 * K, 9 * K)
    p.setPen(QColor("#ffffff"))
    p.drawText(pill, Qt.AlignmentFlag.AlignCenter, VERSION)

    # кнопки окна линиями: символов вроде ✕ в шрифтах может не быть
    p.setPen(QPen(QColor(theme.MUTED), K))
    p.setBrush(Qt.BrushStyle.NoBrush)
    s = 5 * K
    close, maxi, mini = (w - (23 + 46 * i) * K for i in range(3))
    p.drawLine(QPointF(close - s, mid - s), QPointF(close + s, mid + s))
    p.drawLine(QPointF(close - s, mid + s), QPointF(close + s, mid - s))
    p.drawRoundedRect(QRectF(maxi - s, mid - s, 2 * s, 2 * s), 1.5 * K, 1.5 * K)
    p.drawLine(QPointF(mini - s, mid), QPointF(mini + s, mid))
    p.setClipping(False)
    p.setPen(QPen(QColor(theme.BORDER_2), 1))
    p.drawPath(shape)
    p.end()
    return out


def shadow(p: QPainter, r: QRectF, layers: int, step: float, alpha: int, radius: float) -> None:
    p.setPen(Qt.PenStyle.NoPen)
    p.setBrush(QColor(0, 0, 0, alpha))
    for i in range(1, layers + 1):
        grow = i * step
        p.drawRoundedRect(r.adjusted(-grow / 2, -grow / 4, grow / 2, grow), radius, radius)


def modal(back: QImage, dialog: QImage) -> QImage:
    """Диалог поверх затемнённого окна, как модальное окно в программе."""
    out = back.copy()
    p = QPainter(out)
    p.setRenderHints(QPainter.RenderHint.Antialiasing | QPainter.RenderHint.SmoothPixmapTransform)
    p.fillRect(out.rect(), QColor(5, 6, 10, 140))
    r = QRectF((out.width() - dialog.width()) // 2, (out.height() - dialog.height()) // 2,
               dialog.width(), dialog.height())
    shadow(p, r, 6, 4 * K, 28, 14 * K)
    path = QPainterPath()
    path.addRoundedRect(r, 10 * K, 10 * K)
    p.setClipPath(path)
    p.drawImage(r, dialog)
    p.setClipping(False)
    p.setPen(QPen(QColor(theme.BORDER_2), K))
    p.setBrush(Qt.BrushStyle.NoBrush)
    p.drawPath(path)
    p.end()
    return out


def popups(back: QImage, menus: list[tuple[QImage, QPoint]]) -> QImage:
    """Всплывающие меню поверх окна, с лёгкой тенью."""
    out = back.copy()
    p = QPainter(out)
    p.setRenderHint(QPainter.RenderHint.Antialiasing)
    for img, at in menus:
        shadow(p, QRectF(at.x(), at.y(), img.width(), img.height()), 4, 3 * K, 36, 8 * K)
        p.drawImage(at, img)
    p.end()
    return out


def scaled(img: QImage, width: int) -> QImage:
    return img.scaledToWidth(width, Qt.TransformationMode.SmoothTransformation)


def save(img: QImage, path: Path, quality: int = 0) -> None:
    """PNG: quality 0 - самое сильное сжатие, 80 - быстро (кадры для роликов). WebP: обычное качество."""
    path.parent.mkdir(parents=True, exist_ok=True)
    fmt = path.suffix.lstrip(".").upper()
    if not img.save(str(path), fmt, quality):
        raise SystemExit(f"не удалось сохранить {path}")


# --- статичные снимки


def shot(win: QWidget) -> QImage:
    settle(win, 0.3)
    return chrome(grab(win))


def picker_dialog(win: main_window.MainWindow, gd: GameData) -> pickers.PickerDialog:
    """Окно выбора персонажа, как его открывает «+ Персонаж» (pick_character ждёт exec, тут - просто show)."""
    in_plan = {e.key for e in win.state.plan if e.kind == "character"}
    items = [
        pickers.PickItem(c.key, c.name, c.name_en, c.rarity, c.icon,
                         {"element": c.element, "weapon": c.weapon, "rarity": pickers.stars(c.rarity)},
                         beta=c.beta, in_plan=c.key in in_plan)
        for c in sorted(gd.characters.values(), key=pickers._order)
    ]
    dlg = pickers.PickerDialog(win, win.icons, tr("Выбор персонажа"), items,
                               [("element", tr("Стихия")), ("weapon", tr("Оружие")), ("rarity", tr("Редкость"))])
    dlg.show()
    return dlg


def with_dialog(win: main_window.MainWindow, dlg: QWidget) -> QImage:
    settle(win, 0.4)
    img = modal(grab(win), grab(dlg))
    dlg.close()
    return chrome(img)


def stills(lang: str, icons: IconStore, tmp: Path) -> dict[str, QImage]:
    win, gd = demo_window(lang, icons, tmp)
    out: dict[str, QImage] = {}
    win.plan.list.setCurrentRow(0)
    out["plan"] = shot(win)
    out["picker"] = with_dialog(win, picker_dialog(win, gd))
    for idx, name in ((1, "inventory"), (2, "allocation"), (3, "today"), (4, "timeline")):
        win._go(idx)
        settle(win, 0.8)
        out[name] = shot(win)

    win._go(1)
    dlg = import_dialog.ImportDialog(win, gd, win.state)
    dlg.resize(700, 640)
    dlg.show()
    settle(win, 0.3)
    dlg._show_done(demo_good(gd, win.state.inventory))
    out["import"] = with_dialog(win, dlg)
    win.close()

    # знакомство при первом запуске: план и склад ещё пусты
    empty = open_window(gd, UserState(onboarded=True, server="eu", language=lang), icons, tmp)
    out["onboarding"] = with_dialog(empty, onboarding.OnboardingDialog(empty, gd, icons, True))
    empty.close()
    return out


# --- кадры для роликов


class Frames:
    """Кадры окна для Remotion: снимки в рамке, точки, куда водить курсор, и области для обрезки.
    Всё в пикселях кадра (2x, с заголовком рамки)."""

    def __init__(self, win: main_window.MainWindow, folder: Path, lang: str):
        self.win, self.folder, self.lang = win, folder, lang
        self.frames: dict[str, str | list[str]] = {}
        self.points: dict[str, list[int]] = {}
        self.crops: dict[str, list[int]] = {}
        self.size: list[int] = []
        if folder.exists():
            shutil.rmtree(folder)
        folder.mkdir(parents=True)

    def save(self, name: str, img: QImage | None = None) -> str:
        if img is None:
            settle(self.win, 0.3)
            img = chrome(grab(self.win))
        self.size = [img.width(), img.height()]
        save(img, self.folder / f"{name}.png", 80)
        self.frames[name] = f"{name}.png"
        return f"{name}.png"

    def pos(self, widget: QWidget, rect: QRect | None = None) -> QPoint:
        """Точка виджета в пикселях кадра."""
        p = widget.mapTo(self.win, (rect or widget.rect()).center())
        return QPoint(p.x() * K, (p.y() + TITLE_H) * K)

    def point(self, name: str, widget: QWidget, rect: QRect | None = None) -> None:
        p = self.pos(widget, rect)
        self.points[name] = [p.x(), p.y()]

    def crop(self, name: str, widget: QWidget, margin: int = 0) -> None:
        top_left = widget.mapTo(self.win, QPoint(0, 0))
        self.crops[name] = [(top_left.x() - margin) * K, (top_left.y() + TITLE_H - margin) * K,
                            (widget.width() + 2 * margin) * K, (widget.height() + 2 * margin) * K]

    def write(self) -> None:
        data = {"lang": self.lang, "size": self.size, "frames": self.frames, "points": self.points,
                "crops": self.crops}
        (self.folder / "scenes.json").write_text(json.dumps(data, ensure_ascii=False, indent=1), encoding="utf-8")


def menu_frame(f: Frames, more: QPushButton, target_lang: str) -> None:
    """«Ещё» → «Язык» → другой язык: меню и подменю поверх окна, нужные пункты подсвечены."""
    win = f.win
    menu: QMenu = more.menu()
    lang_act = next(a for a in menu.actions() if a.menu() is not None)
    sub: QMenu = lang_act.menu()
    other = next(a for a in sub.actions() if a.text() == i18n.LANGUAGES[target_lang])
    for m in (menu, sub):
        m.ensurePolished()
        m.adjustSize()
    # меню открывается над кнопкой: снизу окна для него нет места
    btn = more.mapTo(win, QPoint(0, 0))
    menu_at = QPoint(btn.x(), btn.y() - menu.height() - 4)
    item = menu.actionGeometry(lang_act)
    sub_at = QPoint(menu_at.x() + menu.width() - 6, menu_at.y() + item.top() - 6)
    menu.popup(win.mapToGlobal(menu_at))
    menu.setActiveAction(lang_act)
    sub.popup(win.mapToGlobal(sub_at))
    sub.setActiveAction(other)
    settle(win, 0.3)
    img = popups(grab(win), [(grab(menu), menu_at * K), (grab(sub), sub_at * K)])
    sub.hide()
    menu.hide()
    f.save("menu", chrome(img))
    item_lang = menu_at + item.center()
    item_other = sub_at + sub.actionGeometry(other).center()
    f.points["menu_lang"] = [item_lang.x() * K, (item_lang.y() + TITLE_H) * K]
    f.points["menu_other"] = [item_other.x() * K, (item_other.y() + TITLE_H) * K]


def video_frames(lang: str, icons: IconStore, tmp: Path, folder: Path) -> None:
    """Кадры тура по вкладкам и двух коротких роликов. Состояния идут по порядку тура:
    план → склад → автоимпорт → распределение → сегодня (и все дни недели) → события → другой язык."""
    win, gd = demo_window(lang, icons, tmp)
    f = Frames(win, folder, lang)
    for i in range(len(win.nav.buttons())):
        f.point(f"nav_{i}", win.nav.button(i))

    # план: выбираем Ситлали и поднимаем её выше Коломбины
    plan = win.plan
    plan.list.setCurrentRow(0)
    f.save("plan")
    row = next(i for i, e in enumerate(win.state.plan) if e.key == "citlali")
    f.point("card_citlali", plan.list.viewport(), plan.list.visualItemRect(plan.list.item(row)))
    plan.list.setCurrentRow(row)
    f.save("plan_citlali")
    f.point("up", plan.up)
    plan._move(-1)
    win.recalc()
    f.save("plan_up")

    # склад и автоимпорт: тумблер, строка статуса, плашка «Обновлено из игры»
    win._go(1)
    settle(win, 0.6)
    f.save("inventory")
    panel = win.auto_panel
    toggle = panel.toggle
    f.point("auto_toggle", toggle, QRect(0, (toggle.height() - 20) // 2, 36, 20))
    toggle.blockSignals(True)  # сам помощник не запускаем: его работу изображают статусы ниже
    toggle.setChecked(True)
    toggle.blockSignals(False)
    panel.show_status(WatchStatus(STARTING, tr("запрашиваю права…")), None)
    f.save("auto_starting")
    capturing = {"event": "capturing", "game_running": False}
    panel.show_status(watch_status([capturing]), None)
    f.save("auto_waiting")
    panel.show_status(watch_status([capturing, {"event": "login"}]), None)
    f.save("auto_reading")
    win._apply_auto_import(demo_good(gd, win.state.inventory))
    updated = datetime.now().replace(hour=21, minute=40)
    panel.show_status(WatchStatus(WAITING, tr("ждёт входа в мир")), updated)
    f.save("auto_done")
    win.toast.hide()
    f.save("auto_after")
    f.crop("auto", win.centralWidget())  # потом обрежем до нижней полосы: тумблер слева, плашка справа
    toast_top = (win.height() - 24 - win.toast.height() - 40 + TITLE_H) * K
    toggle_top = (toggle.mapTo(win, QPoint(0, 0)).y() - 150 + TITLE_H) * K
    x, y, w, h = f.crops["auto"]
    top = min(toast_top, toggle_top)
    f.crops["auto"] = [x, top, w, y + h - top]

    # распределение: крафты, потом список фарма
    win._go(2)
    settle(win, 0.6)
    f.save("allocation")
    f.point("alloc_farm", win.result.segment.group.button(1))
    win.result.segment.group.button(1).click()
    f.save("allocation_farm")

    # сегодня: вторник, потом четверг; для отдельного ролика - все дни
    win._go(3)
    settle(win, 0.6)
    days = win.today.days.group
    for i in range(7):
        f.point(f"day_{i}", days.button(i))
    for i in list(range(DAY, 7)) + list(range(DAY)):
        days.button(i).click()
        f.save(f"day_{i}")
    days.button(DAY).click()
    settle(win, 0.3)
    f.crop("today", win.stack)

    # события и плавная прокрутка вниз, к календарю и новостям
    win._go(4)
    settle(win, 1.0)
    f.save("timeline")
    body = win.timeline.body.parentWidget()
    scroll = next(a for a in win.timeline.findChildren(QScrollArea) if a.widget() is body)
    f.point("timeline_body", scroll.viewport())
    bar = scroll.verticalScrollBar()
    goal = min(bar.maximum(), round(scroll.viewport().height() * 0.75))
    seq = []
    for i in range(1, SCROLL_STEPS + 1):
        bar.setValue(round(goal * i / SCROLL_STEPS))
        seq.append(f.save(f"timeline_scroll_{i:02d}"))
        del f.frames[f"timeline_scroll_{i:02d}"]
    f.frames["timeline_scroll"] = seq

    # «Ещё» → «Язык» → другой язык: окно перестраивается на лету, «События» берут ленту на новом языке
    more = next(b for b in win.findChildren(QPushButton) if b.text() == tr("Ещё"))
    f.point("more", more)
    target = "en" if lang == "ru" else "ru"
    menu_frame(f, more, target)
    win.state.auto_import = True  # чтобы тумблер в новом окне остался включённым
    win.set_language(target)
    settle(win, 1.0)
    win.auto_panel.show_status(WatchStatus(WAITING, tr("ждёт входа в мир")), updated)
    f.save("switched")
    f.write()
    win.close()
    apply_language(lang)


# --- ролики и гифки (Remotion)


def remotion(video: Path, *args: str) -> None:
    npx = shutil.which("npx") or "npx"
    print("npx remotion", " ".join(args))
    subprocess.run([npx, "remotion", *args], cwd=video, check=True)


def ffmpeg(video: Path, *args: str) -> None:
    """ffmpeg, который Remotion приносит с собой. Зовём напрямую: через npx.cmd «%03d» в шаблоне имён
    мог бы достаться cmd.exe."""
    exe = next((video / "node_modules" / "@remotion").glob("compositor-*/ffmpeg*"), None)
    if exe is None:
        raise SystemExit(f"в {video} нет ffmpeg от Remotion: сделайте там npm install")
    subprocess.run([str(exe), "-y", "-loglevel", "error", *args], check=True)


def render(video: Path, tmp: Path, langs: list[str], site: Path | None) -> None:
    """Гифки для README из PNG-кадров (без потерь, поэтому чище и легче, чем из MP4) и видео-тур для сайта."""
    out = tmp / "render"
    bundle = out / "bundle"  # собираем проект один раз, а не на каждый рендер
    remotion(video, "bundle", f"--out-dir={bundle}", "--log=warn")
    for lang in langs:
        props = out / f"props_{lang}.json"
        props.write_text(json.dumps({"lang": lang}), encoding="utf-8")
        for comp, name in GIF_NAMES.items():
            seq = out / f"{comp}_{lang}"
            remotion(video, "render", str(bundle), comp, str(seq), "--sequence", "--image-format=png",
                     f"--props={props}", "--log=warn")
            first = sorted(seq.glob("*.png"))[0].stem  # element-000
            prefix, digits = first.rsplit("-", 1)
            gif = OUT / f"{name}{suffix(lang)}.gif"
            # одна палитра на весь ролик, кадры пишутся только изменившимися прямоугольниками
            ffmpeg(video, "-framerate", str(GIF_FPS), "-i", str(seq / f"{prefix}-%0{len(digits)}d.png"),
                   "-vf", "split[a][b];[a]palettegen=max_colors=256:stats_mode=diff[p];"
                          "[b][p]paletteuse=dither=none:diff_mode=rectangle",
                   "-loop", "0", str(gif))
            print(f"{gif.relative_to(ROOT)}: {gif.stat().st_size / 1024 / 1024:.2f} МБ")
        if site is None:
            continue
        site.mkdir(parents=True, exist_ok=True)
        mp4, webm = site / f"demo{suffix(lang)}.mp4", site / f"demo{suffix(lang)}.webm"
        # кадры в PNG, а не в JPEG: без шума сжатия видео выходит вдвое легче при той же чёткости
        remotion(video, "render", str(bundle), "Tour", str(mp4), f"--props={props}",
                 "--codec=h264", "--crf=25", "--x264-preset=slow", "--pixel-format=yuv420p", "--image-format=png",
                 "--log=warn")
        remotion(video, "render", str(bundle), "Tour", str(webm), f"--props={props}",
                 "--codec=vp9", "--crf=40", "--image-format=png", "--log=warn")
        poster = out / f"poster_{lang}.png"
        remotion(video, "still", str(bundle), "Tour", str(poster), f"--props={props}", "--frame=0", "--log=warn")
        save(QImage(str(poster)), site / f"demo-poster{suffix(lang)}.webp", 82)
        for f in (mp4, webm):
            print(f"{f.name}: {f.stat().st_size / 1024 / 1024:.2f} МБ")


def site_files(site: Path, video: Path, shots: dict[str, QImage]) -> None:
    """Снимки в webp для сайта (полные и шириной 800) и tour.md с шагами тура."""
    site.mkdir(parents=True, exist_ok=True)
    for name, img in shots.items():
        save(img, site / f"{name}.webp", 82)
        save(scaled(img, 800), site / f"{name}-800.webp", 82)
    tour = json.loads((video / "src" / "v2" / "tour.json").read_text(encoding="utf-8"))
    total = round(sum(step["seconds"] for step in tour["steps"]) + tour["tail"], 2)
    size = next(iter(shots.values())).size() if shots else None
    lines = ["# Vesper 2.0: файлы для сайта", "",
             "Сделано `python tools/screenshots.py --video ... --site ...` в репозитории Vesper.", "",
             "## Видео-тур", "",
             "`demo.webm`, `demo.mp4` и постер `demo-poster.webp` (первый кадр). Английская версия - те же имена",
             "с `.en`: `demo.en.webm`, `demo.en.mp4`, `demo-poster.en.webp`.",
             "Кадр {w}x{h}, {fps} кадров в секунду, ".format(**tour["video"]) + f"{total:g} с, без звука.",
             f"Для разметки: `<video width=\"{tour['video']['w']}\" height=\"{tour['video']['h']}\">`.", "",
             "В новом туре нет беты (Даники и Царицы), поэтому подпись над видео и aria-label стоит поменять.", "",
             "Шаги тура для `.tour-step` (`data-start`/`data-end` в секундах). Последний шаг идёт до конца ролика:",
             f"в последние {tour['tail']:g} с картинка уходит в затемнение и возвращается к первому кадру, чтобы",
             "ролик зацикливался без рывка.", ""]
    t = 0.0
    for i, step in enumerate(tour["steps"]):
        start, t = t, round(t + step["seconds"], 2)
        end = total if i == len(tour["steps"]) - 1 else t
        ru, en = step["ru"], step["en"]
        lines += [f"- `data-start=\"{start:g}\" data-end=\"{end:g}\"` - **{ru['title']}**. {ru['text']}",
                  f"  (en: {en['title']}. {en['text']})"]
    lines += ["", "## Снимки", "",
              f"Окно в рамке с подписью «Vesper {VERSION}», "
              + (f"{size.width()}x{size.height()}" if size else f"ширина {WIDTH}")
              + ", фон за скруглёнными углами прозрачный.", ""]
    for name in shots:
        lines.append(f"- `{name}.webp` и `{name}-800.webp` (ширина 800) - {SITE_STILLS[name]}.")
    (site / "tour.md").write_text("\n".join(lines) + "\n", encoding="utf-8")


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--cache", type=Path, default=ROOT / "cache", help="кеш программы (icons, timeline)")
    parser.add_argument("--video", type=Path, help="проект Remotion: кадры, ролики и гифки")
    parser.add_argument("--site", type=Path, help="куда сложить файлы для сайта")
    parser.add_argument("--lang", choices=LANGS, action="append", help="только этот язык (можно несколько)")
    parser.add_argument("--no-stills", action="store_true", help="не переснимать статичные снимки")
    parser.add_argument("--no-render", action="store_true", help="только кадры, без рендера роликов")
    args = parser.parse_args()
    langs = args.lang or list(LANGS)

    tmp = Path(tempfile.mkdtemp(prefix="vesper-shots-"))
    if (args.cache / "icons").is_dir():
        shutil.copytree(args.cache / "icons", tmp / "icons")
    app = QApplication(sys.argv)
    theme.apply_theme(app, tmp / "ui")
    stub(args.cache, tmp)
    icons = IconStore(tmp / "icons")

    site_shots: dict[str, QImage] = {}  # русские снимки для сайта, «Сегодня» в README - гифкой
    for lang in langs:
        if not args.no_stills:
            shots = {name: scaled(img, WIDTH) for name, img in stills(lang, icons, tmp).items()}
            for name in README_STILLS:
                save(shots[name], OUT / f"{name}{suffix(lang)}.png")
                print(f"{name}{suffix(lang)}.png")
            if lang == "ru":
                site_shots = {name: shots[name] for name in SITE_STILLS}
        if args.video:
            video_frames(lang, icons, tmp, args.video / "public" / "v2" / lang)
            print(f"кадры: {args.video / 'public' / 'v2' / lang}")

    if args.video and not args.no_render:
        render(args.video, tmp, langs, args.site)
        if args.site:
            site_files(args.site, args.video, site_shots)
    app.quit()
    shutil.rmtree(tmp, ignore_errors=True)
    return 0


if __name__ == "__main__":
    sys.exit(main())
