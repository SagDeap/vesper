"""Главное окно: боковая навигация, страницы, пересчёт, автосохранение и обновление базы."""

from __future__ import annotations

import copy
import json
from collections import Counter
from datetime import datetime, timezone
from pathlib import Path

from PySide6.QtCore import QLocale, QSize, Qt, QThread, QTimer, QUrl, Signal
from PySide6.QtGui import QAction, QActionGroup, QDesktopServices, QKeySequence, QShortcut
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

from .. import __version__, app_update, auto_import, capture, i18n, readiness, timeline, updater
from ..allocate import allocate
from ..auto_import import LIVE, STARTING, Update, WatchStatus
from ..gamedata import GameData
from ..good_import import apply_good, parse_good
from ..i18n import N_, tr
from ..plan_news import news_text, plan_news
from ..storage import UserState, requirements_for, resolve_entry, save_state
from .icons import IconStore, svg_icon, svg_pixmap
from .app_update_dialog import AppUpdateDialog, UpdateChecker
from .auto_import import AutoImportPanel, Toast
from .icon_download import IconDownloadDialog
from .import_dialog import ImportDialog
from .inventory_tab import InventoryTab
from .language import apply_language
from .onboarding import ADD, IMPORT, OnboardingDialog
from .plan_tab import PlanTab
from .result_tab import ResultTab
from .timeline_tab import TimelineTab, stop_workers
from .today_tab import TodayTab
from .theme import ACCENT, FAINT, GREEN, MUTED, TEXT, style_window
from .update_dialog import UpdateDialog
from .widgets import Toggle, button, label

