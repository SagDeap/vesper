"""Окно «Импорт из игры»: захват через помощника vesper-capture, а запасной путь - файл GOOD
(Irminsul, Inventory Kamera…) из буфера обмена или с диска."""

from __future__ import annotations

import json
import time
from pathlib import Path

from PySide6.QtCore import QThread, QTimer, Qt, Signal
from PySide6.QtGui import QGuiApplication
from PySide6.QtWidgets import (
    QApplication, QDialog, QFileDialog, QFrame, QHBoxLayout, QScrollArea, QVBoxLayout, QWidget,
)

from .. import capture
from ..gamedata import MORA, GameData
from ..good_import import ApplyReport, GoodImport, apply_good, parse_good, plan_updates
from ..i18n import tr
from ..netcheck import RouteInfo, check_game_route
from ..storage import UserState
from .common import entry_object, level_text
from .icons import svg_icon
from .theme import ACCENT, FAINT, GREEN, MUTED, ORANGE, RED, TEXT, fmt_int, rgba, style_window
from .widgets import Toggle, button, card, clear_layout, label

IRMINSUL_URL = "https://github.com/konkers/irminsul/releases/latest"
KAMERA_URL = "https://github.com/Andrewthe13th/Inventory_Kamera"
_running_checks: set[QThread] = set()  # не даём потоку умереть вместе с закрытым окном
_leftover_runs: set[capture.CaptureRun] = set()  # захват, брошенный закрытием окна, ждёт уборки


class RouteCheck(QThread):
    done = Signal(object)

    def run(self):
        self.done.emit(check_game_route())


def _warning_frame() -> tuple[QFrame, QHBoxLayout]:
    frame = QFrame()
    frame.setStyleSheet(
        f"QFrame {{ background: {rgba(ORANGE, 0.10)}; border: 1px solid {rgba(ORANGE, 0.45)}; border-radius: 12px; }}"
        "QLabel { background: transparent; border: none; }"
    )
    lay = QHBoxLayout(frame)
    lay.setContentsMargins(14, 10, 10, 10)
    return frame, lay


def _warn(title: str, text: str) -> str:
    """Подсказка с оранжевым заголовком: «<b>Похоже, включён VPN.</b> Игра ходит…»."""
    return f"<b style='color:{ORANGE}'>{title}</b> {text}"


def _rich(text: str = "", name: str = "") -> QWidget:
    lbl = label(text, name, wrap=True)
    lbl.setTextFormat(Qt.TextFormat.RichText)
    lbl.setOpenExternalLinks(True)
    return lbl


