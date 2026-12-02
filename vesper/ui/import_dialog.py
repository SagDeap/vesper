"""Окно «Импорт из игры»: GOOD-экспорт из буфера обмена или файла (Irminsul, Inventory Kamera…)."""

from __future__ import annotations

import json
from pathlib import Path

from PySide6.QtCore import QThread, Qt, Signal
from PySide6.QtGui import QGuiApplication
from PySide6.QtWidgets import QApplication, QDialog, QFileDialog, QFrame, QHBoxLayout, QScrollArea, QVBoxLayout, QWidget

from ..gamedata import GameData
from ..good_import import ApplyReport, GoodImport, apply_good, parse_good, plan_updates
from ..netcheck import RouteInfo, check_game_route
from ..storage import UserState
from .common import entry_object, level_text
from .icons import svg_icon
from .theme import ACCENT, GREEN, MUTED, ORANGE, RED, TEXT, fmt_int, rgba, style_window
from .widgets import Toggle, button, card, clear_layout, label

IRMINSUL_URL = "https://github.com/konkers/irminsul/releases/latest"
KAMERA_URL = "https://github.com/Andrewthe13th/Inventory_Kamera"
_running_checks: set[QThread] = set()  # не даём потоку умереть вместе с закрытым окном


class RouteCheck(QThread):
    done = Signal(object)

    def run(self):
        self.done.emit(check_game_route())