NAV = ((N_("План"), "plan"), (N_("Склад"), "box"), (N_("Распределение"), "pie"), (N_("Сегодня"), "calendar"),
       (N_("События"), "megaphone"))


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
        helper = capture.find_helper() if capture.helper_available() else None
        self.auto_import = auto_import.AutoImport(helper)
        self._auto_result: Update | None = None  # пришёл, пока был открыт диалог
        self._auto_timer = QTimer(self, interval=1000)
        self._auto_timer.timeout.connect(self._poll_auto_import)
        self.toast = Toast(self)

        self._recalc_timer = QTimer(self, singleShot=True, interval=120)
        self._recalc_timer.timeout.connect(self.recalc)
        self._save_timer = QTimer(self, singleShot=True, interval=700)
        self._save_timer.timeout.connect(self.save)

        for i in range(len(NAV)):
            QShortcut(QKeySequence(f"Ctrl+{i + 1}"), self, lambda i=i: self._go(i))
        self.stack: QStackedWidget | None = None
        self._build_ui()

    def _build_ui(self):
        """Боковая панель и страницы. При смене языка строятся заново, открытая страница остаётся."""
        page = max(self.stack.currentIndex(), 0) if self.stack is not None else 0
        central = QWidget()
        root = QHBoxLayout(central)
        root.setContentsMargins(0, 0, 0, 0)
        root.setSpacing(0)
        root.addWidget(self._build_sidebar())
        self.stack = QStackedWidget()
        root.addWidget(self.stack, 1)
        self.setCentralWidget(central)
        self._build_pages()
        self._go(page)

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
        names.addWidget(label(tr("планировщик прокачки"), "faint"))
        brand.addLayout(names, 1)
        lay.addLayout(brand)
        lay.addSpacing(22)

        self.nav = QButtonGroup(self)
        self.nav.setExclusive(True)
        for i, (text, icon) in enumerate(NAV):
            b = button(f"  {tr(text)}", "nav", svg_icon(icon, MUTED, 18))
            b.setIconSize(QSize(18, 18))
            b.setCheckable(True)
            b.setToolTip(f"Ctrl+{i + 1}")
            self.nav.addButton(b, i)
            lay.addWidget(b)
        self.nav.button(0).setChecked(True)
        self.nav.idClicked.connect(self._go)
        lay.addStretch(1)

        self.allow_craft = Toggle(tr("Алхимия 3 → 1"))
        self.allow_craft.setChecked(self.state.allow_craft)
        self.allow_craft.setToolTip(tr("Если старших материалов не хватает, крафтить их из младших"))
        self.allow_craft.toggled.connect(self._on_craft_toggled)
        lay.addWidget(self.allow_craft)
        lay.addSpacing(8)
        self.auto_panel = AutoImportPanel(self.state.auto_import, self.auto_import.helper is not None)
        self.auto_panel.toggled.connect(self._on_auto_import_toggled)
        self.auto_panel.retry.connect(self._start_auto_import)
        lay.addWidget(self.auto_panel)
        lay.addSpacing(10)

        update = button(tr("Обновить базу"), "", svg_icon("refresh", TEXT, 16))
        update.clicked.connect(self.open_update)
        lay.addWidget(update)
        more = button(tr("Ещё"), "ghost", svg_icon("more", MUTED, 16))
        menu = QMenu(more)
        for text, slot in (
            (N_("Импорт склада из игры…"), self.open_import),
            (None, None),
            (N_("Экспорт плана и склада…"), self._export),
            (N_("Импорт плана и склада…"), self._import),
            (None, None),
            (N_("Скачать все иконки…"), lambda: IconDownloadDialog(self, self.gd, self.icons).exec()),
            (N_("Открыть папку с данными"), lambda: QDesktopServices.openUrl(QUrl.fromLocalFile(str(self.app_dir)))),
            (None, None),
            (N_("Язык"), None),
            (N_("Как пользоваться"), self.show_onboarding),
            (N_("Проверить обновления"), lambda: self.check_app_update(manual=True)),
            (N_("О программе"), self._about),
        ):
            if text is None:
                menu.addSeparator()
            elif slot is None:
                menu.addMenu(self._language_menu(menu, tr(text)))
            else:
                act = QAction(tr(text), menu)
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

    def _language_menu(self, parent: QMenu, title: str) -> QMenu:
        """Языки подписаны самоназваниями: вернуться к своему можно, даже не понимая текущий."""
        menu = QMenu(title, parent)
        group = QActionGroup(menu)
        for code, name in i18n.LANGUAGES.items():
            act = QAction(name, menu, checkable=True, checked=code == i18n.language())
            # меню, из которого выбрали язык, само перестраивается: переключаем после выхода из обработчика
            act.triggered.connect(lambda _=False, code=code: QTimer.singleShot(0, lambda: self.set_language(code)))
            group.addAction(act)
            menu.addAction(act)
        return menu

    def _update_version_label(self):
        meta, beta = self.gd.meta, self.gd.beta_meta
        text = tr("Релиз {game} · genshin-db {db}", game=meta.get("game_version", "?"), db=meta.get("genshin_db", "?"))
        if beta:
            text += "<br>" + tr("<span style='color:{color}'>Бета {version} · новых: {count}</span>", color=ACCENT,
                                version=beta.get("version", "?"), count=self.gd.beta_count)
        else:
            text += "<br>" + tr("Бета не загружена")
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
        self.timeline = TimelineTab(self.gd, self.state, self.icons)
        for page in (self.plan, self.inventory, self.result, self.today, self.timeline):
            self.stack.addWidget(page)
        self.plan.changed.connect(self._on_changed)
        self.inventory.changed.connect(self._on_changed)
        self.today.changed.connect(self._on_changed)
        self.timeline.changed.connect(self._on_changed)
        self.timeline.add_requested.connect(self.add_to_plan)
        self.timeline.feed_updated.connect(self._recalc_timer.start)  # новые даты молитв для «успеваете ли»
        self.today.new_day.connect(self._recalc_timer.start)
        self.inventory.import_requested.connect(self.open_import)
        self._render_auto_import()  # и панель, и новый «Склад» должны знать, живой ли склад
        self._go(max(current, 0))
        self._update_version_label()
        self.recalc()

    def add_to_plan(self, kind: str, key: str):
        """«В план» с других экранов: цель в конец плана, плашка о том, где её настроить."""
        obj = (self.gd.characters if kind == "character" else self.gd.weapons).get(key)
        if obj is None or not self.plan.add(kind, key):
            return
        self.toast.show_message(tr("Добавлено в план:"),
                                tr("{name}. Цель в конце списка, поменять её можно на экране «План».", name=obj.name))

    def reload_data(self):
        try:
            gd = GameData.load()
        except (OSError, ValueError) as exc:
            QMessageBox.warning(self, tr("База"), tr("Не удалось загрузить обновлённые данные:\n{error}", error=exc))
            return
        self.gd = gd
        self.state.plan[:] = [e for e in self.state.plan if resolve_entry(gd, e)]
        self._build_pages()
        self.save()

    # --- язык

    def set_language(self, lang: str):
        """Переключает язык сразу: база перечитывается с названиями на новом языке, окно строится заново."""
        if lang == i18n.language():
            return
        apply_language(lang)
        self.setLocale(QLocale())  # разряды в полях ввода - по правилам нового языка
        self.state.language = lang
        try:
            self.gd = GameData.load()
        except (OSError, ValueError):
            pass  # тексты всё равно переключатся, названия - со следующим запуском
        self._build_ui()
        self.save()

    def open_import(self):
        dlg = ImportDialog(self, self.gd, self.state, auto_import_active=self.auto_import.active)
        if dlg.exec():
            self.plan.rebuild()
            self.inventory.reload_values()
            self.today.reload_resin()
            self._on_changed()
            QMessageBox.information(self, tr("Импорт"), dlg.summary_text())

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
            if self.state.auto_import and self.auto_import.helper is not None:
                QTimer.singleShot(800, self._start_auto_import)  # UAC - когда окно уже на экране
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

        def switch(lang: str):
            self.set_language(lang)
            dlg.retranslate(self.gd)

        dlg.language_changed.connect(switch)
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
                self, tr("Обновления"), tr("У вас последняя версия: Vesper {version}.", version=__version__)))
            checker.failed.connect(lambda error: QMessageBox.warning(
                self, tr("Обновления"), tr("Не получилось проверить обновления:\n{error}", error=error)))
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
            QMessageBox.warning(self, tr("Обновление"),
                                tr("Не получилось запустить {name}:\n{error}", name=dlg.ready.name, error=exc))
            return
        self.close()

    # --- автоимпорт из игры

    def _on_auto_import_toggled(self, on: bool):
        self.state.auto_import = on
        self._on_changed()
        if on:
            self._start_auto_import()
        else:
            self.auto_import.stop()
            self._render_auto_import()

    def _start_auto_import(self):
        if not self.state.auto_import or self.auto_import.running:
            return
        self.auto_panel.show_status(WatchStatus(STARTING, tr("запрашиваю права…")), None)
        QApplication.processEvents()  # пока открыт UAC, окно не перерисуется
        self.auto_import.start(int(self.winId()))
        self._auto_timer.start()
        self._render_auto_import()

    def _poll_auto_import(self):
        update = self.auto_import.poll(int(self.winId()))
        if update is not None:
            if self._auto_result is not None:  # под диалогом пришло несколько: в файле уже последний
                update = Update(update.data, self._auto_result.live and update.live)
            self._auto_result = update
        if self._auto_result is not None and QApplication.activeModalWidget() is None:
            update, self._auto_result = self._auto_result, None  # под открытым диалогом не трогаем
            self._apply_auto_import(update)
        self._render_auto_import()
        if self.auto_import.idle and self._auto_result is None:
            self._auto_timer.stop()

    def _apply_auto_import(self, update: Update):
        """Как ручной импорт с настройками по умолчанию: склад целиком, уровни и таланты целей плана.
        После входа в мир плашка - сводка изменений, после живой пачки - только новости по делу (plan_news).
        Пачки приходят часто, поэтому перестраиваем только то, что поменялось."""
        try:
            imp = parse_good(self.gd, update.data)
        except ValueError:
            return
        before = copy.deepcopy(self.state)
        apply_good(self.gd, self.state, imp)
        resin_changed = auto_import.resin_counts(before) != auto_import.resin_counts(self.state)
        plan_changed = auto_import.plan_signature(before) != auto_import.plan_signature(self.state)
        if before.inventory == self.state.inventory and not resin_changed and not plan_changed:
            return
        if plan_changed:
            self.plan.rebuild()
        self.inventory.reload_values()
        if resin_changed:
            self.today.reload_resin()
        self._on_changed()
        if update.live:
            title, text = tr("По плану:"), news_text(plan_news(self.gd, before, self.state))
        else:
            title = tr("Обновлено из игры:")
            text = auto_import.summarize(self.gd, before.inventory, auto_import.plan_progress(before), self.state,
                                         auto_import.resin_counts(before))
        if text:
            self.toast.show_message(title, text)

    def _render_auto_import(self):
        status = self.auto_import.status()
        self.auto_panel.show_status(status, self.auto_import.updated_at)
        self.inventory.set_live(status.kind == LIVE)

    # --- тихое обновление беты при запуске

    def _auto_update_beta(self):
        if not updater.beta_is_stale() or (self._beta_worker and self._beta_worker.isRunning()):
            return
        self.version_label.setText(self.version_label.text() + "<br>" + tr("проверяю бету…"))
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
        self.save_label.setText(tr("Сохранение…"))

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
        # даты молитв - из того, что уже скачала вкладка «События»: сеть ради значков не трогаем
        feed = timeline.cached_feed(self.timeline.folder, i18n.language(), self.state.server)
        ready = readiness.compute(self.gd, self.state, feed, datetime.now(timezone.utc))
        self.plan.set_result(result, ready)
        self.inventory.set_plan_needs(dict(needs), dict(exp_needs))
        self.result.show_result(result)
        self.today.set_result(result, ready)
        self.timeline.plan_changed()

    # --- сохранение

    def save(self):
        try:
            save_state(self.state, self.state_path)
            self.save_label.setText(f"<span style='color:{GREEN}'>●</span> " + tr("Сохранено"))
        except OSError as exc:
            self.save_label.setText(tr("Не удалось сохранить: {error}", error=exc))

    def closeEvent(self, event):
        self._save_timer.stop()
        self.save()
        if not self.auto_import.idle:
            self.hide()  # помощник выходит пару секунд (возвращает RSC), окно ждать не должно
            self.auto_import.shutdown()
        if self._beta_worker and self._beta_worker.isRunning():
            self._beta_worker.wait(5000)
        stop_workers()
        super().closeEvent(event)

    def _export(self):
        path, _ = QFileDialog.getSaveFileName(self, tr("Экспорт"), str(self.app_dir / "genshin_plan.json"), "JSON (*.json)")
        if path:
            save_state(self.state, Path(path))

    def _import(self):
        path, _ = QFileDialog.getOpenFileName(self, tr("Импорт"), str(self.app_dir), "JSON (*.json)")
        if not path:
            return
        if QMessageBox.question(self, tr("Импорт"), tr("Заменить текущий план и склад данными из файла?")) \
                != QMessageBox.StandardButton.Yes:
            return
        try:
            loaded = UserState.from_json(json.loads(Path(path).read_text(encoding="utf-8")))
        except (OSError, ValueError, TypeError) as exc:
            QMessageBox.warning(self, tr("Импорт"), tr("Не удалось прочитать файл:\n{error}", error=exc))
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
        text = tr("<b>Vesper {version}</b>, планировщик прокачки для Genshin Impact.", version=__version__) + "<br><br>"
        text += tr("Данные игры {game}: <a href='https://github.com/theBowja/genshin-db'>genshin-db</a> {db}, "
                   "обновлены {built}.", game=meta.get("game_version", "?"), db=meta.get("genshin_db", "?"),
                   built=meta.get("built", "?")) + "<br>"
        if beta:
            text += tr("Бета {version}: nanoka.cc, обновлена {built}.", version=beta.get("version"),
                       built=beta.get("built")) + "<br>"
        text += tr("Иконки берутся с gi.yatta.moe, enka.network и nanoka.cc и хранятся в папке cache.") + "<br><br>"
        text += f"<span style='color:{FAINT}'>" + tr("Бета взята из утечек и к релизу может поменяться. "
                                                      "Проект не связан с HoYoverse.") + "</span>"
        QMessageBox.about(self, tr("О программе"), text)
