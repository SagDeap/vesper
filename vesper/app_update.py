"""Новая версия Vesper на GitHub: проверка, проверка скачанного файла и перезапуск.

Установленная версия (рядом лежит unins000.exe) качает установщик и запускает его тихо: он ставится
поверх и сам открывает Vesper заново. Переносная качает новый exe в ту же папку и запускает его,
а новый удаляет старый, когда тот закроется. Из исходников только показываем, что вышло.
Сеть - в интерфейсе (QtNetwork), здесь только то, что можно проверить тестами.
"""

from __future__ import annotations

import ctypes
import hashlib
import os
import re
import subprocess
import sys
import tempfile
import threading
import time
from dataclasses import dataclass, field
from pathlib import Path

from . import __version__
from .i18n import tr
from .paths import APP_DIR, FROZEN, INSTALL_DIR

REPO = "SagDeap/vesper-app"
# VESPER_UPDATE_URL - подменить адрес для проверки на своём сервере
DEFAULT_URL = f"https://api.github.com/repos/{REPO}/releases/latest"
LATEST_URL = os.environ.get("VESPER_UPDATE_URL") or DEFAULT_URL
RELEASES_PAGE = f"https://github.com/{REPO}/releases/latest"

INSTALLER, PORTABLE = "installer", "portable"
CLEANUP_ARG = "--cleanup-old"
# Текст релиза: сначала по-русски, после этой строки - по-английски. На странице GitHub её не видно.
EN_NOTES = "<!-- en -->"
_ASSET_PATTERNS = {
    INSTALLER: re.compile(r"VesperSetup-[\d.]+\.exe"),
    PORTABLE: re.compile(r"Vesper-[\d.]+-portable\.exe"),
}


def parse_version(text: str) -> tuple[int, int, int] | None:
    m = re.fullmatch(r"v?(\d+)(?:\.(\d+))?(?:\.(\d+))?", text.strip())
    return tuple(int(x or 0) for x in m.groups()) if m else None


def is_newer(tag: str, current: str = __version__) -> bool:
    new, cur = parse_version(tag), parse_version(current)
    return bool(new and cur and new > cur)


def install_kind() -> str | None:
    """Как запущен Vesper: из установщика, переносной exe или из исходников (None)."""
    if not FROZEN:
        return None
    return INSTALLER if (INSTALL_DIR / "unins000.exe").exists() else PORTABLE


@dataclass
class Asset:
    name: str
    url: str
    size: int = 0
    sha256: str = ""


@dataclass
class Release:
    tag: str
    notes: str = ""
    page: str = RELEASES_PAGE
    assets: dict[str, Asset] = field(default_factory=dict)

    @property
    def version(self) -> str:
        return self.tag.removeprefix("v")

    def notes_for(self, lang: str) -> str:
        """Что нового на языке интерфейса. Если английской части нет, весь текст как есть."""
        ru, mark, en = self.notes.partition(EN_NOTES)
        if not mark:
            return self.notes
        return (en if lang == "en" else ru).strip()


def parse_release(data: dict) -> Release | None:
    """Ответ GitHub API (releases/latest) -> Release; черновики и пре-релизы не предлагаем."""
    tag = str(data.get("tag_name") or "")
    if data.get("draft") or data.get("prerelease") or not parse_version(tag):
        return None
    release = Release(tag, str(data.get("body") or ""), str(data.get("html_url") or RELEASES_PAGE))
    for a in data.get("assets") or []:
        name = str(a.get("name") or "")
        kind = next((k for k, pattern in _ASSET_PATTERNS.items() if pattern.fullmatch(name)), None)
        if kind is None or not a.get("browser_download_url"):
            continue
        digest = str(a.get("digest") or "")
        release.assets[kind] = Asset(name, a["browser_download_url"], int(a.get("size") or 0),
                                     digest.removeprefix("sha256:") if digest.startswith("sha256:") else "")
    return release


