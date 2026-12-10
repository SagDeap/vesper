"""Импорт прямо из игры через помощника vesper-capture.exe.

Помощник (папка capture/, Rust, основа - Irminsul) слушает сеть через встроенный в Windows PktMon,
ждёт входа в игру и пишет склад, персонажей и мору в формате GOOD. Слушать сеть можно только
с правами администратора, поэтому запускаем его через UAC (ShellExecuteEx, runas). Вывод такого
процесса не перехватить, так что общаемся через файлы во временной папке:
    status.jsonl - события по строке JSON, result.json - готовый GOOD, helper.log - журнал,
    stop - если файл появился, помощник аккуратно выходит.
"""

from __future__ import annotations

import ctypes
import json
import os
import secrets
import shutil
import subprocess
import sys
import tempfile
from dataclasses import dataclass
from pathlib import Path
from typing import Callable, Protocol

from .i18n import tr
from .paths import CACHE_DIR, INSTALL_DIR, PACKAGE_DIR

HELPER_NAME = "vesper-capture.exe"

# Коды выхода помощника (capture/src/session.rs, Outcome)
DONE = 0
INTERNAL = 1
USAGE = 2
NOT_ADMIN = 10
CAPTURE_FAILED = 11
NO_GAME = 20
NEED_RELOGIN = 21
NO_DATA = 22
CANCELLED = 23
NO_TRAFFIC = 24
PACKET_LOSS = 25


def find_helper() -> Path | None:
    """Рядом с Vesper.exe (установщик), внутри onefile-сборки или в capture/target после cargo build."""
    root = PACKAGE_DIR.parent
    candidates = [
        INSTALL_DIR / HELPER_NAME,
        root / HELPER_NAME,
        root / "capture" / "target" / "release" / HELPER_NAME,
    ]
    return next((p for p in candidates if p.is_file()), None)


class CaptureDeclined(Exception):
    """Пользователь нажал «Нет» в окне UAC."""


class Process(Protocol):
    def poll(self) -> int | None: ...
    def close(self) -> None: ...


Launcher = Callable[[Path, list[str], int], Process]


class _ElevatedProcess:
    """Процесс, запущенный через UAC. Ждать его и узнать код выхода можно, а убить - нет."""

    def __init__(self, handle: int):
        self._handle = handle
        self._code: int | None = None

    def poll(self) -> int | None:
        if self._code is None and self._handle:
            kernel32 = ctypes.WinDLL("kernel32", use_last_error=True)
            if kernel32.WaitForSingleObject(ctypes.c_void_p(self._handle), 0) == 0:
                code = ctypes.c_ulong()
                kernel32.GetExitCodeProcess(ctypes.c_void_p(self._handle), ctypes.byref(code))
                self._code = code.value
                self.close()
        return self._code

    def close(self) -> None:
        if self._handle:
            ctypes.WinDLL("kernel32").CloseHandle(ctypes.c_void_p(self._handle))
            self._handle = 0


