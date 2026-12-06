"""Картинки установщика: фоны экранов, слайды, кнопки, переключатели и раскладка для Pascal.

    python tools/installer_art.py [--cache ПАПКА_С_КЕШЕМ] [--keep-shots ПАПКА]

Снимает окно Vesper без показа на экране, на русском и английском, с демо-планом из вышедших персонажей
(без беты и личных данных) и собирает из снимков картинки в installer/art/. Координаты элементов берутся из
LAYOUT и пишутся в installer/art/layout.iss: установщик рисует экраны по ним. Запускать, когда меняется вид
программы или раскладка установщика.

Нужен кеш программы (cache/icons и cache/timeline - лента «Событий»): по умолчанию из папки репозитория,
для worktree - --cache путь/к/основному/cache. Чего нет в кеше иконок, докачивается.
"""

from __future__ import annotations

import argparse
import math
import os
import random
import shutil
import sys
import tempfile
import time
from pathlib import Path

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
os.environ.setdefault("QT_QPA_FONTDIR", "C:/Windows/Fonts")
os.environ["QT_SCALE_FACTOR"] = "2"  # снимаем окно в 2x: в установщике слайды тоже в 2x

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from PySide6.QtCore import QPointF, QRectF, Qt  # noqa: E402
from PySide6.QtGui import (QColor, QFont, QImage, QLinearGradient, QPainter, QPainterPath, QPen,  # noqa: E402
                           QRadialGradient)
from PySide6.QtWidgets import QApplication, QWidget  # noqa: E402

from vesper import capture  # noqa: E402
from vesper.gamedata import MORA, GameData  # noqa: E402
from vesper.netcheck import RouteInfo  # noqa: E402
from vesper.storage import UserState, new_entry, requirements_for  # noqa: E402
from vesper.ui import import_dialog, main_window, pickers, timeline_tab  # noqa: E402
from vesper.ui import theme  # noqa: E402
from vesper.ui.icons import IconStore, logo_pixmap  # noqa: E402
from vesper.ui.language import apply_language  # noqa: E402

OUT = ROOT / "installer" / "art"
K = 2  # картинки в 2x: установщик уменьшает их под масштаб экрана
UI_W, UI_H = 640, 440  # клиентская область окна установщика в дизайн-пикселях (масштаб 100%)
WINDOW = (1280, 835)  # окно Vesper для снимков: пропорции как у слайда 460x300
FONT = "Segoe UI"

# Раскладка экранов в дизайн-пикселях. Отсюда же она уходит в layout.iss: <Имя>X, <Имя>Y, <Имя>W, <Имя>H.
LAYOUT = {
    # главный
    "Seg": (550, 12, 74, 26),
    "Logo": (294, 34, 52, 52),
    "Title": (0, 96, 640, 48),
    "Tagline": (40, 148, 560, 22),
    "MainBtn": (220, 190, 200, 42),
    "ParamsLink": (220, 244, 200, 22),
    # параметры
    "Back": (24, 16, 110, 24),
    "ParamsTitle": (0, 44, 640, 32),
    "Card": (60, 96, 520, 216),
    "FolderLabel": (80, 112, 480, 18),
    "Dir": (80, 132, 480, 30),
    "Toggle1": (80, 174, 480, 32),
    "Toggle2": (80, 210, 480, 42),
    "Toggle3": (80, 256, 480, 42),
    "ParamsBtn": (220, 336, 200, 42),
    "DiskLabel": (40, 390, 560, 18),
    # установка
    "SlideBand": (0, 0, 640, 336),
    "SlideCard": (90, 22, 460, 300),
    "CaptionTitle": (40, 334, 560, 22),
    "CaptionText": (40, 356, 560, 20),
    "Dots": (0, 384, 640, 6),
    "Status": (40, 400, 440, 16),
    "Percent": (480, 400, 120, 16),
    "Bar": (40, 420, 560, 4),
    # готово
    "DoneLogo": (294, 44, 52, 52),
    "DoneTitle": (0, 114, 640, 32),
    "DoneSub": (40, 148, 560, 22),
    "DoneBtn": (220, 186, 200, 42),
    "CloseLink": (220, 240, 200, 22),
    # Vesper запущен (страница Preparing)
    "PrepTitle": (0, 36, 640, 32),
    "PrepBody": (60, 80, 520, 250),
    "PrepBtn": (220, 352, 200, 42),
}
BTN_PAD = (20, 12, 20, 28)  # картинка кнопки больше самой кнопки: в неё входит тень (слева, сверху, справа, снизу)
TOGGLE = (36, 20)  # переключатель внутри строки ToggleN: слева, по центру строки
DOT_ON, DOT_OFF, DOT_GAP = (18, 6), (6, 6), 6
SLIDES = ("plan", "inventory", "allocation", "today", "timeline", "import")  # слайды 1-6 по порядку
# веер снимков: (снимок, x, y, ширина, высота, поворот, непрозрачность) - как в макете
FAN = (("inventory", 40, 300, 250, 176, -6, 0.75), ("allocation", 350, 300, 250, 176, 6, 0.75),
       ("plan", 190, 285, 260, 183, 0, 1.0))


