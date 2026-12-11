"""Карточка прогресса цели картинкой 1600×900: арт слева, материалы списком справа, скромная подпись внизу.

Рисует по готовым картинкам (имя -> QPixmap) и в сеть не ходит: их заранее докачивает окно «Поделиться».
Чего нет, то заменяется: арт - крупной иконкой на свечении цвета редкости, иконка материала - плашкой редкости.
Размер всегда один, от масштаба экрана не зависит.
"""

from __future__ import annotations

import math

from PySide6.QtCore import QPointF, QRectF, QSize, Qt
from PySide6.QtGui import QColor, QFont, QFontMetrics, QImage, QLinearGradient, QPainter, QPainterPath, QPixmap, QRadialGradient

from ..i18n import tr
from ..share_card import CardRow, ShareCard
from .icons import logo_pixmap
from .theme import (
    ACCENT,
    ACCENT_2,
    BG,
    BLUE,
    ELEMENT_COLORS,
    FONT_FAMILIES,
    GOLD,
    GREEN,
    MUTED,
    RARITY_BG,
    RED,
    SURFACE_3,
    TEXT,
    fmt_short,
)

SIZE = QSize(1600, 900)
ART_W = 600  # колонка арта; он растворяется в фон до её края
TEXT_X, TEXT_W = 640, 916  # отсюда начинается текст и до правого края с отступом 44
TOP, BOTTOM = 40, 820  # блок справа стоит по центру между ними, ниже - подпись
SITE = "vesper-app.ru"
DISPLAY_FONTS = ["Segoe UI Variable Display", *FONT_FAMILIES]

NAME_PX, NAME_MIN_PX = 56, 40
ROW_H, ICON = 62, 50  # строка материала и её иконка, пока строк немного
COL_GAP = 36
STATE_COLORS = {"ok": GREEN, "craft": BLUE, "missing": RED}


def _font(px: int, weight: QFont.Weight = QFont.Weight.Normal, display: bool = False) -> QFont:
    f = QFont()
    f.setFamilies(DISPLAY_FONTS if display else FONT_FAMILIES)
    f.setPixelSize(px)
    f.setWeight(weight)
    return f


def _alpha(color: str, a: float) -> QColor:
    c = QColor(color)
    c.setAlphaF(a)
    return c


def render(card: ShareCard, images: dict[str, QPixmap]) -> QImage:
    img = QImage(SIZE, QImage.Format.Format_ARGB32_Premultiplied)
    img.fill(QColor(BG))
    p = QPainter(img)
    p.setRenderHints(QPainter.RenderHint.Antialiasing | QPainter.RenderHint.SmoothPixmapTransform
                     | QPainter.RenderHint.TextAntialiasing)
    _art(p, card, images)
    # отсвет цвета стихии из правого верхнего угла - поверх арта, чтобы на его краю не было шва
    glow = QRadialGradient(QPointF(SIZE.width() * 0.85, 0), SIZE.width() * 0.7)
    glow.setColorAt(0, _alpha(ELEMENT_COLORS.get(card.element_en, ACCENT), 0.10))
    glow.setColorAt(1, _alpha(BG, 0))
    p.fillRect(QRectF(0, 0, SIZE.width(), SIZE.height()), glow)

    rows = len(card.rows)
    per = math.ceil(rows / 2)
    head_h = _header_height()
    list_h = per * ROW_H - (ROW_H - ICON) if rows else 40
    room = BOTTOM - TOP - head_h
    row_h = ROW_H if list_h <= room else room / per  # много строк - ужимаем их по высоте
    list_h = min(list_h, room)
    y = TOP + (BOTTOM - TOP - head_h - list_h) / 2
    y = _header(p, card, y)
    if rows:
        _rows(p, card.rows, images, y, row_h)
    else:
        p.setFont(_font(28, QFont.Weight.DemiBold))
        p.setPen(QColor(GREEN))
        p.drawText(QRectF(TEXT_X, y, TEXT_W, 40), Qt.AlignmentFlag.AlignVCenter, tr("Цель уже достигнута"))
    _signature(p)
    p.end()
    return img


# --- арт