class ImportDialog(QDialog):
    def __init__(self, parent: QWidget, gd: GameData, state: UserState, auto_import_active: bool = False):
        super().__init__(parent)
        self.gd, self.state = gd, state
        self.auto_import_active = auto_import_active  # помощник уже слушает игру, второй PktMon не запустить
        self.imported: GoodImport | None = None
        self.report: ApplyReport | None = None
        self.run: capture.CaptureRun | None = None
        self.helper = capture.find_helper() if capture.helper_available() else None
        self._started_at = 0.0
        self._route: RouteInfo | None = None
        self._got_data = False  # захват уже принёс данные: подсказки про сеть больше не нужны
        self.setWindowTitle(tr("Импорт из игры"))
        self.resize(700, 600)  # предпросмотр появится позже, тогда окно станет выше
        self.setAcceptDrops(True)

        lay = QVBoxLayout(self)
        lay.setContentsMargins(24, 22, 24, 20)
        lay.setSpacing(14)
        lay.addWidget(label(tr("Импорт из игры"), "h1"))
        lay.addWidget(label(tr("Vesper сам заберёт склад, уровни персонажей и мору, пока вы входите в игру."),
                            "muted", wrap=True))

        lay.addWidget(self._build_capture_card())

        # автопроверка: VPN и уже запущенная игра - частые причины, почему захват ничего не видит
        self.net_card, nl = _warning_frame()
        self.net_text = _rich()
        nl.addWidget(self.net_text, 1)
        self.net_retry = button(tr("Проверить снова"), "ghost", svg_icon("refresh", MUTED, 16))
        self.net_retry.clicked.connect(self._check_network)
        nl.addWidget(self.net_retry, alignment=Qt.AlignmentFlag.AlignTop)
        self.net_card.setVisible(False)
        lay.addWidget(self.net_card)

        lay.addWidget(self._build_manual_card())

        self.status = label("", "muted", wrap=True)
        self.status.setVisible(False)
        lay.addWidget(self.status)

        self.preview_card, pl = card(16, 8)
        pl.addWidget(label(tr("Что изменится"), "h2"))
        scroll = QScrollArea()
        scroll.setWidgetResizable(True)
        host = QWidget()
        host_lay = QVBoxLayout(host)  # сводка прокручивается вместе со списком: на невысоком окне её не обрежет
        host_lay.setContentsMargins(0, 0, 6, 0)
        host_lay.setSpacing(8)
        self.summary = _rich()
        host_lay.addWidget(self.summary)
        self.changes = QVBoxLayout()
        self.changes.setSpacing(4)
        host_lay.addLayout(self.changes, 1)
        scroll.setWidget(host)
        pl.addWidget(scroll, 1)
        self.replace = Toggle(tr("Заменить склад целиком (чего нет в экспорте, станет 0)"))
        self.replace.setChecked(True)
        self.update_plan = Toggle(tr("Обновить текущие уровни и таланты у целей из плана"))
        self.update_plan.setChecked(True)
        self.update_plan.toggled.connect(self._refresh_preview)
        pl.addWidget(self.replace)
        pl.addWidget(self.update_plan)
        lay.addWidget(self.preview_card, 1)
        self.preview_card.setVisible(False)
        self.spacer = QWidget()
        lay.addWidget(self.spacer, 1)

        foot = QHBoxLayout()
        foot.addStretch(1)
        cancel = button(tr("Отмена"))
        self.apply_btn = button(tr("Импортировать"), "primary", svg_icon("download", "#ffffff"))
        self.apply_btn.setEnabled(False)
        cancel.clicked.connect(self.reject)
        self.apply_btn.clicked.connect(self._apply)
        foot.addWidget(cancel)
        foot.addWidget(self.apply_btn)
        lay.addLayout(foot)

        self.timer = QTimer(self)
        self.timer.setInterval(300)
        self.timer.timeout.connect(self._tick)
        self._show_idle()

    # --- захват из игры

    def _build_capture_card(self) -> QWidget:
        frame, cl = card(16, 10)
        head = QHBoxLayout()
        self.cap_title = label(tr("Забрать данные из игры"), "h2")
        head.addWidget(self.cap_title, 1)
        self.cap_timer = label("", "faint")
        head.addWidget(self.cap_timer)
        cl.addLayout(head)
        self.cap_text = _rich()
        cl.addWidget(self.cap_text)

        self.steps_host = QWidget()
        self.steps = QVBoxLayout(self.steps_host)
        self.steps.setContentsMargins(0, 0, 0, 0)
        self.steps.setSpacing(3)
        cl.addWidget(self.steps_host)

        self.cap_hint, hl = _warning_frame()
        self.cap_hint_text = _rich()
        hl.addWidget(self.cap_hint_text, 1)
        cl.addWidget(self.cap_hint)

        self.rsc = Toggle(tr("На время импорта отключить RSC на сетевой карте"))
        self.rsc.setChecked(True)
        cl.addWidget(self.rsc)
        self.rsc_note = label(
            tr("Многие сетевые карты склеивают входящие пакеты (RSC), и тогда Windows теряет часть данных игры. "
               "После импорта настройка вернётся сама, а если игра в этот момент запущена, то после перезагрузки ПК."),
            "faint", wrap=True,
        )
        cl.addWidget(self.rsc_note)

        row = QHBoxLayout()
        self.start_btn = button(tr("Начать"), "primary", svg_icon("download", "#ffffff"))
        self.start_btn.clicked.connect(self._start_capture)
        self.stop_btn = button(tr("Остановить"))
        self.stop_btn.clicked.connect(self._stop_capture)
        row.addWidget(self.start_btn)
        row.addWidget(self.stop_btn)
        row.addStretch(1)
        cl.addLayout(row)
        return frame

    def _set_steps(self, rows: list[tuple[bool, str]]):
        clear_layout(self.steps)
        for done, text in rows:
            mark = f"<span style='color:{GREEN}'>✓</span>" if done else f"<span style='color:{FAINT}'>•</span>"
            self.steps.addWidget(_rich(f"{mark}&nbsp;&nbsp;{text}"))
        self.steps_host.setVisible(bool(rows))

    def _set_hint(self, html: str):
        self.cap_hint_text.setText(html)
        self.cap_hint.setVisible(bool(html))

    def _show_idle(self, failure: capture.Failure | None = None):
        self.stop_btn.setVisible(False)
        self.cap_timer.setText("")
        self._set_steps([])
        if self.helper is None:
            self.cap_title.setText(tr("Забрать данные из игры"))
            self.cap_text.setText(tr(
                "Помощник захвата не найден. Он входит в сборку Vesper для Windows; если вы запускаете программу "
                "из исходников, соберите его командой <b>python tools/build.py --capture-only</b> "
                "(нужен Rust). А пока можно загрузить файл GOOD ниже."
            ))
            self.start_btn.setVisible(False)
            self.rsc.setVisible(False)
            self.rsc_note.setVisible(False)
            self._set_hint("")
        else:
            self.cap_title.setText(failure.title if failure else tr("Забрать данные из игры"))
            if failure:
                self.cap_title.setStyleSheet(f"color: {RED};")
                self.cap_text.setText(failure.text)
            else:
                self.cap_title.setStyleSheet("")
                self.cap_text.setText(
                    tr("Нажмите «Начать» и разрешите доступ в окне Windows: слушать сеть можно только с правами "
                       "администратора. Потом запустите игру и войдите в мир, остальное Vesper сделает сам.")
                    + f"<br><span style='color:{MUTED}'>"
                    + tr("Захват пассивный: Vesper читает копию сетевых пакетов игры и ничего не отправляет ни игре, "
                         "ни серверу. После патчей игры импорт иногда перестаёт работать на несколько дней, пока "
                         "помощник не обновят. Тогда выручит файл GOOD ниже.")
                    + "</span>"
                )
            self.start_btn.setText(tr("Попробовать снова") if failure else tr("Начать"))
            self.start_btn.setVisible(True)
            self.rsc.setVisible(True)
            self.rsc_note.setVisible(True)
            self._set_hint(self._route_hint() if not failure else "")
        if self.helper is not None and self.auto_import_active:
            self.cap_text.setText(tr("Автоимпорт уже слушает игру: просто войдите в мир, и склад с уровнями "
                                     "обновятся сами. Ниже можно загрузить файл GOOD."))
            for w in (self.start_btn, self.rsc, self.rsc_note):
                w.setVisible(False)
            self._set_hint("")

    def _start_capture(self):
        if self.helper is None or self.run is not None:
            return
        self._clear_import()
        self._got_data = False
        self.run = capture.CaptureRun(self.helper, disable_rsc=self.rsc.isChecked())
        self.cap_title.setStyleSheet("")
        self.cap_title.setText(tr("Запрашиваю права администратора…"))
        self.cap_text.setText(tr("Подтвердите запуск помощника в окне контроля учётных записей."))
        self.start_btn.setVisible(False)
        self.rsc.setVisible(False)
        self.rsc_note.setVisible(False)
        self._set_hint("")
        QApplication.processEvents()  # пока открыт UAC, окно не перерисуется
        try:
            self.run.start(int(self.winId()))
        except capture.CaptureDeclined:
            self._finish_run()
            self._show_idle(capture.explain(capture.NOT_ADMIN))
            return
        except OSError as exc:
            self._finish_run()
            self._show_idle(capture.Failure(tr("Помощник не запустился"), str(exc)))
            return
        self._started_at = time.monotonic()
        self.stop_btn.setVisible(True)
        self.stop_btn.setEnabled(True)
        self.cap_title.setText(tr("Жду Genshin…"))
        self.timer.start()
        self._tick()

    def _stop_capture(self):
        if self.run is not None:
            self.run.stop()
            self.stop_btn.setEnabled(False)
            self.cap_title.setText(tr("Останавливаю…"))

    def _tick(self):
        run = self.run
        if run is None:
            return
        run.poll()
        elapsed = int(time.monotonic() - self._started_at)
        self.cap_timer.setText(f"{elapsed // 60}:{elapsed % 60:02d}")
        self._render_progress(run)
        code = run.exit_code()
        if code is None:
            return
        self.timer.stop()
        run.poll()
        result = run.result() if code == capture.DONE else None
        failure = capture.explain(code, run)
        unreadable = run.unreadable
        self._finish_run()
        if result is not None:
            self._show_done(result)
        elif code == capture.DONE:
            why = (tr("Vesper не смог прочитать файлы помощника во временной папке: не хватило прав.")
                   if unreadable else tr("Попробуйте ещё раз."))
            self._show_idle(capture.Failure(tr("Помощник не оставил результат"), why))
        else:
            self._show_idle(failure)

    def _render_progress(self, run: capture.CaptureRun):
        last = {e["event"]: e for e in run.events}
        game_running = run.saw("game_started") or any(e.get("game_running") for e in run.events)
        items, chars, mora = last.get("items"), last.get("characters"), last.get("mora")
        logged_in = run.saw("login") or run.saw("decrypted")
        rsc = ""
        if "rsc_disabled" in last:
            rsc = f" <span style='color:{FAINT}'>" + tr("(RSC выключен на «{adapter}»)",
                                                        adapter=last["rsc_disabled"]["adapter"]) + "</span>"
        self._set_steps([
            (run.saw("capturing"), tr("Захват запущен") + rsc),
            (game_running, tr("Игра запущена")),
            (logged_in, tr("Вход в мир")),
            (items is not None, tr("Склад: {n} предметов", n=fmt_int(items["count"])) if items else tr("Склад")),
            (chars is not None, tr("Персонажи: {n}", n=chars["count"]) if chars else tr("Персонажи")),
            (mora is not None, tr("Мора: {n}", n=fmt_int(mora["count"])) if mora else tr("Мора")),
        ])
        if not run.saw("capturing"):
            self.cap_text.setText(tr("Запускаю захват…"))
        elif not logged_in:
            self.cap_text.setText(tr("Запустите игру и войдите в мир. Vesper ждёт до 15 минут."))
        else:
            self.cap_text.setText(tr("Вход замечен, читаю данные. Обычно это занимает несколько секунд."))

        hints = []
        started_with_game = any(e.get("game_running") for e in run.events if e["event"] == "capturing")
        if run.saw("need_relogin"):
            hints.append(_warn(tr("Нужно перезапустить игру."),
                               tr("Захват не застал первый вход в мир после запуска игры, а ключ шифрования игра "
                                  "получает только при нём. Закройте игру целиком и запустите снова, Vesper подождёт.")))
        elif started_with_game and not logged_in:
            hints.append(_warn(tr("Игра уже запущена."),
                               tr("Если вы ещё не вошли в мир, просто войдите. Если уже в мире, закройте игру целиком "
                                  "и запустите снова: захват должен застать первый вход после запуска игры.")))
        if run.saw("packet_loss") and not (items and chars):
            hints.append(_warn(tr("Windows теряет пакеты."), tr("Если данные так и не появятся, повторите с "
                                                                "включённым пунктом про RSC.")))
        if self._route and self._route.through_vpn:
            hints.append(self._vpn_text(self._route))
        self._set_hint("<br><br>".join(hints))

    def _show_done(self, result: dict):
        self._set_steps([])
        self._set_hint("")
        self._got_data = True
        self.cap_title.setStyleSheet(f"color: {GREEN};")
        self.cap_title.setText(tr("Данные получены"))
        self.cap_text.setText(tr("Проверьте ниже, что изменится, и нажмите «Импортировать». Игру можно не закрывать."))
        self.cap_timer.setText("")
        self.start_btn.setText(tr("Забрать заново"))
        self.start_btn.setVisible(True)
        self.stop_btn.setVisible(False)
        self.rsc.setVisible(False)
        self.rsc_note.setVisible(False)
        self._load_text(json.dumps(result), "")

    def _finish_run(self):
        if self.run is not None:
            self.run.cleanup()
            self.run = None
        self.stop_btn.setVisible(False)

    def _abandon_run(self):
        """Окно закрывают посреди захвата: просим помощника выйти и прибираем за ним чуть позже."""
        run, self.run = self.run, None
        self.timer.stop()
        if run is None:
            return
        run.stop()
        _leftover_runs.add(run)

        def cleanup():
            if run.exit_code() is None:
                QTimer.singleShot(1000, cleanup)
                return
            run.cleanup()
            _leftover_runs.discard(run)

        QTimer.singleShot(1000, cleanup)

    def reject(self):
        self._abandon_run()
        super().reject()

    def showEvent(self, event):
        super().showEvent(event)
        style_window(self)
        if not hasattr(self, "_checked"):
            self._checked = True
            self._check_network()

    # --- проверка сети

    def _check_network(self):
        self.net_retry.setEnabled(False)
        worker = RouteCheck(QApplication.instance())
        _running_checks.add(worker)
        worker.done.connect(self._on_network)
        worker.finished.connect(lambda: _running_checks.discard(worker))
        worker.start()

    @staticmethod
    def _vpn_text(info: RouteInfo) -> str:
        return _warn(tr("Похоже, включён VPN."),
                     tr("Игра ходит в сеть через «{adapter}» ({description}), и захват может её не увидеть. "
                        "Выключите VPN или уберите из него GenshinImpact.exe.",
                        adapter=info.adapter, description=info.description))

    def _route_hint(self) -> str:
        info = self._route
        if info is None or self.helper is None:
            return ""
        hints = []
        if info.through_vpn:
            hints.append(self._vpn_text(info))
        if info.game_running:
            hints.append(_warn(tr("Игра уже запущена."),
                               tr("Если вы ещё не в мире, нажмите «Начать» и войдите. Если уже в мире, нажмите "
                                  "«Начать», закройте игру целиком и запустите снова.")))
        return "<br><br>".join(hints)

    def _on_network(self, info: RouteInfo | None):
        self.net_retry.setEnabled(True)
        self._route = info
        if self.helper is not None:
            # подсказки показываем в карточке захвата, отдельная плашка не нужна
            self.net_card.setVisible(False)
            if self.run is None and not self._got_data and not self.auto_import_active:
                self._set_hint(self._route_hint())
            return
        problems = []
        if info and info.through_vpn:
            problems.append(_warn(tr("Похоже, включён VPN."),
                                  tr("Игра ходит в сеть через «{adapter}» ({description}), и Irminsul её не увидит. "
                                     "Выключите VPN или уберите из него GenshinImpact.exe.",
                                     adapter=info.adapter, description=info.description)))
        if info and info.game_running:
            problems.append(_warn(tr("Игра уже запущена."),
                                  tr("Irminsul должен начать захват <b>до</b> входа в мир. Закройте игру, нажмите ▶ "
                                     "в Irminsul и зайдите заново.")))
        self.net_card.setVisible(bool(problems))
        self.net_text.setText("<br><br>".join(problems))

    # --- запасной путь: файл GOOD

    def _build_manual_card(self) -> QWidget:
        frame, ml = card(16, 8)
        head = QHBoxLayout()
        head.addWidget(label(tr("Или загрузить файл GOOD"), "h2"), 1)
        self.manual_toggle = button("", "ghost")
        self.manual_toggle.clicked.connect(lambda: self._set_manual_open(not self.manual_body.isVisible()))
        head.addWidget(self.manual_toggle)
        ml.addLayout(head)

        self.manual_body = QWidget()
        bl = QVBoxLayout(self.manual_body)
        bl.setContentsMargins(0, 0, 0, 0)
        bl.setSpacing(8)
        bl.addWidget(_rich(tr(
            "Если встроенный импорт не сработал (например, сразу после патча игры), подойдёт файл GOOD. "
            "Его умеет делать <a style='color:{accent}' href='{irminsul}'>Irminsul</a>: запустите его, "
            "нажмите ▶ в «Packet Capture», войдите в игру и, когда загорятся галочки, скопируйте экспорт в буфер. "
            "Или файл из <a style='color:{accent}' href='{kamera}'>Inventory Kamera</a> (она сканирует экран), "
            "Genshin Optimizer и т.п. Файл можно просто перетащить в это окно. Это сторонние программы, "
            "пользоваться ими или нет, решать вам.", accent=ACCENT, irminsul=IRMINSUL_URL, kamera=KAMERA_URL
        )))
        src = QHBoxLayout()
        paste = button(tr("Вставить из буфера"), "", svg_icon("clipboard", TEXT))
        open_file = button(tr("Открыть файл…"), "", svg_icon("file", TEXT))
        paste.clicked.connect(self._from_clipboard)
        open_file.clicked.connect(self._from_file)
        src.addWidget(paste)
        src.addWidget(open_file)
        src.addStretch(1)
        bl.addLayout(src)
        ml.addWidget(self.manual_body)
        self._set_manual_open(self.helper is None or self.auto_import_active)
        return frame

    def _set_manual_open(self, open_: bool):
        self.manual_body.setVisible(open_)
        self.manual_toggle.setText(tr("Свернуть") if open_ else tr("Показать"))

    def _from_clipboard(self):
        text = QGuiApplication.clipboard().text().strip()
        if not text:
            self._error(tr("В буфере обмена пусто. Скопируйте экспорт GOOD и попробуйте ещё раз."))
            return
        self._load_text(text, tr("буфера обмена"))

    def _from_file(self):
        path, _ = QFileDialog.getOpenFileName(self, tr("Экспорт GOOD"), str(Path.home() / "Downloads"),
                                              "JSON (*.json);;" + tr("Все файлы (*)"))
        if path:
            self._load_path(Path(path))

    def dragEnterEvent(self, event):
        if event.mimeData().hasUrls() or event.mimeData().hasText():
            event.acceptProposedAction()

    def dropEvent(self, event):
        mime = event.mimeData()
        if mime.hasUrls() and mime.urls()[0].isLocalFile():
            self._load_path(Path(mime.urls()[0].toLocalFile()))
        elif mime.hasText():
            self._load_text(mime.text(), tr("перетащенного текста"))

    def _load_path(self, path: Path):
        try:
            text = path.read_text(encoding="utf-8-sig")
        except OSError as exc:
            self._error(tr("Не получилось открыть файл: {error}", error=exc))
            return
        self._load_text(text, path.name)

    def _load_text(self, text: str, origin: str):
        try:
            self.imported = parse_good(self.gd, json.loads(text))
        except json.JSONDecodeError:
            self._error(tr("Не получилось прочитать данные из {origin}: это не JSON. Нужен экспорт в формате GOOD.",
                           origin=origin))
            return
        except ValueError as exc:
            self._error(str(exc))
            return
        self.status.setText(tr("Загружено из {origin}.", origin=origin))
        self.status.setStyleSheet(f"color: {GREEN};")
        self.status.setVisible(bool(origin))  # про захват из игры уже сказано в его карточке
        self._refresh_preview()

    def _error(self, text: str):
        self._clear_import()
        self.status.setText(text)
        self.status.setStyleSheet(f"color: {RED};")
        self.status.setVisible(True)

    def _clear_import(self):
        self.imported = None
        self.status.setVisible(False)
        self.preview_card.setVisible(False)
        self.spacer.setVisible(True)
        self.apply_btn.setEnabled(False)

    # --- предпросмотр и применение

    def _refresh_preview(self):
        imp = self.imported
        if imp is None:
            return
        self.preview_card.setVisible(True)
        self.spacer.setVisible(False)
        screen = QGuiApplication.primaryScreen().availableGeometry()
        tall = min(880, max(780, int(screen.height() * 0.9)))  # сводке и списку изменений нужно место
        if self.height() < tall:
            self.resize(self.width(), tall)
        self.apply_btn.setEnabled(True)
        skipped = len(imp.skipped_materials)
        mora = imp.materials.get(MORA)
        source = tr("игра, напрямую") if imp.source == "Vesper" else imp.source
        self.summary.setText(
            tr("Источник: <b>{source}</b>", source=source) + "<br>"
            + tr("Материалов для прокачки: <b>{n}</b>", n=len(imp.materials))
            + (f" <span style='color:{MUTED}'>" + tr("(ещё {n} к прокачке не относятся, их пропустим)", n=skipped)
               + "</span>" if skipped else "")
            + "<br>" + tr("Персонажей в экспорте: <b>{characters}</b>, оружия: <b>{weapons}</b>",
                          characters=len(imp.characters), weapons=len(imp.weapons))
            + ("<br>" + tr("Мора: <b>{n}</b>", n=fmt_int(mora)) if mora is not None else
               f"<br><span style='color:{MUTED}'>" + tr("Моры в экспорте нет, останется прежняя.") + "</span>")
            + ("<br>" + self._resin_text(imp.resin) if imp.resin else "")
        )
        clear_layout(self.changes)
        updates = plan_updates(self.gd, self.state, imp) if self.update_plan.isChecked() else []
        for upd in updates:
            e, obj = upd.entry, entry_object(self.gd, upd.entry)
            old = level_text(e.cur_level, e.cur_ascended)
            new = level_text(upd.level, upd.ascended)
            text = tr("<b>{name}</b>: ур. {old} → <span style='color:{color}'>{new}</span>", name=obj.name, old=old,
                      new=new, color=ACCENT)
            if upd.talents:
                was = "/".join(str(t[0]) for t in e.talents)
                text += tr(", таланты {old} → <span style='color:{color}'>{new}</span>", old=was,
                           new="/".join(map(str, upd.talents)), color=ACCENT)
            self.changes.addWidget(_rich(text))
        if self.update_plan.isChecked() and not updates:
            self.changes.addWidget(label(tr("В экспорте нет никого из вашего плана."), "faint"))
        self.changes.addStretch(1)

    @staticmethod
    def _resin_text(resin: dict[str, int]) -> str:
        """«Хрупкая смола: 3, мимолётная: 1» - пойдёт в запас смолы на «Сегодня»."""
        parts = []
        if "fragile_resin" in resin:
            parts.append(tr("хрупкая: <b>{n}</b>", n=resin["fragile_resin"]))
        if "transient_resin" in resin:
            parts.append(tr("мимолётная: <b>{n}</b>", n=resin["transient_resin"]))
        return tr("Смола в запас на «Сегодня» - {parts}", parts=", ".join(parts))

    def _apply(self):
        if self.imported is None:
            return
        self.report = apply_good(self.gd, self.state, self.imported, self.replace.isChecked(), self.update_plan.isChecked())
        self._abandon_run()
        self.accept()

    def summary_text(self) -> str:
        r = self.report
        if r is None:
            return ""
        lines = [tr("Загружено материалов: {n}.", n=fmt_int(r.materials))]
        if r.zeroed:
            lines.append(tr("Обнулено (их нет в экспорте): {n}.", n=r.zeroed))
        if r.plan_updated:
            lines.append(tr("Обновлено целей в плане: {n}.", n=r.plan_updated))
        if r.kept_mora:
            lines.append(tr("Моры в экспорте не было, поэтому осталась прежняя."))
        if r.resin:
            lines.append(tr("Хрупкая и мимолётная смола записаны в запас на «Сегодня»."))
        return "\n".join(lines)