def launch_elevated(exe: Path, args: list[str], hwnd: int = 0) -> Process:
    """ShellExecuteEx с runas. Пока на экране окно UAC, вызов не возвращается."""
    from ctypes import wintypes

    class SHELLEXECUTEINFOW(ctypes.Structure):
        _fields_ = [
            ("cbSize", wintypes.DWORD), ("fMask", ctypes.c_ulong), ("hwnd", wintypes.HWND),
            ("lpVerb", wintypes.LPCWSTR), ("lpFile", wintypes.LPCWSTR), ("lpParameters", wintypes.LPCWSTR),
            ("lpDirectory", wintypes.LPCWSTR), ("nShow", ctypes.c_int), ("hInstApp", wintypes.HINSTANCE),
            ("lpIDList", ctypes.c_void_p), ("lpClass", wintypes.LPCWSTR), ("hkeyClass", wintypes.HKEY),
            ("dwHotKey", wintypes.DWORD), ("hIconOrMonitor", wintypes.HANDLE), ("hProcess", wintypes.HANDLE),
        ]

    SEE_MASK_NOCLOSEPROCESS, SEE_MASK_NOASYNC, SEE_MASK_FLAG_NO_UI = 0x40, 0x100, 0x400
    ERROR_CANCELLED = 1223
    info = SHELLEXECUTEINFOW(
        cbSize=ctypes.sizeof(SHELLEXECUTEINFOW),
        fMask=SEE_MASK_NOCLOSEPROCESS | SEE_MASK_NOASYNC | SEE_MASK_FLAG_NO_UI,
        hwnd=hwnd or None,
        lpVerb="runas",
        lpFile=str(exe),
        lpParameters=subprocess.list2cmdline(args),
        lpDirectory=str(exe.parent),
        nShow=0,  # SW_HIDE: у помощника консольное окно, показывать его незачем
    )
    shell32 = ctypes.WinDLL("shell32", use_last_error=True)
    if not shell32.ShellExecuteExW(ctypes.byref(info)):
        err = ctypes.get_last_error()
        if err == ERROR_CANCELLED:
            raise CaptureDeclined()
        raise ctypes.WinError(err)
    return _ElevatedProcess(info.hProcess or 0)


def parse_events(text: str) -> list[dict]:
    events = []
    for line in text.splitlines():
        try:
            event = json.loads(line)
        except ValueError:
            continue
        if isinstance(event, dict) and isinstance(event.get("event"), str):
            events.append(event)
    return events


def make_workdir() -> Path:
    """Папка для файлов обмена. Не tempfile.mkdtemp: с Python 3.13 он закрывает папку правами
    «только владелец», а владелец файлов, созданных помощником с правами администратора, - группа
    «Администраторы». Тогда Vesper без прав администратора не может их прочитать."""
    base = Path(tempfile.gettempdir())
    while True:
        path = base / f"vesper-capture-{os.getpid()}-{secrets.token_hex(4)}"
        try:
            path.mkdir()  # обычные унаследованные права TEMP: у пользователя доступ к файлам внутри
            return path
        except FileExistsError:
            continue


class CaptureRun:
    """Один запуск помощника: папка с файлами, процесс и чтение событий по мере появления.
    С watch=True помощник не выходит после результата, а пишет новый после каждого входа в мир."""

    def __init__(self, helper: Path, timeout: int = 900, disable_rsc: bool = True,
                 launcher: Launcher | None = None, workdir: Path | None = None, watch: bool = False):
        self.helper = helper
        self.timeout = timeout
        self.watch = watch
        self.disable_rsc = disable_rsc
        self.launcher = launcher or launch_elevated
        self.dir = workdir or make_workdir()
        self.status_path = self.dir / "status.jsonl"
        self.result_path = self.dir / "result.json"
        self.log_path = self.dir / "helper.log"
        self.stop_path = self.dir / "stop"
        self.events: list[dict] = []
        self._offset = 0
        self._process: Process | None = None
        self._code: int | None = None
        self.unreadable = False  # файлы помощника есть, а прочитать их не дают права

    def args(self) -> list[str]:
        args = ["--out", str(self.result_path), "--status", str(self.status_path), "--log", str(self.log_path),
                "--stop-file", str(self.stop_path), "--parent-pid", str(os.getpid())]
        args += ["--watch"] if self.watch else ["--timeout", str(self.timeout)]
        if self.disable_rsc:
            args.append("--disable-rsc")
        return args

    def start(self, hwnd: int = 0) -> None:
        """CaptureDeclined - если отказали в правах, OSError - если не удалось запустить."""
        self._process = self.launcher(self.helper, self.args(), hwnd)

    def poll(self) -> list[dict]:
        """Новые события с прошлого вызова. Недописанную последнюю строку оставляем на потом."""
        try:
            with open(self.status_path, "rb") as f:
                f.seek(self._offset)
                chunk = f.read()
        except PermissionError:
            self.unreadable = True
            return []
        except OSError:
            return []
        end = chunk.rfind(b"\n") + 1
        self._offset += end
        new = parse_events(chunk[:end].decode("utf-8", errors="replace"))
        self.events.extend(new)
        return new

    def exit_code(self) -> int | None:
        if self._code is None and self._process is not None:
            self._code = self._process.poll()
        return self._code

    def stop(self) -> None:
        try:
            self.stop_path.touch()
        except OSError:
            pass

    def result(self) -> dict | None:
        try:
            return json.loads(self.result_path.read_text(encoding="utf-8"))
        except (OSError, ValueError):
            return None

    def saw(self, name: str) -> bool:
        return any(e["event"] == name for e in self.events)

    def cleanup(self) -> None:
        """Журнал последнего запуска оставляем в cache/capture.log: его можно приложить к issue."""
        if self._process is not None:
            self._process.close()
        try:
            if self.log_path.exists():
                CACHE_DIR.mkdir(parents=True, exist_ok=True)
                shutil.copyfile(self.log_path, CACHE_DIR / "capture.log")
        except OSError:
            pass
        shutil.rmtree(self.dir, ignore_errors=True)