def _art(p: QPainter, card: ShareCard, images: dict[str, QPixmap]) -> None:
    art = images.get(card.art)
    if art is not None and not art.isNull() and card.kind == "character":
        # арт персонажа широкий: заполняем им колонку по центру и растворяем правую часть в фон
        rect = QRectF(-150, 0, ART_W + 160, SIZE.height())
        s = max(rect.width() / art.width(), rect.height() / art.height())
        sw, sh = rect.width() / s, rect.height() / s
        p.drawPixmap(rect, art, QRectF((art.width() - sw) / 2, (art.height() - sh) / 2, sw, sh))
        fade = QLinearGradient(rect.right() - rect.width() * 0.42, 0, rect.right() - 2, 0)
        fade.setColorAt(0, _alpha(BG, 0))
        fade.setColorAt(1, QColor(BG))
        p.fillRect(rect, fade)
        return
    _rarity_glow(p, card.rarity)
    if art is not None and not art.isNull():  # арт оружия узкий и высокий: вписываем по высоте
        s = min((ART_W - 80) / art.width(), (SIZE.height() - 80) / art.height())
        w, h = art.width() * s, art.height() * s
        p.drawPixmap(QRectF((ART_W - w) / 2, (SIZE.height() - h) / 2, w, h), art, QRectF(art.rect()))
        return
    icon = images.get(card.icon)
    if icon is not None and not icon.isNull():  # иконка обрезана квадратом: кладём её на плашку, как в игре
        _tile(p, QRectF(ART_W / 2 - 180, SIZE.height() / 2 - 180, 360, 360), icon, card.rarity, 0.12)


def _rarity_glow(p: QPainter, rarity: int) -> None:
    center = QPointF(ART_W / 2, SIZE.height() / 2)
    glow = QRadialGradient(center, 330)
    glow.setColorAt(0, _alpha(RARITY_BG.get(rarity, RARITY_BG[0])[1], 0.35))
    glow.setColorAt(1, _alpha(BG, 0))
    p.fillRect(QRectF(0, 0, SIZE.width(), SIZE.height()), glow)  # не по колонке: на её краю была бы ступенька


# --- шапка: имя, звёзды и плашки, цель, «Собрано»

def _header_height() -> float:
    return (QFontMetrics(_font(NAME_PX, QFont.Weight.Bold, True)).height() + 6 + 38 + 14
            + QFontMetrics(_font(26)).height() + 22 + 72 + 30)


def _header(p: QPainter, card: ShareCard, y: float) -> float:
    # имя: если не влезает - мельче, дальше многоточие
    px = NAME_PX
    while px > NAME_MIN_PX and QFontMetrics(_font(px, QFont.Weight.Bold, True)).horizontalAdvance(card.name) > TEXT_W:
        px -= 2
    f = _font(px, QFont.Weight.Bold, True)
    name_h = QFontMetrics(_font(NAME_PX, QFont.Weight.Bold, True)).height()
    p.setFont(f)
    p.setPen(QColor(TEXT))
    p.drawText(QRectF(TEXT_X, y, TEXT_W, name_h), Qt.AlignmentFlag.AlignVCenter,
               QFontMetrics(f).elidedText(card.name, Qt.TextElideMode.ElideRight, TEXT_W))
    y += name_h + 6

    f = _font(26)
    stars = "★" * card.rarity
    p.setFont(f)
    p.setPen(QColor(GOLD))
    p.drawText(QRectF(TEXT_X, y, TEXT_W, 38), Qt.AlignmentFlag.AlignVCenter, stars)
    x = TEXT_X + QFontMetrics(f).horizontalAdvance(stars) + 16
    if card.element:
        x = _pill(p, x, y, card.element, ELEMENT_COLORS.get(card.element_en, MUTED)) + 10
    if card.weapon:
        x = _pill(p, x, y, card.weapon, MUTED) + 10
    if card.beta:
        _pill(p, x, y, tr("БЕТА"), ACCENT)
    y += 38 + 14

    f = _font(26)
    goal_h = QFontMetrics(f).height()
    p.setFont(f)
    p.setPen(QColor(MUTED))
    p.drawText(QRectF(TEXT_X, y, TEXT_W, goal_h), Qt.AlignmentFlag.AlignVCenter,
               QFontMetrics(f).elidedText(card.goal, Qt.TextElideMode.ElideRight, TEXT_W))
    y += goal_h + 22

    done = card.coverage >= 1
    pct = f"{100 if done else min(99, round(card.coverage * 100))}%"  # 99,6% - ещё не «всё есть»
    base = y + 46  # «Собрано» и процент - на одной базовой линии
    p.setFont(_font(24))
    p.drawText(QPointF(TEXT_X, base), tr("Собрано"))
    f = _font(44, QFont.Weight.Bold, True)
    p.setFont(f)
    p.setPen(QColor(GREEN if done else TEXT))
    p.drawText(QPointF(TEXT_X + TEXT_W - QFontMetrics(f).horizontalAdvance(pct), base), pct)
    bar = QRectF(TEXT_X, y + 58, TEXT_W, 14)
    p.setPen(Qt.PenStyle.NoPen)
    p.setBrush(QColor(SURFACE_3))
    p.drawRoundedRect(bar, 7, 7)
    fill = QRectF(bar.left(), bar.top(), max(bar.height(), bar.width() * min(1.0, card.coverage)), bar.height())
    if done:
        p.setBrush(QColor(GREEN))
    else:
        grad = QLinearGradient(fill.topLeft(), fill.topRight())
        grad.setColorAt(0, QColor(ACCENT))
        grad.setColorAt(1, QColor(ACCENT_2))
        p.setBrush(grad)
    p.drawRoundedRect(fill, 7, 7)
    return y + 72 + 30