def download_path(kind: str | None, asset: Asset) -> Path | None:
    """Куда качать. None - обновиться само не получится, остаётся страница релиза."""
    if kind == INSTALLER:
        folder = Path(tempfile.gettempdir()) / "Vesper-update"
        folder.mkdir(parents=True, exist_ok=True)
        return folder / asset.name
    if kind == PORTABLE and APP_DIR == INSTALL_DIR:  # папка с exe доступна на запись
        return INSTALL_DIR / asset.name
    return None


def check_file(path: Path, asset: Asset) -> str | None:
    """None, если файл скачался целым, иначе что не так."""
    size = path.stat().st_size
    if asset.size and size != asset.size:
        return tr("файл скачался не полностью ({size} из {total} байт)", size=size, total=asset.size)
    if asset.sha256:
        h = hashlib.sha256()
        with path.open("rb") as f:
            for chunk in iter(lambda: f.read(1 << 20), b""):
                h.update(chunk)
        if h.hexdigest().lower() != asset.sha256.lower():
            return tr("контрольная сумма не совпала с той, что на GitHub")
    return None


def launch(kind: str, path: Path) -> None:
    """Запускает скачанное. Сразу после этого Vesper должен закрыться."""
    if kind == INSTALLER:
        # тихо ставится поверх (в ту же папку и с теми же правами), /RELAUNCH=1 - открыть Vesper после
        _spawn(path, ["/SILENT", "/SUPPRESSMSGBOXES", "/NORESTART", "/CLOSEAPPLICATIONS", "/RELAUNCH=1"])
    else:
        _spawn(path, [CLEANUP_ARG, str(Path(sys.executable).resolve())])


def _clean_env() -> None:
    """Забываем служебные переменные PyInstaller, иначе новый exe решит, что он дочерний процесс
    старого, и станет искать свои файлы во временной папке, которую старый удалит при выходе.
    Меняем своё окружение целиком: после запуска мы всё равно закрываемся, а ShellExecute его унаследует."""
    for key in [k for k in os.environ if k.startswith("_PYI_") or k.startswith("_MEIPASS")]:
        del os.environ[key]
    os.environ["PYINSTALLER_RESET_ENVIRONMENT"] = "1"


def _spawn(exe: Path, args: list[str]) -> None:
    _clean_env()
    flags = subprocess.DETACHED_PROCESS | subprocess.CREATE_NEW_PROCESS_GROUP if sys.platform == "win32" else 0
    try:
        subprocess.Popen([str(exe), *args], cwd=str(exe.parent), close_fds=True, creationflags=flags)
    except OSError as exc:
        if getattr(exc, "winerror", None) != 740:  # ERROR_ELEVATION_REQUIRED: установка для всех пользователей
            raise
        params = subprocess.list2cmdline(args)
        if ctypes.windll.shell32.ShellExecuteW(None, "runas", str(exe), params, str(exe.parent), 1) <= 32:
            raise OSError(tr("Windows не дала запустить установщик с правами администратора")) from exc


# --- переносная версия: убрать старый exe после обновления

def safe_to_remove(old: Path, current: Path) -> bool:
    """Удаляем только старый Vesper*.exe из той же папки, не самих себя."""
    try:
        old, current = old.resolve(), current.resolve()
    except OSError:
        return False
    return (old != current and old.parent == current.parent and old.suffix.lower() == ".exe"
            and old.name.lower().startswith("vesper") and old.is_file())


def cleanup_old(argv: list[str]) -> None:
    """Запущены с --cleanup-old <путь>: в фоне ждём, пока старая версия закроется, и удаляем её."""
    if CLEANUP_ARG not in argv:
        return
    i = argv.index(CLEANUP_ARG)
    if i + 1 >= len(argv):
        return
    old = Path(argv[i + 1])
    if safe_to_remove(old, Path(sys.executable)):
        threading.Thread(target=_remove_when_free, args=(old,), daemon=True).start()


def _remove_when_free(old: Path, attempts: int = 60, delay: float = 0.5) -> None:
    for _ in range(attempts):
        try:
            old.unlink()
            return
        except FileNotFoundError:
            return
        except OSError:  # старая версия ещё не закрылась
            time.sleep(delay)
