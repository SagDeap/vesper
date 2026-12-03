"""Главное окно: боковая навигация, страницы, пересчёт, автосохранение и обновление базы."""

from __future__ import annotations

import json
from collections import Counter
from pathlib import Path

from PySide6.QtCore import QSize, Qt, QThread, QTimer, QUrl, Signal
from PySide6.QtGui import QAction, QDesktopServices, QKeySequence, QShortcut
from PySide6.QtWidgets import (
    QApplication,
    QButtonGroup,
    QFileDialog,
    QFrame,
    QHBoxLayout,
    QLabel,
    QMainWindow,
    QMenu,
    QMessageBox,
    QStackedWidget,
    QVBoxLayout,
    QWidget,
)

from .. import __version__, app_update, updater
from ..allocate import allocate
from ..gamedata import GameData
from ..storage import UserState, requirements_for, resolve_entry, save_state
from .icons import IconStore, svg_icon, svg_pixmap
from .app_update_dialog import AppUpdateDialog, UpdateChecker
from .icon_download import IconDownloadDialog
from .import_dialog import ImportDialog
from .inventory_tab import InventoryTab
from .onboarding import ADD, IMPORT, OnboardingDialog
from .plan_tab import PlanTab
from .result_tab import ResultTab
from .today_tab import TodayTab
from .theme import ACCENT, FAINT, GREEN, MUTED, TEXT, style_window
from .update_dialog import UpdateDialog
from .widgets import Toggle, button, label

NAV = (("План", "plan"), ("Склад", "box"), ("Распределение", "pie"), ("Сегодня", "calendar"))


class BetaWorker(QThread):
    """Фоновое обновление беты; done(True), если файл обновлён."""

    done = Signal(bool)

    def run(self):
        try:
            updater.update_beta(lambda *_: None)
        except Exception:
            self.done.emit(False)
        else:
            self.done.emit(True)


