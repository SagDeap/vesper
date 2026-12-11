"""Главное окно без экрана: собирается целиком, а заново построенный «Склад» знает, что склад живой.
Окно не показываем: UAC, сеть и проверка обновлений начинаются только при показе. Без PySide6 тест пропускается."""

import os
import tempfile
import unittest
from pathlib import Path

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
if Path("C:/Windows/Fonts").is_dir():
    os.environ.setdefault("QT_QPA_FONTDIR", "C:/Windows/Fonts")

try:
    from PySide6.QtCore import QEvent
    from PySide6.QtWidgets import QApplication
except ImportError:
    QApplication = None


@unittest.skipIf(QApplication is None, "нет PySide6")
class MainWindowTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        from vesper.gamedata import GameData

        cls.app = QApplication.instance() or QApplication([])
        cls.gd = GameData.load()

    def window(self, state):
        from vesper.ui.icons import IconStore
        from vesper.ui.main_window import MainWindow

        tmp = Path(tempfile.mkdtemp())
        win = MainWindow(self.gd, state, tmp / "user_data.json", IconStore(tmp / "icons"), tmp)
        self.addCleanup(self.app.sendPostedEvents, None, QEvent.Type.DeferredDelete)
        self.addCleanup(win.deleteLater)
        return win

    def test_builds_with_auto_import_on(self):
        from vesper.storage import UserState

        win = self.window(UserState(auto_import=True))
        self.assertFalse(win.inventory.live_note.isVisibleTo(win.inventory))

    def test_rebuilt_inventory_knows_the_store_is_live(self):
        from vesper.auto_import import LIVE, WatchStatus
        from vesper.storage import UserState

        win = self.window(UserState())
        win.auto_import.status = lambda: WatchStatus(LIVE, "склад живой")
        win.reload_data()  # «Обновить базу» строит страницы заново
        self.assertTrue(win.inventory.live_note.isVisibleTo(win.inventory))


if __name__ == "__main__":
    unittest.main()
