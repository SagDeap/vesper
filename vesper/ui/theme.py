"""Дизайн-токены, стили Qt, цвета редкости/стихий и форматирование чисел."""

from __future__ import annotations

import sys
from pathlib import Path

from PySide6.QtGui import QColor, QFont, QPalette
from PySide6.QtWidgets import QApplication, QWidget

BG = "#0f1117"
SIDEBAR = "#0b0d12"
SURFACE = "#161922"
SURFACE_2 = "#1d2130"
SURFACE_3 = "#262b3d"
BORDER = "#242a3a"
BORDER_2 = "#343b52"
TEXT = "#e9ebf1"
MUTED = "#8c93a8"
FAINT = "#5d647a"
ACCENT = "#8b7cff"
ACCENT_2 = "#6a8dff"
GOLD = "#e8c37a"
GREEN = "#4ad6a0"
RED = "#ff6b81"
BLUE = "#6aa8ff"
ORANGE = "#ffb35c"

ELEMENT_COLORS = {
    "Anemo": "#5fd1b2",
    "Geo": "#f2b443",
    "Electro": "#b48cff",
    "Dendro": "#9fd14a",
    "Hydro": "#4cb8ff",
    "Pyro": "#ff7a45",
    "Cryo": "#8fe0f0",
}

# Фон иконок как в игре: (верх, низ) градиента по редкости; 0 - нейтральный
RARITY_BG = {
    0: ("#1d2130", "#2a3044"),
    1: ("#5f636b", "#8a8e96"),
    2: ("#3d6a5f", "#5c9a84"),
    3: ("#3f5d8f", "#5d8dcb"),
    4: ("#5d4a8a", "#a07ecb"),
    5: ("#8d5a2b", "#d29f46"),
}

FONT_FAMILIES = ["Segoe UI Variable Text", "Segoe UI", "Inter", "Arial"]


def rgba(color: str, alpha: float) -> str:
    c = QColor(color)
    return f"rgba({c.red()}, {c.green()}, {c.blue()}, {alpha})"