def btn_rect(name: str) -> tuple[int, int, int, int]:
    x, y, w, h = LAYOUT[name]
    left, top, right, bottom = BTN_PAD
    return x - left, y - top, w + left + right, h + top + bottom


# --- раскладка для Pascal


def bgr(color: str) -> str:
    """Цвет для Pascal (TColor): $BBGGRR."""
    c = QColor(color)
    return f"${c.blue():02X}{c.green():02X}{c.red():02X}"


def layout_iss() -> str:
    lines = ["// Сгенерировано tools/installer_art.py, руками не править.",
             "// Координаты в дизайн-пикселях: клиентская область окна 640x440 при масштабе 100%.",
             "const",
             f"  UiW = {UI_W};", f"  UiH = {UI_H};", f"  SlideCount = {len(SLIDES)};",
             f"  BtnPadL = {BTN_PAD[0]};", f"  BtnPadT = {BTN_PAD[1]};", f"  BtnPadR = {BTN_PAD[2]};",
             f"  BtnPadB = {BTN_PAD[3]};",
             f"  ToggleW = {TOGGLE[0]};", f"  ToggleH = {TOGGLE[1]};",
             f"  DotOnW = {DOT_ON[0]};", f"  DotOffW = {DOT_OFF[0]};", f"  DotH = {DOT_ON[1]};", f"  DotGap = {DOT_GAP};"]
    for name, (x, y, w, h) in LAYOUT.items():
        lines += [f"  {name}X = {x};", f"  {name}Y = {y};", f"  {name}W = {w};", f"  {name}H = {h};"]
    colors = {"ColBg": theme.BG, "ColCard": theme.SURFACE, "ColText": theme.TEXT, "ColMuted": theme.MUTED,
              "ColFaint": theme.FAINT, "ColLink": "#a89dff", "ColLinkHover": "#c3bbff", "ColGreen": theme.GREEN}
    lines += [f"  {name} = {bgr(color)};" for name, color in colors.items()]
    return "\r\n".join(lines) + "\r\n"


# --- рисование


def canvas(w: int, h: int, fill: str | None = theme.BG) -> QImage:
    img = QImage(w * K, h * K, QImage.Format.Format_ARGB32_Premultiplied)
    img.fill(QColor(fill) if fill else Qt.GlobalColor.transparent)
    return img


def painter(img: QImage) -> QPainter:
    p = QPainter(img)
    p.setRenderHints(QPainter.RenderHint.Antialiasing | QPainter.RenderHint.SmoothPixmapTransform
                     | QPainter.RenderHint.TextAntialiasing)
    p.scale(K, K)
    return p


def glow(p: QPainter, cx: float, cy: float, rx: float, ry: float, color: str, alpha: float) -> None:
    """Мягкое свечение: эллипс с радиальным градиентом до прозрачности."""
    c = QColor(color)
    grad = QRadialGradient(QPointF(0, 0), 1.0)
    for stop, a in ((0.0, alpha), (0.45, alpha * 0.6), (0.75, alpha * 0.2), (1.0, 0.0)):
        c.setAlphaF(a)
        grad.setColorAt(stop, c)
    p.save()
    p.translate(cx, cy)
    p.scale(rx, ry)
    p.setPen(Qt.PenStyle.NoPen)
    p.setBrush(grad)
    p.drawEllipse(QPointF(0, 0), 1.0, 1.0)
    p.restore()