def _pill(p: QPainter, x: float, y: float, text: str, color: str) -> float:
    """Плашка высотой 38 с текстом цвета color на его же полупрозрачном фоне. Возвращает правый край."""
    f = _font(20, QFont.Weight.DemiBold)
    rect = QRectF(x, y, QFontMetrics(f).horizontalAdvance(text) + 28, 38)
    p.setPen(Qt.PenStyle.NoPen)
    p.setBrush(_alpha(color, 0.15))
    p.drawRoundedRect(rect, 19, 19)
    p.setFont(f)
    p.setPen(QColor(color))
    p.drawText(rect, Qt.AlignmentFlag.AlignCenter, text)
    return rect.right()


# --- материалы

def _rows(p: QPainter, rows: list[CardRow], images: dict[str, QPixmap], y: float, row_h: float) -> None:
    per = math.ceil(len(rows) / 2)
    icon = min(ICON, row_h - 10)
    px = max(14, round(19 * icon / ICON))
    col_w = (TEXT_W - COL_GAP) / 2
    f, fb = _font(px), _font(px, QFont.Weight.DemiBold)
    for i, row in enumerate(rows):
        x = TEXT_X + (i // per) * (col_w + COL_GAP)
        top = y + (i % per) * row_h
        _tile(p, QRectF(x, top, icon, icon), images.get(row.icon), row.rarity)
        tx = x + icon + 16
        color = QColor(STATE_COLORS[row.state])
        nums = f"{fmt_short(row.have)} / {fmt_short(row.need)}"
        nums_w = QFontMetrics(fb).horizontalAdvance(nums)
        base = top + icon * 0.42
        p.setFont(f)
        p.setPen(QColor(TEXT))
        p.drawText(QPointF(tx, base), QFontMetrics(f).elidedText(row.name, Qt.TextElideMode.ElideRight,
                                                               int(col_w - icon - 16 - nums_w - 14)))
        p.setFont(fb)
        p.setPen(color)
        p.drawText(QPointF(x + col_w - nums_w, base), nums)
        bar = QRectF(tx, top + icon * 0.62, col_w - icon - 16, max(6.0, icon * 0.13))
        r = bar.height() / 2
        p.setPen(Qt.PenStyle.NoPen)
        p.setBrush(QColor(SURFACE_3))
        p.drawRoundedRect(bar, r, r)
        p.setBrush(color)
        frac = min(1.0, row.have / row.need) if row.need else 1.0
        p.drawRoundedRect(QRectF(bar.left(), bar.top(), max(bar.height(), bar.width() * frac), bar.height()), r, r)



def _tile(p: QPainter, rect: QRectF, icon: QPixmap | None, rarity: int, radius: float = 0.22) -> None:
    """Иконка на плашке редкости, как в игре (см. icons.compose_tile)."""
    top, bottom = RARITY_BG.get(rarity, RARITY_BG[0])
    grad = QLinearGradient(rect.topLeft(), rect.bottomRight())
    grad.setColorAt(0, QColor(top))
    grad.setColorAt(1, QColor(bottom))
    shape = QPainterPath()
    shape.addRoundedRect(rect, rect.width() * radius, rect.width() * radius)
    p.fillPath(shape, grad)
    if icon is not None and not icon.isNull():
        p.save()
        p.setClipPath(shape)
        p.drawPixmap(rect, icon, QRectF(icon.rect()))
        p.restore()


# --- подпись

def _signature(p: QPainter) -> None:
    f = _font(20)
    text_w = QFontMetrics(f).horizontalAdvance(SITE)
    right, bottom = SIZE.width() - 36, SIZE.height() - 36
    x = right - text_w
    p.setOpacity(0.55)
    p.drawPixmap(QPointF(x - 23 - 10, bottom - 24 + 0.5), logo_pixmap(23))
    p.setFont(f)
    p.setPen(QColor(MUTED))
    p.drawText(QRectF(x, bottom - 24, text_w + 2, 24), Qt.AlignmentFlag.AlignVCenter, SITE)
    p.setOpacity(1)