def _stylesheet(chevron: str) -> str:
    accent_soft = rgba(ACCENT, 0.16)
    grad = f"qlineargradient(x1:0, y1:0, x2:1, y2:0, stop:0 {ACCENT}, stop:1 {ACCENT_2})"
    grad_hover = "qlineargradient(x1:0, y1:0, x2:1, y2:0, stop:0 #9d90ff, stop:1 #82a0ff)"
    return f"""
* {{ outline: 0; }}
QMainWindow, QDialog {{ background: {BG}; }}
QFrame#sidebar {{ background: {SIDEBAR}; border-right: 1px solid {BORDER}; }}
QLabel#appTitle {{ font-size: 12.5pt; font-weight: 600; }}
QLabel#h1 {{ font-size: 19pt; font-weight: 600; }}
QLabel#h2 {{ font-size: 12pt; font-weight: 600; }}
QLabel#muted {{ color: {MUTED}; }}
QLabel#faint {{ color: {FAINT}; font-size: 8.5pt; }}
QLabel#warning {{ color: {ORANGE}; }}
QLabel#metricValue {{ font-size: 20pt; font-weight: 600; }}
QFrame#card {{ background: {SURFACE}; border: 1px solid {BORDER}; border-radius: 16px; }}
QFrame#chip {{ background: {SURFACE_2}; border: 1px solid transparent; border-radius: 12px; }}
QFrame#chip:hover {{ border-color: {BORDER_2}; }}
QFrame#row {{ background: {SURFACE_2}; border-radius: 12px; }}
QFrame#choice {{ background: {SURFACE}; border: 1px solid {BORDER}; border-radius: 16px; }}
QFrame#choice:hover, QFrame#choice:focus {{ background: {SURFACE_2}; border-color: {ACCENT}; }}
QFrame#segmented {{ background: {SURFACE_2}; border: 1px solid {BORDER}; border-radius: 12px; }}

QPushButton {{
    background: {SURFACE_2}; color: {TEXT}; border: 1px solid {BORDER};
    border-radius: 10px; padding: 8px 14px;
}}
QPushButton:hover {{ background: {SURFACE_3}; border-color: {BORDER_2}; }}
QPushButton:pressed {{ background: {BORDER}; }}
QPushButton:disabled {{ color: {FAINT}; background: {SURFACE}; border-color: {BORDER}; }}
QPushButton#primary {{ background: {grad}; color: white; border: none; font-weight: 600; }}
QPushButton#primary:hover {{ background: {grad_hover}; }}
QPushButton#ghost {{ background: transparent; border: none; color: {MUTED}; padding: 6px 10px; }}
QPushButton#ghost:hover {{ background: {SURFACE_2}; color: {TEXT}; }}
QPushButton#ghost:disabled {{ color: {BORDER_2}; background: transparent; }}
QPushButton#pill {{ border-radius: 13px; padding: 4px 12px; font-size: 9pt; }}
QPushButton#nav {{
    text-align: left; padding: 10px 14px; border: none; border-radius: 10px;
    color: {MUTED}; background: transparent; font-size: 10.5pt;
}}
QPushButton#nav:hover {{ background: {SURFACE_2}; color: {TEXT}; }}
QPushButton#nav:checked {{ background: {accent_soft}; color: {TEXT}; font-weight: 600; }}
QPushButton#seg {{
    background: transparent; border: none; border-radius: 9px; padding: 6px 14px; color: {MUTED};
}}
QPushButton#seg:hover {{ color: {TEXT}; }}
QPushButton#seg:checked {{ background: {SURFACE_3}; color: {TEXT}; font-weight: 600; }}
QToolButton#stepBtn {{
    background: transparent; border: none; border-radius: 7px; color: {MUTED};
    font-size: 12pt; min-width: 26px; min-height: 26px;
}}
QToolButton#stepBtn:hover {{ background: {SURFACE_3}; color: {TEXT}; }}
QToolButton#stepBtn:disabled {{ color: {BORDER_2}; }}
QFrame#stepper {{ background: {SURFACE_2}; border: 1px solid {BORDER}; border-radius: 10px; }}
QSpinBox#stepValue {{ background: transparent; border: none; font-weight: 600; padding: 0; }}

QLineEdit, QSpinBox, QComboBox, QPlainTextEdit {{
    background: {SURFACE_2}; border: 1px solid {BORDER}; border-radius: 10px;
    padding: 7px 10px; color: {TEXT}; selection-background-color: {ACCENT}; selection-color: white;
}}
QLineEdit:focus, QSpinBox:focus, QComboBox:focus, QPlainTextEdit:focus {{ border-color: {ACCENT}; }}
QSpinBox#invSpin {{ padding: 5px 6px; font-weight: 600; }}
QComboBox::drop-down {{ border: none; width: 28px; }}
QComboBox::down-arrow {{ image: url("{chevron}"); width: 12px; height: 12px; }}
QComboBox QAbstractItemView {{
    background: {SURFACE_2}; border: 1px solid {BORDER_2}; border-radius: 10px; padding: 4px;
    selection-background-color: {accent_soft}; selection-color: {TEXT}; outline: 0;
}}
QListWidget, QListView {{ background: transparent; border: none; }}
QScrollArea {{ background: transparent; border: none; }}
QScrollArea > QWidget > QWidget {{ background: transparent; }}
QScrollBar:vertical {{ background: transparent; width: 10px; margin: 4px 2px; }}
QScrollBar:horizontal {{ background: transparent; height: 10px; margin: 2px 4px; }}
QScrollBar::handle:vertical {{ background: {BORDER_2}; border-radius: 3px; min-height: 36px; }}
QScrollBar::handle:horizontal {{ background: {BORDER_2}; border-radius: 3px; min-width: 36px; }}
QScrollBar::handle:hover {{ background: {FAINT}; }}
QScrollBar::add-line, QScrollBar::sub-line {{ width: 0; height: 0; }}
QScrollBar::add-page, QScrollBar::sub-page {{ background: transparent; }}
QToolTip {{
    background: {SURFACE_3}; color: {TEXT}; border: 1px solid {BORDER_2}; border-radius: 8px; padding: 8px;
}}
QProgressBar {{ background: {SURFACE_2}; border: none; border-radius: 4px; max-height: 8px; color: transparent; }}
QProgressBar::chunk {{ background: {grad}; border-radius: 4px; }}
QMenu {{ background: {SURFACE_2}; border: 1px solid {BORDER_2}; border-radius: 10px; padding: 6px; }}
QMenu::item {{ padding: 7px 18px; border-radius: 6px; }}
QMenu::item:selected {{ background: {accent_soft}; }}
QMenu::separator {{ height: 1px; background: {BORDER}; margin: 4px 8px; }}
QSplitter::handle {{ background: transparent; }}
"""