def soft_shadow(p: QPainter, rect: QRectF, radius: float, color: QColor, blur: float) -> None:
    """Размытая тень: прямоугольник рисуем мелко и растягиваем, сглаживание даёт размытие."""
    k = 8
    pad = blur * 1.5
    w, h = int((rect.width() + pad * 2) * K / k) + 2, int((rect.height() + pad * 2) * K / k) + 2
    small = QImage(w, h, QImage.Format.Format_ARGB32_Premultiplied)
    small.fill(Qt.GlobalColor.transparent)
    sp = QPainter(small)
    sp.setRenderHint(QPainter.RenderHint.Antialiasing)
    sp.setPen(Qt.PenStyle.NoPen)
    sp.setBrush(color)
    s = K / k
    sp.drawRoundedRect(QRectF(pad * s, pad * s, rect.width() * s, rect.height() * s), radius * s, radius * s)
    sp.end()
    for _ in range(2):  # два прохода уменьшения-увеличения - мягче
        small = small.scaled(max(1, w // 2), max(1, h // 2), Qt.AspectRatioMode.IgnoreAspectRatio,
                             Qt.TransformationMode.SmoothTransformation).scaled(
            w, h, Qt.AspectRatioMode.IgnoreAspectRatio, Qt.TransformationMode.SmoothTransformation)
    p.drawImage(QRectF(rect.x() - pad, rect.y() - pad, rect.width() + pad * 2, rect.height() + pad * 2), small)


def shot_card(p: QPainter, shot: QImage, rect: QRectF, radius: float = 10, opacity: float = 1.0,
              angle: float = 0, shadow: bool = True) -> None:
    """Снимок программы в карточке: скругление, тонкая рамка, тень, при желании - поворот."""
    p.save()
    p.translate(rect.center())
    p.rotate(angle)
    local = QRectF(-rect.width() / 2, -rect.height() / 2, rect.width(), rect.height())
    p.setOpacity(opacity)
    if shadow:
        soft_shadow(p, local.translated(0, 20), radius, QColor(0, 0, 0, 150), 50)
    path = QPainterPath()
    path.addRoundedRect(local, radius, radius)
    p.setClipPath(path)
    src = cover(shot, local.width() / local.height())
    p.drawImage(local, src)
    p.setClipping(False)
    p.setPen(QPen(QColor(theme.BORDER_2), 1))
    p.setBrush(Qt.BrushStyle.NoBrush)
    p.drawRoundedRect(local.adjusted(0.5, 0.5, -0.5, -0.5), radius, radius)
    p.restore()


def cover(img: QImage, aspect: float) -> QImage:
    """Обрезает снимок под пропорции, прижимая к левому верхнему углу (как background-size: cover)."""
    w, h = img.width(), img.height()
    if w / h > aspect:
        return img.copy(0, 0, round(h * aspect), h)
    return img.copy(0, 0, w, round(w / aspect))


def logo(p: QPainter, rect: tuple[int, int, int, int], badge: bool = False) -> None:
    x, y, w, h = rect
    p.drawPixmap(QRectF(x, y, w, h), logo_pixmap(w * K), QRectF(0, 0, w * K, w * K))
    if badge:  # зелёный значок с галочкой в правом нижнем углу
        c = QPointF(x + w + 6 - 11, y + h + 6 - 11)
        p.setPen(QPen(QColor(theme.BG), 3))
        p.setBrush(QColor(theme.GREEN))
        p.drawEllipse(c, 11, 11)
        check = QPainterPath(QPointF(c.x() - 4.5, c.y() + 0.5))
        check.lineTo(c.x() - 1.5, c.y() + 3.5)
        check.lineTo(c.x() + 4.5, c.y() - 3)
        pen = QPen(QColor(theme.BG), 2.2)
        pen.setCapStyle(Qt.PenCapStyle.RoundCap)
        pen.setJoinStyle(Qt.PenJoinStyle.RoundJoin)
        p.setPen(pen)
        p.setBrush(Qt.BrushStyle.NoBrush)
        p.drawPath(check)


def title(p: QPainter, text: str, rect: tuple[int, int, int, int]) -> None:
    font = QFont(FONT, 1)
    font.setPixelSize(36)
    font.setWeight(QFont.Weight.Bold)
    font.setLetterSpacing(QFont.SpacingType.AbsoluteSpacing, -0.5)
    p.setFont(font)
    p.setPen(QColor(theme.TEXT))
    p.drawText(QRectF(*rect), Qt.AlignmentFlag.AlignCenter, text)


def fan(p: QPainter, shots: dict[str, QImage], dy: int = 0, veil: float = 0.0) -> None:
    """Веер снимков; veil - насколько приглушить его фоном (снимки не просвечивают друг сквозь друга)."""
    for name, x, y, w, h, angle, opacity in FAN:
        shot_card(p, shots[name], QRectF(x, y + dy, w, h), opacity=opacity, angle=angle)
    if veil:
        c = QColor(theme.BG)
        c.setAlphaF(veil)
        p.fillRect(QRectF(0, 250 + dy, UI_W, UI_H), c)


def button(hover: bool) -> QImage:
    """Пилюля с градиентом и тенью без фона (фон подкладывается при вырезании)."""
    x, y, w, h = LAYOUT["MainBtn"]
    bx, by, bw, bh = btn_rect("MainBtn")
    img = canvas(bw, bh, None)
    p = painter(img)
    r = QRectF(x - bx, y - by, w, h)
    soft_shadow(p, r.translated(0, 6), 12, QColor(139, 124, 255, 95), 24)
    grad = QLinearGradient(r.topLeft(), r.topRight())
    grad.setColorAt(0, QColor("#9d90ff" if hover else theme.ACCENT))
    grad.setColorAt(1, QColor("#82a0ff" if hover else theme.ACCENT_2))
    p.setPen(Qt.PenStyle.NoPen)
    p.setBrush(grad)
    p.drawRoundedRect(r, 12, 12)
    p.end()
    return img


def crop(bg: QImage, rect: tuple[int, int, int, int], over: QImage | None = None) -> QImage:
    """Кусок фона в rect (дизайн-пиксели), поверх - картинка over того же размера."""
    x, y, w, h = rect
    out = bg.copy(x * K, y * K, w * K, h * K)
    if over is not None:
        p = QPainter(out)
        p.drawImage(0, 0, over)
        p.end()
    return out


# --- фоны экранов


def bg_main(shots: dict[str, QImage]) -> QImage:
    img = canvas(UI_W, UI_H)
    p = painter(img)
    glow(p, 320, 100, 300, 150, "#5a4ce0", 0.42)
    logo(p, LAYOUT["Logo"])
    title(p, "Vesper", LAYOUT["Title"])
    fan(p, shots)
    p.end()
    return img


def bg_done(shots: dict[str, QImage]) -> QImage:
    img = canvas(UI_W, UI_H)
    p = painter(img)
    glow(p, 320, 100, 300, 150, "#2fae84", 0.3)
    logo(p, LAYOUT["DoneLogo"], badge=True)
    fan(p, shots, dy=20, veil=0.45)
    p.end()
    return img


def bg_plain() -> QImage:
    img = canvas(UI_W, UI_H)
    p = painter(img)
    glow(p, 320, 160, 320, 160, "#4b3fd0", 0.22)
    p.end()
    return img


def bg_params() -> QImage:
    img = canvas(UI_W, UI_H)
    p = painter(img)
    p.setPen(QPen(QColor(theme.BORDER), 1))
    p.setBrush(QColor(theme.SURFACE))
    x, y, w, h = LAYOUT["Card"]
    p.drawRoundedRect(QRectF(x + 0.5, y + 0.5, w - 1, h - 1), 16, 16)
    p.end()
    return img


def slide(shot: QImage) -> QImage:
    band = LAYOUT["SlideBand"]
    img = crop(bg_plain(), band)
    p = painter(img)
    x, y, w, h = LAYOUT["SlideCard"]
    shot_card(p, shot, QRectF(x - band[0], y - band[1], w, h))
    p.end()
    return img


# --- мелкие элементы


def toggle(on: bool) -> QImage:
    w, h = TOGGLE
    img = canvas(w, h, theme.SURFACE)
    p = painter(img)
    p.setPen(Qt.PenStyle.NoPen)
    if on:
        grad = QLinearGradient(0, 0, w, 0)
        grad.setColorAt(0, QColor(theme.ACCENT))
        grad.setColorAt(1, QColor(theme.ACCENT_2))
        p.setBrush(grad)
    else:
        p.setBrush(QColor(theme.BORDER_2))
    p.drawRoundedRect(QRectF(0, 0, w, h), h / 2, h / 2)
    p.setBrush(QColor("#ffffff" if on else theme.MUTED))
    p.drawEllipse(QRectF(19 if on else 3, 3, 14, 14))
    p.end()
    return img


def seg(active: str, bg: QImage) -> QImage:
    x, y, w, h = LAYOUT["Seg"]
    img = crop(bg, LAYOUT["Seg"])
    p = painter(img)
    p.setPen(QPen(QColor(theme.BORDER), 1))
    p.setBrush(QColor(theme.SURFACE_2))
    p.drawRoundedRect(QRectF(0.5, 0.5, w - 1, h - 1), 9, 9)
    font = QFont(FONT, 1)
    font.setPixelSize(12)
    font.setWeight(QFont.Weight.DemiBold)
    p.setFont(font)
    half = (w - 4) / 2
    for i, code in enumerate(("RU", "EN")):
        r = QRectF(2 + i * half, 2, half, h - 4)
        if code.lower() == active:
            p.setPen(Qt.PenStyle.NoPen)
            p.setBrush(QColor(theme.BORDER_2))
            p.drawRoundedRect(r, 7, 7)
        p.setPen(QColor(theme.TEXT if code.lower() == active else theme.MUTED))
        p.drawText(r, Qt.AlignmentFlag.AlignCenter, code)
    p.end()
    return img


def pill(w: int, h: int, color: str | QLinearGradient) -> QImage:
    img = canvas(w, h)
    p = painter(img)
    p.setPen(Qt.PenStyle.NoPen)
    p.setBrush(color if isinstance(color, QLinearGradient) else QColor(color))
    p.drawRoundedRect(QRectF(0, 0, w, h), h / 2, h / 2)
    p.end()
    return img


def bar_fill() -> QImage:
    w, h = LAYOUT["Bar"][2:]
    grad = QLinearGradient(0, 0, w, 0)
    grad.setColorAt(0, QColor(theme.ACCENT))
    grad.setColorAt(1, QColor(theme.ACCENT_2))
    return pill(w, h, grad)


# --- снимки программы


def demo_plan(gd: GameData) -> UserState:
    """Демо-план только из вышедших персонажей: Мавуика с оружием, Коломбина, Ситлали, Беннет."""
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
    for e, cover_k in zip(state.plan, COVER):
        req = requirements_for(gd, e)
        for mid, n in req.materials.items():
            spread = 1 if mid == MORA else rnd.uniform(1.0 if cover_k == 1 else 0.85, 1.15)
            inv[mid] = inv.get(mid, 0) + n * cover_k * spread
        exp[req.exp_kind] += req.exp * cover_k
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


def demo_good(gd: GameData, inventory: dict[int, int]) -> str:
    """GOOD-экспорт, как его отдаёт Irminsul: склад и прокачка нескольких персонажей."""
    import json

    def key(name: str) -> str:
        return "".join(w[:1].upper() + w[1:] for w in "".join(ch if ch.isalnum() or ch == " " else "" for ch in name).split())

    materials = {key(gd.material(mid).name_en): n for mid, n in inventory.items()}
    materials["Mora"] = inventory.get(MORA, 0)
    return json.dumps({
        "format": "GOOD", "version": 2, "source": "Irminsul",
        "characters": [
            {"key": "Citlali", "level": 90, "ascension": 6, "constellation": 0,
             "talent": {"auto": 6, "skill": 9, "burst": 9}},
            {"key": "Bennett", "level": 80, "ascension": 6, "constellation": 6,
             "talent": {"auto": 6, "skill": 8, "burst": 8}},
            {"key": "Furina", "level": 90, "ascension": 6, "constellation": 1,
             "talent": {"auto": 1, "skill": 10, "burst": 10}},
        ],
        "weapons": [], "artifacts": [], "materials": materials,
    })


def settle(icons: IconStore, seconds: float = 0.8, timeout: float = 30) -> None:
    """Крутим цикл событий, пока не докачаются иконки (и ещё немного, чтобы всё перерисовалось)."""
    app = QApplication.instance()
    deadline = time.monotonic() + timeout
    while icons._waiting and time.monotonic() < deadline:
        app.processEvents()
        time.sleep(0.02)
    end = time.monotonic() + seconds
    while time.monotonic() < end:
        app.processEvents()
        time.sleep(0.02)


def grab(widget: QWidget) -> QImage:
    img = widget.grab().toImage().convertToFormat(QImage.Format.Format_ARGB32_Premultiplied)
    img.setDevicePixelRatio(1)  # дальше рисуем по пикселям снимка, а не по логическим координатам окна
    return img


def modal(back: QImage, dialog: QImage) -> QImage:
    """Диалог поверх затемнённого окна, как модальное окно в программе."""
    out = back.copy()
    p = QPainter(out)
    p.setRenderHints(QPainter.RenderHint.Antialiasing | QPainter.RenderHint.SmoothPixmapTransform)
    p.fillRect(out.rect(), QColor(5, 6, 10, 140))
    x, y = (out.width() - dialog.width()) / 2, (out.height() - dialog.height()) / 2
    r = QRectF(x, y, dialog.width(), dialog.height())
    path = QPainterPath()
    path.addRoundedRect(r, 44, 44)
    p.setPen(Qt.PenStyle.NoPen)
    p.setBrush(QColor(0, 0, 0, 120))
    p.drawRoundedRect(r.adjusted(-8, 16, 8, 40), 60, 60)
    p.setClipPath(path)
    p.drawImage(r, dialog)
    p.setClipping(False)
    p.setPen(QPen(QColor(theme.BORDER_2), 2))
    p.setBrush(Qt.BrushStyle.NoBrush)
    p.drawPath(path)
    p.end()
    return out


def take_shots(lang: str, tmp: Path) -> dict[str, QImage]:
    """Шесть экранов программы на языке lang: план, склад, распределение, сегодня, события, импорт."""
    apply_language(lang)
    gd = GameData.load(beta_path=tmp / "no-beta.json", lang=lang)
    if gd.beta_count:
        raise SystemExit("в демо-план попала бета - так быть не должно")
    icons = IconStore(tmp / "icons")
    state = demo_plan(gd)
    state.language = lang
    state.inventory = demo_inventory(gd, state)
    win = main_window.MainWindow(gd, state, tmp / f"user_data_{lang}.json", icons, tmp)
    win.resize(*WINDOW)
    win.show()
    settle(icons)
    shots: dict[str, QImage] = {}

    win.plan.list.setCurrentRow(0)
    settle(icons)
    shots["plan"] = grab(win)
    for idx, name in ((1, "inventory"), (2, "allocation"), (3, "today"), (4, "timeline")):
        win._go(idx)
        settle(icons, 1.5 if name == "timeline" else 0.8)
        shots[name] = grab(win)

    win._go(1)
    settle(icons)
    dlg = import_dialog.ImportDialog(win, gd, state)
    dlg.resize(680, 740)
    dlg.show()
    dlg._load_text(demo_good(gd, state.inventory), "буфера обмена" if lang == "ru" else "clipboard")
    settle(icons)
    shots["import"] = modal(shots["inventory"], grab(dlg))
    dlg.close()
    win.close()
    return shots


def stub_network(cache: Path, tmp: Path) -> None:
    """Без сети и системных вызовов: бету не обновляем, VPN не проверяем, ленту событий берём из кеша."""
    main_window.MainWindow._auto_update_beta = lambda self: None
    for mod in (main_window, import_dialog, pickers):
        mod.style_window = lambda w: None
    import_dialog.ImportDialog._check_network = lambda self: self._on_network(RouteInfo(False, "Ethernet", "", True))
    timeline_tab.TimelineTab.refresh = lambda self: None
    # помощник захвата «есть», как у любого, кто поставил Vesper: иначе на снимках будет «Помощник не найден».
    # Запускать его некому: автоимпорт выключен, в окне импорта кнопку никто не жмёт
    helper = tmp / capture.HELPER_NAME
    helper.touch()
    capture.find_helper = lambda: helper
    capture.helper_available = lambda: True
    if (cache / "timeline").is_dir():
        shutil.copytree(cache / "timeline", tmp / "cache" / "timeline")
    timeline_tab.CACHE_DIR = tmp / "cache"


# --- сохранение


def save_png(img: QImage, name: str) -> None:
    out = img.convertToFormat(QImage.Format.Format_RGB32)
    OUT.mkdir(parents=True, exist_ok=True)
    path = OUT / f"{name}.png"
    if not out.save(str(path), "PNG"):
        raise SystemExit(f"не удалось сохранить {path}")


def build(shots_by_lang: dict[str, dict[str, QImage]]) -> None:
    for lang, shots in shots_by_lang.items():
        save_png(bg_main(shots), f"bg_main.{lang}")
        save_png(bg_done(shots), f"bg_done.{lang}")
        for i, name in enumerate(SLIDES, 1):
            save_png(slide(shots[name]), f"slide{i}.{lang}")

    first = next(iter(shots_by_lang.values()))
    main, done, plain, params = bg_main(first), bg_done(first), bg_plain(), bg_params()
    save_png(plain, "bg_plain")
    save_png(params, "bg_params")
    for name, bg, place in (("btn_main", main, "MainBtn"), ("btn_params", params, "ParamsBtn"),
                            ("btn_done", done, "DoneBtn"), ("btn_prep", plain, "PrepBtn")):
        save_png(crop(bg, btn_rect(place), button(False)), name)
        save_png(crop(bg, btn_rect(place), button(True)), f"{name}_hover")
    save_png(toggle(True), "toggle_on")
    save_png(toggle(False), "toggle_off")
    save_png(seg("ru", main), "seg_ru")
    save_png(seg("en", main), "seg_en")
    save_png(pill(*DOT_ON, theme.ACCENT), "dot_on")
    save_png(pill(*DOT_OFF, theme.BORDER_2), "dot_off")
    save_png(pill(*LAYOUT["Bar"][2:], theme.BORDER), "bar_track")
    save_png(bar_fill(), "bar_fill")
    (OUT / "layout.iss").write_bytes(b"\xef\xbb\xbf" + layout_iss().encode("utf-8"))


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--cache", type=Path, default=ROOT / "cache", help="кеш программы (icons, timeline)")
    parser.add_argument("--keep-shots", type=Path, help="сохранить сырые снимки сюда (для проверки)")
    args = parser.parse_args()

    tmp = Path(tempfile.mkdtemp(prefix="vesper-installer-art-"))
    if (args.cache / "icons").is_dir():
        shutil.copytree(args.cache / "icons", tmp / "icons")
    app = QApplication(sys.argv)
    theme.apply_theme(app, tmp / "ui")
    stub_network(args.cache, tmp)

    shots = {lang: take_shots(lang, tmp) for lang in ("ru", "en")}
    if args.keep_shots:
        args.keep_shots.mkdir(parents=True, exist_ok=True)
        for lang, items in shots.items():
            for name, img in items.items():
                img.save(str(args.keep_shots / f"{name}.{lang}.png"))
    build(shots)
    total = sum(f.stat().st_size for f in OUT.iterdir())
    print(f"{OUT.relative_to(ROOT)}: {len(list(OUT.iterdir()))} файлов, {total / 1024 / 1024:.2f} МБ")
    app.quit()
    shutil.rmtree(tmp, ignore_errors=True)
    return 0


if __name__ == "__main__":
    sys.exit(main())