@dataclass
class Failure:
    title: str
    text: str
    retry_hint: bool = True


def explain(code: int, run: CaptureRun | None = None) -> Failure | None:
    """Понятное объяснение кода выхода. None - всё хорошо или пользователь сам отменил."""
    saw = run.saw if run else (lambda name: False)
    if code in (DONE, CANCELLED):
        return None
    if code == NOT_ADMIN:
        return Failure(tr("Нужны права администратора"),
                       tr("Без них Windows не даёт слушать сеть. В окне контроля учётных записей нажмите «Да»."))
    if code == CAPTURE_FAILED:
        return Failure(tr("Не запустился захват"),
                       tr("PktMon, встроенный в Windows перехватчик пакетов, не включился. Попробуйте ещё раз. "
                          "Если не поможет, приложите к issue журнал из папки cache (capture.log)."))
    if code == NO_GAME:
        return Failure(tr("Игру так и не запустили"),
                       tr("Время ожидания вышло. Нажмите «Начать» ещё раз и зайдите в игру."))
    if code == NEED_RELOGIN:
        return Failure(tr("Захват не застал запуск игры"),
                       tr("Ключ шифрования игра получает только при первом входе в мир после запуска, а захват "
                          "начался позже. Перезаход через меню Паймон тут не поможет: нажмите «Начать» ещё раз, "
                          "закройте игру целиком и запустите её снова."))
    if code == NO_TRAFFIC:
        return Failure(tr("Трафика игры не видно"),
                       tr("Игра запущена, но её пакеты до сетевой карты не доходят. Почти всегда это VPN или прокси: "
                          "выключите его или уберите из него GenshinImpact.exe и попробуйте снова."))
    if code == PACKET_LOSS:
        return Failure(tr("Windows теряет пакеты"),
                       tr("Сетевая карта склеивает пакеты (RSC), и часть данных пропала. Включите пункт "
                          "«На время импорта отключить RSC» и попробуйте снова."))
    if code == NO_DATA:
        hint = tr(" Ещё Windows теряла пакеты, это тоже могло помешать.") if saw("packet_loss") else ""
        return Failure(tr("Данные не расшифровались"),
                       tr("Вход в игру видно, а склад прочитать не вышло. Скорее всего, игра обновилась и помощнику "
                          "нужно обновление: обычно оно выходит через несколько дней после патча. Пока можно "
                          "импортировать файл GOOD вручную.") + hint)
    return Failure(tr("Помощник завершился с ошибкой"),
                   tr("Код выхода {code}. Журнал лежит в cache/capture.log.", code=code))


def helper_available() -> bool:
    return sys.platform == "win32" and find_helper() is not None