def apply_theme(app: QApplication, assets_dir: Path) -> None:
    app.setStyle("Fusion")
    pal = QPalette()
    roles = {
        QPalette.ColorRole.Window: BG,
        QPalette.ColorRole.WindowText: TEXT,
        QPalette.ColorRole.Base: SURFACE_2,
        QPalette.ColorRole.AlternateBase: SURFACE,
        QPalette.ColorRole.Text: TEXT,
        QPalette.ColorRole.Button: SURFACE_2,
        QPalette.ColorRole.ButtonText: TEXT,
        QPalette.ColorRole.Highlight: ACCENT,
        QPalette.ColorRole.HighlightedText: "#ffffff",
        QPalette.ColorRole.ToolTipBase: SURFACE_3,
        QPalette.ColorRole.ToolTipText: TEXT,
        QPalette.ColorRole.PlaceholderText: FAINT,
        QPalette.ColorRole.Link: BLUE,
        QPalette.ColorRole.Mid: BORDER,
        QPalette.ColorRole.Dark: SIDEBAR,
    }
    for role, color in roles.items():
        pal.setColor(role, QColor(color))
    for role in (QPalette.ColorRole.Text, QPalette.ColorRole.ButtonText, QPalette.ColorRole.WindowText):
        pal.setColor(QPalette.ColorGroup.Disabled, role, QColor(FAINT))
    app.setPalette(pal)

    font = QFont()
    font.setFamilies(FONT_FAMILIES)
    font.setPointSizeF(10)
    app.setFont(font)

    assets_dir.mkdir(parents=True, exist_ok=True)
    chevron = assets_dir / "chevron-down.svg"
    chevron.write_text(
        '<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 24 24" fill="none" '
        f'stroke="{MUTED}" stroke-width="2.5" stroke-linecap="round" stroke-linejoin="round">'
        '<path d="m6 9 6 6 6-6"/></svg>',
        encoding="utf-8",
    )
    app.setStyleSheet(_stylesheet(chevron.as_posix()))


def style_window(widget: QWidget) -> None:
    """Тёмный заголовок окна в Windows 10/11 (и цвет рамки в 11)."""
    if sys.platform != "win32":
        return
    try:
        import ctypes

        hwnd = int(widget.winId())
        dwm = ctypes.windll.dwmapi
        on = ctypes.c_int(1)
        if dwm.DwmSetWindowAttribute(hwnd, 20, ctypes.byref(on), ctypes.sizeof(on)) != 0:
            dwm.DwmSetWindowAttribute(hwnd, 19, ctypes.byref(on), ctypes.sizeof(on))
        c = QColor(SIDEBAR)
        colorref = ctypes.c_int(c.red() | (c.green() << 8) | (c.blue() << 16))
        dwm.DwmSetWindowAttribute(hwnd, 35, ctypes.byref(colorref), ctypes.sizeof(colorref))
    except Exception:
        pass


NBSP = " "


def fmt_int(n: int) -> str:
    return f"{n:,}".replace(",", NBSP)


def fmt_short(n: int) -> str:
    """Компактная запись для маленьких плашек: 12 345, 420 тыс., 2,09 млн."""
    if n >= 1_000_000:
        return f"{n / 1_000_000:.2f}".rstrip("0").rstrip(".").replace(".", ",") + f"{NBSP}млн"
    if n >= 100_000:
        return f"{n // 1000}{NBSP}тыс."
    return fmt_int(n)
