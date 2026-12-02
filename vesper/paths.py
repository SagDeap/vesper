"""Где программа хранит файлы.

Из исходников всё лежит в папке проекта. Собранный .exe (PyInstaller, один файл) распаковывает код
во временную папку, поэтому всё изменяемое - план, кеш иконок, обновлённая база - хранится рядом
с .exe (переносной режим), а если туда писать нельзя (например, Program Files) - в %APPDATA%\\Vesper.
Вшитая в .exe база используется, пока её не обновили.
"""

from __future__ import annotations

import os
import sys
import tempfile
from pathlib import Path

FROZEN = bool(getattr(sys, "frozen", False))
PACKAGE_DIR = Path(__file__).resolve().parent
BUNDLED_DATA_DIR = PACKAGE_DIR / "data"
INSTALL_DIR = Path(sys.executable).resolve().parent if FROZEN else PACKAGE_DIR.parent


def _writable(path: Path) -> bool:
    try:
        path.mkdir(parents=True, exist_ok=True)
        with tempfile.TemporaryFile(dir=path):
            pass
        return True
    except OSError:
        return False


def _app_dir() -> Path:
    if not FROZEN or _writable(INSTALL_DIR):
        return INSTALL_DIR
    return Path(os.environ.get("APPDATA") or Path.home()) / "Vesper"


APP_DIR = _app_dir()
DATA_DIR = APP_DIR / "data" if FROZEN else BUNDLED_DATA_DIR  # сюда пишет «Обновить базу»
STATE_FILE = APP_DIR / "user_data.json"
CACHE_DIR = APP_DIR / "cache"


def data_file(name: str) -> Path:
    """Обновлённый файл базы, если он есть, иначе вшитый."""
    updated = DATA_DIR / name
    return updated if updated.exists() else BUNDLED_DATA_DIR / name