class ImportDialog(QDialog):
    def __init__(self, parent: QWidget, gd: GameData, state: UserState):
        super().__init__(parent)
        self.gd, self.state = gd, state
        self.imported: GoodImport | None = None
        self.report: ApplyReport | None = None
        self.setWindowTitle("Импорт из игры")
        self.resize(680, 720)
        self.setAcceptDrops(True)

        lay = QVBoxLayout(self)
        lay.setContentsMargins(24, 22, 24, 20)
        lay.setSpacing(14)
        lay.addWidget(label("Импорт склада из игры", "h1"))
        lay.addWidget(label("Вместо ручного ввода можно загрузить склад и уровни персонажей прямо из игры.",
                            "muted", wrap=True))

        steps_card, sl = card(16, 8)
        sl.addWidget(label("Как получить экспорт (Irminsul)", "h2"))
        steps = label(
            "1. <b>Выключите VPN</b> или уберите из него игру: через туннель Irminsul её не видит.<br>"
            f"2. <b>Закройте игру</b> и запустите <a style='color:{ACCENT}' href='{IRMINSUL_URL}'>irminsul.exe</a>. "
            "Он попросит права администратора, потому что слушает сеть.<br>"
            "3. Нажмите ▶ в разделе «Packet Capture» и <b>только после этого</b> запустите игру и войдите в мир.<br>"
            "4. Когда загорятся зелёные галочки, нажмите в Irminsul экспорт <b>в буфер обмена</b>.<br>"
            "5. Вернитесь сюда и нажмите «Вставить из буфера».",
            wrap=True,
        )
        steps.setOpenExternalLinks(True)
        steps.setTextFormat(Qt.TextFormat.RichText)
        sl.addWidget(steps)
        alt = label(
            "Подойдёт и любой другой файл в формате GOOD: из "
            f"<a style='color:{ACCENT}' href='{KAMERA_URL}'>Inventory Kamera</a> (она сканирует экран), "
            "Genshin Optimizer и т.п. Файл можно просто перетащить в это окно. "
            "Это сторонние программы, пользоваться ими или нет, решать вам.",
            "faint", wrap=True,
        )
        alt.setOpenExternalLinks(True)
        alt.setTextFormat(Qt.TextFormat.RichText)
        sl.addWidget(alt)
        lay.addWidget(steps_card)

        # автопроверка: VPN и уже запущенная игра - частые причины, почему Irminsul ничего не видит
        self.net_card = QFrame()
        self.net_card.setStyleSheet(
            f"QFrame {{ background: {rgba(ORANGE, 0.10)}; border: 1px solid {rgba(ORANGE, 0.45)}; border-radius: 12px; }}"
            "QLabel { background: transparent; border: none; }"
        )
        nl = QHBoxLayout(self.net_card)
        nl.setContentsMargins(14, 10, 10, 10)
        self.net_text = label("", wrap=True)
        self.net_text.setTextFormat(Qt.TextFormat.RichText)
        nl.addWidget(self.net_text, 1)
        self.net_retry = button("Проверить снова", "ghost", svg_icon("refresh", MUTED, 16))
        self.net_retry.clicked.connect(self._check_network)
        nl.addWidget(self.net_retry, alignment=Qt.AlignmentFlag.AlignTop)
        self.net_card.setVisible(False)
        lay.addWidget(self.net_card)
        self.net_ok = label("", "faint")
        self.net_ok.setVisible(False)
        lay.addWidget(self.net_ok)

        src = QHBoxLayout()
        paste = button("Вставить из буфера", "primary", svg_icon("clipboard", "#ffffff"))
        open_file = button("Открыть файл…", "", svg_icon("file", TEXT))
        paste.clicked.connect(self._from_clipboard)
        open_file.clicked.connect(self._from_file)
        src.addWidget(paste)
        src.addWidget(open_file)
        src.addStretch(1)
        lay.addLayout(src)

        self.status = label("", "muted", wrap=True)
        lay.addWidget(self.status)

        self.preview_card, pl = card(16, 8)
        pl.addWidget(label("Что изменится", "h2"))
        self.summary = label("", wrap=True)
        self.summary.setTextFormat(Qt.TextFormat.RichText)
        pl.addWidget(self.summary)
        scroll = QScrollArea()
        scroll.setWidgetResizable(True)
        host = QWidget()
        self.changes = QVBoxLayout(host)
        self.changes.setContentsMargins(0, 0, 6, 0)
        self.changes.setSpacing(4)
        scroll.setWidget(host)
        pl.addWidget(scroll, 1)
        self.replace = Toggle("Заменить склад целиком (чего нет в экспорте, станет 0)")
        self.replace.setChecked(True)
        self.update_plan = Toggle("Обновить текущие уровни и таланты у целей из плана")
        self.update_plan.setChecked(True)
        self.update_plan.toggled.connect(self._refresh_preview)
        pl.addWidget(self.replace)
        pl.addWidget(self.update_plan)
        lay.addWidget(self.preview_card, 1)
        self.preview_card.setVisible(False)

        foot = QHBoxLayout()
        foot.addStretch(1)
        cancel = button("Отмена")
        self.apply_btn = button("Импортировать", "primary", svg_icon("download", "#ffffff"))
        self.apply_btn.setEnabled(False)
        cancel.clicked.connect(self.reject)
        self.apply_btn.clicked.connect(self._apply)
        foot.addWidget(cancel)
        foot.addWidget(self.apply_btn)
        lay.addLayout(foot)

    def showEvent(self, event):
        super().showEvent(event)
        style_window(self)
        if not hasattr(self, "_checked"):
            self._checked = True
            self._check_network()

    # --- проверка сети

    def _check_network(self):
        self.net_retry.setEnabled(False)
        self.net_ok.setText("Проверяю, увидит ли Irminsul игру…")
        self.net_ok.setVisible(not self.net_card.isVisible())
        worker = RouteCheck(QApplication.instance())
        _running_checks.add(worker)
        worker.done.connect(self._on_network)
        worker.finished.connect(lambda: _running_checks.discard(worker))
        worker.start()

    def _on_network(self, info: RouteInfo | None):
        self.net_retry.setEnabled(True)
        if info is None:
            self.net_ok.setVisible(False)
            self.net_card.setVisible(False)
            return
        problems = []
        if info.through_vpn:
            problems.append(
                f"<b style='color:{ORANGE}'>Похоже, включён VPN.</b> Игра ходит в сеть через "
                f"«{info.adapter}» ({info.description}), и Irminsul её не увидит. Выключите VPN или уберите "
                "из него GenshinImpact.exe, а потом перезапустите игру, когда захват уже включён."
            )
        if info.game_running:
            problems.append(
                f"<b style='color:{ORANGE}'>Игра уже запущена.</b> Irminsul должен начать захват <b>до</b> того, "
                "как вы войдёте в мир, иначе он пропустит ключи. Закройте игру, нажмите ▶ в Irminsul и зайдите заново."
            )
        self.net_card.setVisible(bool(problems))
        self.net_text.setText("<br><br>".join(problems))
        self.net_ok.setVisible(not problems)
        self.net_ok.setText("✓ VPN не видно, игра пока не запущена. Можно начинать.")
        self.net_ok.setStyleSheet(f"color: {GREEN};")

    # --- источники

    def _from_clipboard(self):
        text = QGuiApplication.clipboard().text().strip()
        if not text:
            self._error("В буфере обмена пусто. Нажмите в Irminsul экспорт в буфер и попробуйте ещё раз.")
            return
        self._load_text(text, "буфера обмена")

    def _from_file(self):
        path, _ = QFileDialog.getOpenFileName(self, "Экспорт GOOD", str(Path.home() / "Downloads"), "JSON (*.json);;Все файлы (*)")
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
            self._load_text(mime.text(), "перетащенного текста")

    def _load_path(self, path: Path):
        try:
            text = path.read_text(encoding="utf-8-sig")
        except OSError as exc:
            self._error(f"Не получилось открыть файл: {exc}")
            return
        self._load_text(text, path.name)

    def _load_text(self, text: str, origin: str):
        try:
            self.imported = parse_good(self.gd, json.loads(text))
        except json.JSONDecodeError:
            self._error(f"Не получилось прочитать данные из {origin}: это не JSON. Нужен экспорт в формате GOOD.")
            return
        except ValueError as exc:
            self._error(str(exc))
            return
        self.status.setText(f"Загружено из {origin}.")
        self.status.setStyleSheet(f"color: {GREEN};")
        self._refresh_preview()

    def _error(self, text: str):
        self.imported = None
        self.status.setText(text)
        self.status.setStyleSheet(f"color: {RED};")
        self.preview_card.setVisible(False)
        self.apply_btn.setEnabled(False)

    # --- предпросмотр и применение

    def _refresh_preview(self):
        imp = self.imported
        if imp is None:
            return
        self.preview_card.setVisible(True)
        self.apply_btn.setEnabled(True)
        skipped = len(imp.skipped_materials)
        self.summary.setText(
            f"Источник: <b>{imp.source}</b><br>"
            f"Материалов для прокачки: <b>{len(imp.materials)}</b>"
            + (f" <span style='color:{MUTED}'>(ещё {skipped} к прокачке не относятся, их пропустим)</span>" if skipped else "")
            + f"<br>Персонажей в экспорте: <b>{len(imp.characters)}</b>, оружия: <b>{len(imp.weapons)}</b>"
        )
        clear_layout(self.changes)
        updates = plan_updates(self.gd, self.state, imp) if self.update_plan.isChecked() else []
        for upd in updates:
            e, obj = upd.entry, entry_object(self.gd, upd.entry)
            old = level_text(e.cur_level, e.cur_ascended)
            new = level_text(upd.level, upd.ascended)
            text = f"<b>{obj.name}</b>: ур. {old} → <span style='color:{ACCENT}'>{new}</span>"
            if upd.talents:
                was = "/".join(str(t[0]) for t in e.talents)
                text += f", таланты {was} → <span style='color:{ACCENT}'>{'/'.join(map(str, upd.talents))}</span>"
            row = label(text, wrap=True)
            row.setTextFormat(Qt.TextFormat.RichText)
            self.changes.addWidget(row)
        if self.update_plan.isChecked() and not updates:
            self.changes.addWidget(label("В экспорте нет никого из вашего плана.", "faint"))
        self.changes.addStretch(1)

    def _apply(self):
        if self.imported is None:
            return
        self.report = apply_good(self.gd, self.state, self.imported, self.replace.isChecked(), self.update_plan.isChecked())
        self.accept()

    def summary_text(self) -> str:
        r = self.report
        if r is None:
            return ""
        lines = [f"Загружено материалов: {fmt_int(r.materials)}."]
        if r.zeroed:
            lines.append(f"Обнулено (их нет в экспорте): {r.zeroed}.")
        if r.plan_updated:
            lines.append(f"Обновлено целей в плане: {r.plan_updated}.")
        if r.kept_mora:
            lines.append("Моры в экспорте не было, поэтому осталась прежняя.")
        return "\n".join(lines)
