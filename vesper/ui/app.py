"""Точка входа приложения."""

from __future__ import annotations

import sys

from PySide6.QtWidgets import QApplication, QMessageBox

from .. import __version__, app_update, i18n
from ..gamedata import GameData
from ..i18n import tr
from ..paths import APP_DIR, CACHE_DIR, STATE_FILE, data_file
from ..storage import UserState, load_state, resolve_entry
from .icon_download import IconDownloadDialog
from .icons import IconStore, app_icon
from .language import apply_language, system_language
from .main_window import MainWindow
from .theme import apply_theme
from .update_dialog import UpdateDialog


def run() -> int:
    app_update.cleanup_old(sys.argv)
    app = QApplication(sys.argv)
    app.setApplicationName("Vesper")
    app.setApplicationVersion(__version__)
    app.setWindowIcon(app_icon())
    apply_theme(app, CACHE_DIR / "ui")

    try:
        state, broken = load_state(STATE_FILE), None
    except (OSError, ValueError, TypeError) as exc:
        state, broken = UserState(), exc
    if not state.language:  # первый запуск: язык из установщика, иначе язык системы
        state.language = i18n.from_args(sys.argv) or system_language()
    apply_language(state.language)

    if not data_file("released.json").exists():
        dlg = UpdateDialog(first_run=True)
        if not dlg.exec() or not data_file("released.json").exists():
            return 1
    gd = GameData.load()

    if "--download-icons" in sys.argv:  # запускает установщик, если выбрана загрузка иконок
        IconDownloadDialog(None, gd, IconStore(CACHE_DIR / "icons"), auto_close=True).exec()
        return 0

    if broken is not None:
        backup = STATE_FILE.with_suffix(".broken.json")
        STATE_FILE.replace(backup)
        QMessageBox.warning(None, tr("Сохранение повреждено"),
                            tr("Не получилось прочитать {file}:\n{error}\n\nФайл переименован в {backup}, "
                               "план начнётся с чистого листа.", file=STATE_FILE.name, error=broken, backup=backup.name))
    state.plan[:] = [e for e in state.plan if resolve_entry(gd, e)]

    icons = IconStore(CACHE_DIR / "icons")
    window = MainWindow(gd, state, STATE_FILE, icons, APP_DIR)
    window.show()
    return app.exec()