class MainWindow(QMainWindow):
    def __init__(self, gd: GameData, state: UserState, state_path: Path, icons: IconStore, app_dir: Path):
        super().__init__()
        self.gd, self.state, self.state_path, self.icons, self.app_dir = gd, state, state_path, icons, app_dir
        self.setWindowTitle("Vesper")
        self.resize(1440, 900)
        self.setMinimumSize(1100, 680)
        self._styled = False
        self._beta_worker: BetaWorker | None = None
        self._update_checker: UpdateChecker | None = None

        central = QWidget()
        root = QHBoxLayout(central)
        root.setContentsMargins(0, 0, 0, 0)
        root.setSpacing(0)
        root.addWidget(self._build_sidebar())
        self.stack = QStackedWidget()
        root.addWidget(self.stack, 1)
        self.setCentralWidget(central)

        self._recalc_timer = QTimer(self, singleShot=True, interval=120)
        self._recalc_timer.timeout.connect(self.recalc)
        self._save_timer = QTimer(self, singleShot=True, interval=700)
        self._save_timer.timeout.connect(self.save)

        for i in range(len(NAV)):
            QShortcut(QKeySequence(f"Ctrl+{i + 1}"), self, lambda i=i: self._go(i))
        self._build_pages()

    # --- боковая панель

    def _build_sidebar(self) -> QFrame:
        side = QFrame()
        side.setObjectName("sidebar")
        side.setFixedWidth(240)
        lay = QVBoxLayout(side)
        lay.setContentsMargins(16, 20, 16, 16)
        lay.setSpacing(6)

        brand = QHBoxLayout()
        brand.setSpacing(10)
        logo = QLabel()
        logo.setFixedSize(36, 36)
        logo.setAlignment(Qt.AlignmentFlag.AlignCenter)
        logo.setStyleSheet(
            f"background: qlineargradient(x1:0, y1:0, x2:1, y2:1, stop:0 {ACCENT}, stop:1 #6a8dff); border-radius: 10px;"
        )
        logo.setPixmap(svg_pixmap("sparkle", "#ffffff", 20))
        brand.addWidget(logo)
        names = QVBoxLayout()
        names.setSpacing(0)
        names.addWidget(label("Vesper", "appTitle"))
        names.addWidget(label("планировщик прокачки", "faint"))
        brand.addLayout(names, 1)
        lay.addLayout(brand)
        lay.addSpacing(22)

        self.nav = QButtonGroup(self)
        self.nav.setExclusive(True)
        for i, (text, icon) in enumerate(NAV):
            b = button(f"  {text}", "nav", svg_icon(icon, MUTED, 18))
            b.setIconSize(QSize(18, 18))
            b.setCheckable(True)
            b.setToolTip(f"Ctrl+{i + 1}")
            self.nav.addButton(b, i)
            lay.addWidget(b)
        self.nav.button(0).setChecked(True)
        self.nav.idClicked.connect(self._go)
        lay.addStretch(1)

        self.allow_craft = Toggle("Алхимия 3 → 1")
        self.allow_craft.setChecked(self.state.allow_craft)
        self.allow_craft.setToolTip("Если старших материалов не хватает, крафтить их из младших")
        self.allow_craft.toggled.connect(self._on_craft_toggled)
        lay.addWidget(self.allow_craft)
        lay.addSpacing(10)

        update = button("Обновить базу", "", svg_icon("refresh", TEXT, 16))
        update.clicked.connect(self.open_update)
        lay.addWidget(update)
        more = button("Ещё", "ghost", svg_icon("more", MUTED, 16))
        menu = QMenu(more)
        for text, slot in (
            ("Импорт склада из игры…", self.open_import),
            (None, None),
            ("Экспорт плана и склада…", self._export),
            ("Импорт плана и склада…", self._import),
            (None, None),
            ("Скачать все иконки…", lambda: IconDownloadDialog(self, self.gd, self.icons).exec()),
            ("Открыть папку с данными", lambda: QDesktopServices.openUrl(QUrl.fromLocalFile(str(self.app_dir)))),
            (None, None),
            ("Как пользоваться", self.show_onboarding),
            ("Проверить обновления", lambda: self.check_app_update(manual=True)),
            ("О программе", self._about),
        ):
            if text is None:
                menu.addSeparator()
                continue
            act = QAction(text, menu)
            act.triggered.connect(slot)
            menu.addAction(act)
        more.setMenu(menu)
        more.setStyleSheet("QPushButton::menu-indicator { width: 0; }")
        lay.addWidget(more)
        lay.addSpacing(8)

        self.version_label = label("", "faint", wrap=True)
        lay.addWidget(self.version_label)
        self.save_label = label("", "faint")
        lay.addWidget(self.save_label)
        return side

    def _update_version_label(self):
        meta, beta = self.gd.meta, self.gd.beta_meta
        text = f"Релиз {meta.get('game_version', '?')} · genshin-db {meta.get('genshin_db', '?')}"
        if beta:
            text += f"<br><span style='color:{ACCENT}'>Бета {beta.get('version', '?')} · новых: {self.gd.beta_count}</span>"
        else:
            text += "<br>Бета не загружена"
        self.version_label.setText(text)

    def _go(self, idx: int):
        self.stack.setCurrentIndex(idx)
        self.nav.button(idx).setChecked(True)
        for i, (_, icon) in enumerate(NAV):
            self.nav.button(i).setIcon(svg_icon(icon, TEXT if i == idx else MUTED, 18))

    # --- страницы

    def _build_pages(self):
        current = self.stack.currentIndex()
        while self.stack.count():
            w = self.stack.widget(0)
            self.stack.removeWidget(w)
            w.deleteLater()
        self.plan = PlanTab(self.gd, self.state, self.icons)
        self.inventory = InventoryTab(self.gd, self.state, self.icons)
        self.result = ResultTab(self.gd, self.state, self.icons)
        self.today = TodayTab(self.gd, self.state, self.icons)
        for page in (self.plan, self.inventory, self.result, self.today):
            self.stack.addWidget(page)
        self.plan.changed.connect(self._on_changed)
        self.inventory.changed.connect(self._on_changed)
        self.today.changed.connect(self._on_changed)
        self.inventory.import_requested.connect(self.open_import)
        self._go(max(current, 0))
        self._update_version_label()
        self.recalc()

    def reload_data(self):
        try:
            gd = GameData.load()
        except (OSError, ValueError) as exc:
            QMessageBox.warning(self, "База", f"Не удалось загрузить обновлённые данные:\n{exc}")
            return
        self.gd = gd
        self.state.plan[:] = [e for e in self.state.plan if resolve_entry(gd, e)]
        self._build_pages()
        self.save()

    def open_import(self):
        dlg = ImportDialog(self, self.gd, self.state)
        if dlg.exec():
            self.plan.rebuild()
            self.inventory.reload_values()
            self._on_changed()
            QMessageBox.information(self, "Импорт", dlg.summary_text())

    def open_update(self, first_run: bool = False):
        dlg = UpdateDialog(self, first_run)
        dlg.updated.connect(self.reload_data)
        dlg.exec()

    def showEvent(self, event):
        super().showEvent(event)
        if not self._styled:
            self._styled = True
            style_window(self)
            QTimer.singleShot(1500, self._auto_update_beta)
            if not self.state.onboarded:
                QTimer.singleShot(250, self._first_run)
            if app_update.install_kind() or app_update.LATEST_URL != app_update.DEFAULT_URL:
                QTimer.singleShot(4000, self.check_app_update)  # из исходников не дёргаем GitHub на каждом запуске

    # --- знакомство

    def _first_run(self):
        if self.state.plan or self.state.inventory:  # обновились со старой версии и уже знают, что к чему
            self.state.onboarded = True
            self.save()
            return
        self.show_onboarding()

    def show_onboarding(self):
        dlg = OnboardingDialog(self, self.gd, self.icons, self.state.allow_craft)
        dlg.exec()
        self.state.onboarded = True
        self.allow_craft.setChecked(dlg.allow_craft)
        self._on_changed()
        if dlg.choice == IMPORT:
            self._go(1)
            self.open_import()
        elif dlg.choice == ADD:
            self._go(0)
            self.plan.add_character()

    # --- новая версия программы

    def check_app_update(self, manual: bool = False):
        if self._update_checker is not None:
            return
        self._update_checker = checker = UpdateChecker(self)
        checker.found.connect(lambda release: self._on_app_update(release, manual))
        if manual:
            checker.latest.connect(lambda: QMessageBox.information(
                self, "Обновления", f"У вас последняя версия: Vesper {__version__}."))
            checker.failed.connect(lambda error: QMessageBox.warning(
                self, "Обновления", f"Не получилось проверить обновления:\n{error}"))
        for signal in (checker.found, checker.latest, checker.failed):
            signal.connect(self._forget_checker)
        checker.check()

    def _forget_checker(self, *_):
        if self._update_checker is not None:
            self._update_checker.deleteLater()
            self._update_checker = None

    def _on_app_update(self, release, manual: bool):
        if not manual and release.tag == self.state.skip_version:
            return
        if QApplication.activeModalWidget() is not None:  # не перебиваем знакомство или импорт
            QTimer.singleShot(5000, lambda: self._on_app_update(release, manual))
            return
        kind = app_update.install_kind()
        dlg = AppUpdateDialog(self, release, kind)
        dlg.exec()
        if dlg.skipped:
            self.state.skip_version = release.tag
            self._on_changed()
        if dlg.ready is None:
            return
        self.save()
        try:
            app_update.launch(kind, dlg.ready)
        except OSError as exc:
            QMessageBox.warning(self, "Обновление", f"Не получилось запустить {dlg.ready.name}:\n{exc}")
            return
        self.close()

    # --- тихое обновление беты при запуске

    def _auto_update_beta(self):
        if not updater.beta_is_stale() or (self._beta_worker and self._beta_worker.isRunning()):
            return
        self.version_label.setText(self.version_label.text() + "<br>проверяю бету…")
        self._beta_worker = BetaWorker(self)
        self._beta_worker.done.connect(self._on_auto_beta)
        self._beta_worker.start()

    def _on_auto_beta(self, ok: bool):
        if not ok:  # нет сети и т.п. - попробуем при следующем запуске
            self._update_version_label()
            return
        if QApplication.activeModalWidget() is not None:  # не перестраиваем экраны под открытым диалогом
            QTimer.singleShot(3000, lambda: self._on_auto_beta(True))
            return
        old = {c.id for c in self.gd.characters.values() if c.beta} | {w.id for w in self.gd.weapons.values() if w.beta}
        try:
            fresh = GameData.load()
        except (OSError, ValueError):
            self._update_version_label()
            return
        new = {c.id for c in fresh.characters.values() if c.beta} | {w.id for w in fresh.weapons.values() if w.beta}
        if new != old or fresh.beta_meta.get("version") != self.gd.beta_meta.get("version"):
            self.reload_data()
        else:
            self._update_version_label()

    # --- пересчёт

    def _on_changed(self):
        self._recalc_timer.start()
        self._save_timer.start()
        self.save_label.setText("Сохранение…")

    def _on_craft_toggled(self, checked: bool):
        self.state.allow_craft = checked
        self._on_changed()

    def recalc(self):
        entries = [e for e in self.state.plan if e.enabled]
        reqs = [(e.uid, requirements_for(self.gd, e)) for e in entries]
        result = allocate(self.gd, self.state.inventory, reqs, self.state.allow_craft)
        needs: Counter = Counter()
        exp_needs: Counter = Counter()
        for _, req in reqs:
            needs.update(req.materials)
            exp_needs[req.exp_kind] += req.exp
        self.plan.set_result(result)
        self.inventory.set_plan_needs(dict(needs), dict(exp_needs))
        self.result.show_result(result)
        self.today.set_result(result)

    # --- сохранение

    def save(self):
        try:
            save_state(self.state, self.state_path)
            self.save_label.setText(f"<span style='color:{GREEN}'>●</span> Сохранено")
        except OSError as exc:
            self.save_label.setText(f"Не удалось сохранить: {exc}")

    def closeEvent(self, event):
        self._save_timer.stop()
        self.save()
        if self._beta_worker and self._beta_worker.isRunning():
            self._beta_worker.wait(5000)
        super().closeEvent(event)

    def _export(self):
        path, _ = QFileDialog.getSaveFileName(self, "Экспорт", str(self.app_dir / "genshin_plan.json"), "JSON (*.json)")
        if path:
            save_state(self.state, Path(path))

    def _import(self):
        path, _ = QFileDialog.getOpenFileName(self, "Импорт", str(self.app_dir), "JSON (*.json)")
        if not path:
            return
        if QMessageBox.question(self, "Импорт", "Заменить текущий план и склад данными из файла?") \
                != QMessageBox.StandardButton.Yes:
            return
        try:
            loaded = UserState.from_json(json.loads(Path(path).read_text(encoding="utf-8")))
        except (OSError, ValueError, TypeError) as exc:
            QMessageBox.warning(self, "Импорт", f"Не удалось прочитать файл:\n{exc}")
            return
        self.state.inventory.clear()
        self.state.inventory.update(loaded.inventory)
        self.state.plan[:] = [e for e in loaded.plan if resolve_entry(self.gd, e)]
        self.state.allow_craft = loaded.allow_craft
        self.allow_craft.setChecked(loaded.allow_craft)
        self._build_pages()
        self._on_changed()

    def _about(self):
        meta, beta = self.gd.meta, self.gd.beta_meta
        QMessageBox.about(
            self,
            "О программе",
            f"<b>Vesper {__version__}</b>, планировщик прокачки для Genshin Impact.<br><br>"
            f"Данные игры {meta.get('game_version', '?')}: <a href='https://github.com/theBowja/genshin-db'>genshin-db</a> "
            f"{meta.get('genshin_db', '?')}, обновлены {meta.get('built', '?')}.<br>"
            + (f"Бета {beta.get('version')}: nanoka.cc, обновлена {beta.get('built')}.<br>" if beta else "")
            + "Иконки берутся с gi.yatta.moe, enka.network и nanoka.cc и хранятся в папке cache.<br><br>"
            f"<span style='color:{FAINT}'>Бета взята из утечек и к релизу может поменяться. "
            "Проект не связан с HoYoverse.</span>",
        )
