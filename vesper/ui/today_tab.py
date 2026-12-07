"""Экран «Сегодня»: какие подземелья открыты, чего по плану не хватает, еженедельные боссы и смола."""

from __future__ import annotations

from PySide6.QtCore import Qt, QTimer, Signal
from PySide6.QtWidgets import QComboBox, QFrame, QGridLayout, QHBoxLayout, QSplitter, QVBoxLayout, QWidget

from .. import farming
from ..allocate import AllocationResult
from ..farming import BOSS, REVELATION, TALENT, WEALTH, WEAPON, WEEKLY, FarmTask, ResinPlan
from ..gamedata import MORA, GameData
from ..i18n import N_, plural, tr
from ..readiness import Readiness
from ..storage import UserState
from .common import days_text, entry_object, material_tooltip, readiness_badge, readiness_tip
from .icons import IconStore
from .result_tab import scroll_host
from .theme import ACCENT, RED, TEXT, fmt_int, fmt_short
from .widgets import (
    ElidedLabel,
    FlowLayout,
    HelpMark,
    IconLabel,
    MaterialChip,
    Segmented,
    SpinBox,
    card,
    clear_layout,
    label,
)

KIND_TITLES = {
    TALENT: N_("Книги талантов"),
    WEAPON: N_("Материалы оружия"),
    BOSS: N_("Боссы"),
    WEEKLY: N_("Еженедельные боссы"),
    WEALTH: N_("Цветы богатства"),
    REVELATION: N_("Цветы откровения"),
}
KIND_ICONS = {TALENT: 104303, WEAPON: 114004, BOSS: 113001, WEEKLY: 113003, WEALTH: MORA, REVELATION: 104003}
# Смолы в базе материалов нет: иконки по названию, с той же gi.yatta.moe. В игре это предметы
# 106 (оригинальная), 107009 (хрупкая) и 107012 (мимолётная). Фон тёмный: на цвете редкости
# голубые и фиолетовые луны в 24 пикселя сливаются
RESIN_ICONS = {"resin_now": "UI_ItemIcon_106", "fragile_resin": "UI_ItemIcon_210",
               "transient_resin": "UI_ItemIcon_107012"}


def runs_text(n: int, kind: str = TALENT) -> str:
    if kind == WEEKLY:
        return plural(n, "{n} раз|{n} раза|{n} раз")
    return plural(n, "{n} забег|{n} забега|{n} забегов")


# «План на …»: сегодня, завтра или день недели в винительном падеже (по-английски падежа нет)
WEEKDAYS_ACC = (N_("понедельник"), N_("вторник"), N_("среду"), N_("четверг"), N_("пятницу"), N_("субботу"),
                N_("воскресенье"))


def passes_text(rewards: int) -> str:
    """Награды подземелья или цветка проходами: «3 густых + 1 заход»."""
    condensed, double, single = farming.passes(rewards)
    parts = [plural(condensed, "{n} густая|{n} густых|{n} густых")] if condensed else []
    if double:
        parts.append(tr("заход за 40"))
    if single:
        parts.append(tr("1 заход") if parts else tr("заход"))
    return " + ".join(parts) or "-"


def rewards_text(n: int) -> str:
    return plural(n, "{n} награда|{n} награды|{n} наград")


def resin_text(n: int) -> str:
    return tr("{n} смолы", n=fmt_int(n))


def passes_tip(task: FarmTask) -> str:
    """Почему проходов меньше, чем забегов: награда стоит 20 смолы при любом способе."""
    return (tr("{rewards} по 20 смолы: {passes}.", rewards=rewards_text(task.runs), passes=passes_text(task.runs))
            + "\n" + tr("Густая смола берёт 3 награды за проход, заход за 40 - 2, обычный - 1.")
            + "\n" + tr("Смолы уходит столько же, проходов меньше."))


class TodayTab(QWidget):
    changed = Signal()  # поменяли сервер или смолу в день - надо сохранить
    new_day = Signal()  # на сервере начался новый день: «успеваете ли» на «Плане» тоже пора пересчитать

    def __init__(self, gd: GameData, state: UserState, icons: IconStore):
        super().__init__()
        self.gd, self.state, self.icons = gd, state, icons
        self._result: AllocationResult | None = None
        self._plan: ResinPlan | None = None
        self._ready: dict[str, Readiness] = {}
        self._today = farming.server_weekday(state.server)
        self._day = self._today

        lay = QVBoxLayout(self)
        lay.setContentsMargins(28, 24, 28, 20)
        lay.setSpacing(16)
        head = QHBoxLayout()
        head.setSpacing(12)
        texts = QVBoxLayout()
        texts.setSpacing(2)
        texts.addWidget(label(tr("Что фармить сегодня"), "h1"))
        self.subtitle = label("", "muted")
        texts.addWidget(self.subtitle)
        head.addLayout(texts, 1)
        head.addWidget(label(tr("Сервер"), "muted"))
        self.server = QComboBox()
        for key, (name, _) in farming.SERVERS.items():
            self.server.addItem(tr(name), key)
        self.server.setCurrentIndex(max(0, self.server.findData(state.server)))
        self.server.setToolTip(tr("От сервера зависит, когда начинается новый день: в 04:00 по времени сервера"))
        self.server.currentIndexChanged.connect(self._on_server)
        head.addWidget(self.server)
        lay.addLayout(head)

        self.days = Segmented([tr(d) for d in farming.WEEKDAYS_SHORT], self._day)
        self.days.changed.connect(self._on_day)
        lay.addWidget(self.days)

        split = QSplitter(Qt.Orientation.Horizontal)
        split.setHandleWidth(14)
        lay.addWidget(split, 1)
        left_scroll, self.left = scroll_host(10)
        split.addWidget(left_scroll)

        side, side_lay = card(16, 10)
        side_lay.addWidget(label(tr("Смола на весь план"), "h2"))
        resin_scroll, resin_lay = scroll_host(8)
        inputs = QGridLayout()
        inputs.setHorizontalSpacing(10)
        inputs.setVerticalSpacing(6)
        inputs.setColumnStretch(1, 1)
        self.resin_inputs = {}
        self._resin_input(inputs, 0, "resin_per_day", tr("Смолы в день"), 20, 2000,
                          tr("Сколько смолы вы тратите за день: 180 восстанавливается само (1 за 8 минут),\n"
                             "остальное - хрупкая смола и покупка за камни истока.\n"
                             "Густую считать не нужно: в неё уходит всё, что тратится на подземелья и цветы,\n"
                             "и то, что сегодня некуда потратить (до 5 штук)."))
        stock = label(tr("Запас сейчас"), "faint")
        stock.setToolTip(tr("Тратится на что угодно, сверх смолы в день"))
        inputs.addWidget(stock, 1, 0, 1, 3)
        self._resin_input(inputs, 2, "resin_now", tr("Оригинальной"), 0, 2000,
                          tr("Счётчик смолы в игре прямо сейчас: сама восстанавливается до 200, по 1 за 8 минут"),
                          tr("Оригинальная - та смола, что восстанавливается сама: 1 за 8 минут, до 200.\n"
                             "Сколько её сейчас, видно в игре на карте, вверху справа."))
        self._resin_input(inputs, 3, "fragile_resin", tr("Хрупкой, шт."), 0, 999,
                          tr("Хрупкая смола: восполняет 60 оригинальной и не сгорает.\n"
                             "Импорт склада из игры подставляет её сам"))
        self._resin_input(inputs, 4, "transient_resin", tr("Мимолётной, шт."), 0, 999,
                          tr("Мимолётная смола: тоже восполняет 60, даётся за события и сгорает к сроку.\n"
                             "Импорт склада из игры подставляет её сам"))
        resin_lay.addLayout(inputs)
        resin_lay.addSpacing(4)
        self.side = QVBoxLayout()
        self.side.setSpacing(8)
        resin_lay.addLayout(self.side, 1)
        side_lay.addWidget(resin_scroll, 1)
        side.setMinimumWidth(340)
        split.addWidget(side)
        split.setStretchFactor(0, 1)
        split.setSizes([800, 400])

        self._clock = QTimer(self, interval=60_000)
        self._clock.timeout.connect(self._tick)
        self._clock.start()
        self._update_subtitle()

    def _resin_input(self, grid: QGridLayout, row: int, attr: str, text: str, lo: int, hi: int, tip: str,
                     help_text: str = ""):
        """Строка поля смолы: иконка предмета (если есть), название и число. Подсказка - на всей строке,
        help_text - у значка «?» рядом с названием (показывается сразу при наведении)."""
        col, span = (1, 1) if attr in RESIN_ICONS else (0, 2)  # без иконки название занимает и её место
        if attr in RESIN_ICONS:
            icon = IconLabel(self.icons, 24)
            grid.addWidget(icon, row, 0)
            icon.set_icon(RESIN_ICONS[attr], 0)
            icon.setToolTip(tip)
        name = label(text, "muted")
        name.setToolTip(tip)
        if help_text:
            box = QHBoxLayout()
            box.setSpacing(6)
            box.addWidget(name)
            box.addWidget(HelpMark(help_text))
            box.addStretch(1)
            grid.addLayout(box, row, col, 1, span)
        else:
            grid.addWidget(name, row, col, 1, span)
        spin = SpinBox(lo, hi)
        spin.setSingleStep(10 if hi >= 1000 else 1)
        spin.setFixedWidth(90)
        spin.setValue(getattr(self.state, attr))
        spin.setToolTip(tip)
        spin.valueChanged.connect(lambda value: self._on_resin_input(attr, value))
        grid.addWidget(spin, row, 2)
        self.resin_inputs[attr] = spin

    # --- день и сервер

    def _update_subtitle(self):
        name = tr(farming.WEEKDAYS[self._day]).capitalize()
        when = tr(" (сегодня)") if self._day == self._today else ""
        server = tr(farming.SERVERS.get(self.state.server, farming.SERVERS[farming.DEFAULT_SERVER])[0])
        self.subtitle.setText(tr("{day}{today} · сервер {server}: что открыто и чего не хватает по плану",
                                 day=name, today=when, server=server))
        for i in range(7):
            self.days.group.button(i).setToolTip(tr("Сегодня") if i == self._today else tr(farming.WEEKDAYS[i]).capitalize())

    def _select_day(self, day: int):
        self._day = day
        self.days.group.button(day).setChecked(True)
        self._update_subtitle()
        self._fill_days()

    def _on_day(self, day: int):
        self._day = day
        self._update_subtitle()
        self._fill_days()

    def _on_server(self):
        self.state.server = self.server.currentData()
        self._today = farming.server_weekday(self.state.server)
        self._reschedule()
        self._select_day(self._today)
        self.changed.emit()

    def _tick(self):
        today = farming.server_weekday(self.state.server)
        if today == self._today:
            return
        follow = self._day == self._today  # смотрели сегодняшний день - переходим на новый
        self._today = today
        self._reschedule()
        if follow:
            self._select_day(today)
        else:
            self._update_subtitle()
            self._fill_days()
        self.new_day.emit()

    def reload_resin(self):
        """Запас смолы поменялся не здесь (импорт склада): обновить поля, не сохраняя заново."""
        for attr, spin in self.resin_inputs.items():
            spin.blockSignals(True)
            spin.setValue(getattr(self.state, attr))
            spin.blockSignals(False)
        self._reschedule()

    def _on_resin_input(self, attr: str, value: int):
        setattr(self.state, attr, value)
        self._reschedule()
        self.changed.emit()

    # --- данные

    def set_result(self, result: AllocationResult, ready: dict[str, Readiness] | None = None):
        """ready - успевают ли цели к своим молитвам (readiness.compute)."""
        self._result = result
        self._ready = ready or {}
        self._plan = farming.farm_tasks(self.gd, result, self.state.allow_craft)
        self._reschedule()

    def _reschedule(self):
        if self._plan is None:
            return
        farming.schedule(self._plan, self.state.resin_per_day, self._today, self.state.resin_stock)
        self._fill_days()
        self._fill_resin()

    def _names(self, uids: list[str]) -> str:
        names = []
        for uid in uids:
            if (entry := self.state.entry(uid)) is not None:
                names.append(entry_object(self.gd, entry).name)
        return ", ".join(names)

    # --- левая колонка: подземелья дня и еженедельные боссы

    def _section(self, title: str, note: str = ""):
        row = QHBoxLayout()
        row.setContentsMargins(2, 6, 2, 0)
        row.addWidget(label(title, "h2"))
        if note:
            n = ElidedLabel(note, "faint")
            n.setAlignment(Qt.AlignmentFlag.AlignRight | Qt.AlignmentFlag.AlignVCenter)
            row.addWidget(n, 1)
        else:
            row.addStretch(1)
        self.left.addLayout(row)

    def _task_card(self, task: FarmTask, title: str, subtitle: str, icon_mid: int) -> QFrame:
        row = QFrame()
        row.setObjectName("row")
        v = QVBoxLayout(row)
        v.setContentsMargins(12, 10, 14, 10)
        v.setSpacing(8)
        head = QHBoxLayout()
        head.setSpacing(10)
        mat = self.gd.material(icon_mid)
        icon = IconLabel(self.icons, 40)
        icon.set_icon(mat.icon, mat.rarity)
        head.addWidget(icon)
        texts = QVBoxLayout()
        texts.setSpacing(0)
        t = ElidedLabel(title)
        t.setStyleSheet("font-weight: 600;")
        texts.addWidget(t)
        texts.addWidget(ElidedLabel(subtitle, "faint"))
        head.addLayout(texts, 1)
        runs = QVBoxLayout()
        runs.setSpacing(0)
        n = label(f"≈ {runs_text(task.runs, task.kind)}")
        n.setStyleSheet(f"color: {ACCENT}; font-weight: 700; font-size: 11pt;")
        n.setAlignment(Qt.AlignmentFlag.AlignRight)
        runs.addWidget(n)
        resin = resin_text(task.resin)
        if task.condensed_passes and task.runs > 2:
            resin += f" · {passes_text(task.runs)}"
            n.setToolTip(passes_tip(task))
        r = label(resin, "faint")
        r.setAlignment(Qt.AlignmentFlag.AlignRight)
        runs.addWidget(r)
        head.addLayout(runs)
        v.addLayout(head)

        chips = QWidget()
        flow = FlowLayout(chips)
        for mid in sorted(task.missing, key=lambda m: self.gd.material(m).sort_key):
            m = self.gd.material(mid)
            flow.addWidget(MaterialChip(self.icons, m.icon, m.rarity, fmt_short(task.missing[mid]),
                                        material_tooltip(self.gd, mid), tr("не хватает"), RED))
        v.addWidget(chips)
        if names := self._names(task.uids):
            v.addWidget(ElidedLabel(tr("Для: {names}", names=names), "faint"))
        row.setToolTip(f"{title}\n{subtitle}")
        return row

    def _domain_texts(self, task: FarmTask) -> tuple[str, str]:
        top = self.gd.material(self.gd.family(task.family)[-1])
        domain = self.gd.domains.get(task.key)
        if domain is None:
            return top.name, f"{tr(KIND_TITLES[task.kind])} · {top.weekdays}"
        where = ", ".join(x for x in (domain.place, domain.region) if x)
        return domain.name, f"{top.name} · {where}"

    def _fill_days(self):
        clear_layout(self.left)
        plan = self._plan
        if plan is None or self._result is None:
            self.left.addStretch(1)
            return
        if not self._result.entries:
            self._empty(tr("Нет целей в расчёте"), tr("Добавьте персонажей или оружие на экране «План»."))
            self.left.addStretch(1)
            return

        self._day_plan(plan)
        today = plan.domains_on(self._day)
        self._section(tr("Подземелья"), tr("в воскресенье открыты все") if self._day != 6 else tr("сегодня открыты все"))
        if today:
            for task in today:
                title, subtitle = self._domain_texts(task)
                self.left.addWidget(self._task_card(task, title, subtitle, self.gd.family(task.family)[-1]))
        else:
            self._empty(tr("В этот день из подземелий ничего не нужно"),
                        tr("Книги и материалы оружия, которых не хватает, падают в другие дни - они ниже.")
                        if plan.of(TALENT) or plan.of(WEAPON) else tr("Книг и материалов оружия на план хватает."))

        weekly = plan.of(WEEKLY)
        self._section(tr("Еженедельные боссы"), tr("каждого - раз в неделю, три первых - за 30 смолы"))
        if weekly:
            for task in weekly:
                boss = self.gd.bosses.get(task.key)
                first = min(task.missing, key=lambda m: self.gd.material(m).sort_key)
                title = boss.name if boss else tr("Еженедельный босс из беты")
                if boss is None:
                    subtitle = tr("Какой босс - станет известно ближе к выходу")
                elif self.state.allow_craft:
                    subtitle = tr("Выпадает случайный из трёх материалов, лишнее меняется Сном мечты")
                else:
                    subtitle = tr("Выпадает случайный из трёх материалов")
                self.left.addWidget(self._task_card(task, title, subtitle, first))
        else:
            self._empty(tr("Материалов еженедельных боссов хватает"), "")

        later = [t for t in plan.of(TALENT) + plan.of(WEAPON) if t not in today]
        if later:
            self._section(tr("В другие дни"))
            for task in later:
                self.left.addWidget(self._later_row(task))
        self.left.addStretch(1)

    def _task_title(self, task: FarmTask) -> str:
        if task.kind in (TALENT, WEAPON):
            return self._domain_texts(task)[0]
        if task.kind in (BOSS, WEEKLY):
            if boss := self.gd.bosses.get(task.key):
                return boss.name
            return tr("Еженедельный босс из беты") if task.kind == WEEKLY else self.gd.material(next(iter(task.missing))).name
        return tr(KIND_TITLES[task.kind])

    def _task_icon(self, task: FarmTask) -> int:
        if task.kind in (TALENT, WEAPON):
            return self.gd.family(task.family)[-1]
        if task.missing:
            return min(task.missing, key=lambda m: self.gd.material(m).sort_key)
        return KIND_ICONS[task.kind]

    def _day_plan(self, plan: ResinPlan):
        """Что делать в выбранный день по раскладке: куда и сколько заходов."""
        offset = (self._day - self._today) % 7
        when = (tr("сегодня"), tr("завтра"))[offset] if offset < 2 else tr(WEEKDAYS_ACC[self._day])
        day = plan.log[offset] if offset < len(plan.log) else None
        self._section(tr("План на {when}", when=when), resin_text(day.total) if day and day.total else "")
        if day is None:
            self._empty(tr("По плану смола к этому дню уже не понадобится"), "")
            return
        if not day.runs:
            self._empty(tr("В этот день тратить смолу некуда"),
                        tr("Сделайте из неё густую про запас: нужные подземелья откроются в другие дни."))
            return
        frame, lay = card(14, 8)
        for i, n in day.runs.items():
            task = plan.tasks[i]
            row = QHBoxLayout()
            row.setSpacing(10)
            mat = self.gd.material(self._task_icon(task))
            icon = IconLabel(self.icons, 32)
            icon.set_icon(mat.icon, mat.rarity)
            row.addWidget(icon)
            texts = QVBoxLayout()
            texts.setSpacing(0)
            t = ElidedLabel(self._task_title(task))
            t.setStyleSheet("font-weight: 600;")
            texts.addWidget(t)
            texts.addWidget(ElidedLabel(tr(KIND_TITLES[task.kind]), "faint"))
            row.addLayout(texts, 1)
            if task.kind in farming.CONDENSED_OK:
                what, note = passes_text(n), rewards_text(n)
            elif task.kind == BOSS:
                what, note = runs_text(n, WEEKLY), tr("по 40 смолы")
            else:
                what, note = tr("1 раз"), tr("за {n} смолы", n=fmt_int(day.resin[i]))
            right = QVBoxLayout()
            right.setSpacing(0)
            v = label(what)
            v.setStyleSheet(f"color: {ACCENT}; font-weight: 700;")
            v.setAlignment(Qt.AlignmentFlag.AlignRight)
            right.addWidget(v)
            r = label(note, "faint")
            r.setAlignment(Qt.AlignmentFlag.AlignRight)
            right.addWidget(r)
            row.addLayout(right)
            lay.addLayout(row)
        self.left.addWidget(frame)

    def _empty(self, title: str, text: str):
        frame, lay = card(18, 4)
        lay.addWidget(label(title, "muted"))
        if text:
            lay.addWidget(label(text, "faint", wrap=True))
        self.left.addWidget(frame)

    def _later_row(self, task: FarmTask) -> QFrame:
        row = QFrame()
        row.setObjectName("row")
        h = QHBoxLayout(row)
        h.setContentsMargins(10, 8, 14, 8)
        h.setSpacing(10)
        top = self.gd.material(self.gd.family(task.family)[-1])
        icon = IconLabel(self.icons, 32)
        icon.set_icon(top.icon, top.rarity)
        h.addWidget(icon)
        title, subtitle = self._domain_texts(task)
        texts = QVBoxLayout()
        texts.setSpacing(0)
        t = ElidedLabel(title)
        t.setStyleSheet("font-weight: 600;")
        texts.addWidget(t)
        texts.addWidget(ElidedLabel(subtitle, "faint"))
        h.addLayout(texts, 1)
        days = label(top.weekdays, "muted")
        h.addWidget(days)
        n = label(f"≈ {runs_text(task.runs)}")
        n.setStyleSheet("font-weight: 600;")
        h.addWidget(n)
        tip = "\n".join(tr("{name}: не хватает {n}", name=self.gd.material(m).name, n=fmt_int(c))
                        for m, c in task.missing.items())
        if names := self._names(task.uids):
            tip += "\n\n" + tr("Для: {names}", names=names)
        row.setToolTip(tip)
        return row

    # --- правая колонка: смола

    def _fill_resin(self):
        lay = self.side
        clear_layout(lay)
        plan = self._plan
        if plan is None or not plan.tasks:
            done = plan is not None and bool(self._result and self._result.entries)
            lay.addWidget(label(tr("Смола не нужна") if done else "-", "metricValue"))
            if done:
                lay.addWidget(label(tr("Всё, что добывается смолой, на план уже есть."), "muted", wrap=True))
            self._deadlines(lay)
            lay.addStretch(1)
            return

        weeks = plural(plan.weeks, "{n} неделя|{n} недели|{n} недель")
        if plan.days:
            lay.addWidget(label(f"≈ {days_text(plan.days)}", "metricValue"))
            caption = tr("{resin} смолы при {per_day} в день", resin=fmt_int(plan.days_resin),
                         per_day=fmt_int(plan.resin_per_day))
            if plan.stock:
                caption += tr(", из них {n} из запаса", n=fmt_int(plan.stock))
            lay.addWidget(label(caption, "muted", wrap=True))
            per_day = plan.resin_per_day // farming.DOMAIN_RESIN
            lay.addWidget(label(tr("Каждый день - {rewards} в подземельях и цветах: {passes}.",
                                   rewards=rewards_text(per_day), passes=passes_text(per_day)), "faint", wrap=True))
            plain = -(-max(0, plan.days_resin - plan.stock) // plan.resin_per_day)
            if plan.days > plain:
                lay.addWidget(label(tr("Дольше, чем {days}: нужные подземелья открыты не каждый день.",
                                       days=days_text(plain)), "faint", wrap=True))
            if plan.total_days > plan.days:
                lay.addWidget(label(tr("Еженедельные боссы займут не меньше: {weeks}. Каждого можно бить раз в неделю.",
                                       weeks=weeks), "faint", wrap=True))
        else:
            lay.addWidget(label(f"≈ {weeks}", "metricValue"))
            lay.addWidget(label(tr("Только еженедельные боссы: {resin} смолы, каждого - раз в неделю.",
                                   resin=fmt_int(plan.resin)), "muted", wrap=True))
        self._deadlines(lay)
        lay.addSpacing(6)

        for kind in (TALENT, WEAPON, BOSS, WEEKLY, WEALTH, REVELATION):
            tasks = plan.of(kind)
            if not tasks:
                continue
            runs = plan.runs(kind)
            tip = ""
            if kind == WEALTH:
                sub = tr("{n} моры", n=fmt_int(tasks[0].amount))
                tip = tr("Не хватает моры: {n}", n=fmt_int(self._result.missing.get(MORA, 0)))
                if plan.craft_mora:
                    tip += "\n" + tr("На алхимию из того, что нафармите: {n}", n=fmt_int(plan.craft_mora))
                if plan.run_mora:
                    tip += "\n" + tr("Выпадет в подземельях и с боссов: −{n}", n=fmt_int(plan.run_mora))
            elif kind == REVELATION:
                sub = tr("{n} опыта персонажа", n=fmt_int(tasks[0].amount))
            elif kind == WEEKLY:
                sub = plural(len(tasks), "{n} босс, раз в неделю|{n} босса, раз в неделю|{n} боссов, раз в неделю")
            elif kind == BOSS:
                sub = plural(len(tasks), "{n} босс|{n} босса|{n} боссов")
            else:
                sub = plural(len(tasks), "{n} подземелье|{n} подземелья|{n} подземелий")
            title = tr(KIND_TITLES[kind])
            row = self._resin_row(KIND_ICONS[kind], title, sub, runs_text(runs, kind), resin_text(plan.resin_of(kind)))
            if kind in farming.CONDENSED_OK:
                tip = (tip + "\n\n" if tip else "") + "\n".join(
                    f"{self._task_title(t)}: {runs_text(t.runs)}, {passes_text(t.runs)}" for t in tasks)
            row.setToolTip(tip or f"{title}: {sub}")
            lay.addWidget(row)

        notes = []
        if plan.skipped:
            notes.append(tr("Смолой не добыть {materials}: враги, диковинки, камни возвышения. "
                            "Список - в «Распределение» → «Фарм».",
                            materials=plural(len(plan.skipped), "{n} материал|{n} материала|{n} материалов")))
        if plan.skipped_exp:
            notes.append(tr("Опыт оружия (руда усиления) за смолу не падает."))
        notes.append(tr("Забег - одна награда за 20 смолы. Густой смолой за проход берётся 3 награды, за 40 смолы - 2: "
                        "проходов меньше, а смолы столько же. Густую нельзя тратить на боссов, зато в неё можно "
                        "отложить смолу до дня, когда откроется нужное подземелье."))
        notes.append((tr("Оценка по средним выпадениям на 8 уровне мира, подземелья IV ступени, с алхимией 3 → 1 "
                         "и Сном мечты.") if self.state.allow_craft else
                      tr("Оценка по средним выпадениям на 8 уровне мира, подземелья IV ступени, без алхимии."))
                     + " " + tr("Мора, которая выпадет попутно, вычтена."))
        lay.addSpacing(4)
        for text in notes:
            lay.addWidget(label(text, "faint", wrap=True))
        lay.addStretch(1)

    def _deadlines(self, lay: QVBoxLayout):
        """Цели, у которых известна молитва, в порядке плана: успеете ли нафармить к ней."""
        rows = [(e, self._ready[e.uid]) for e in self.state.plan if e.uid in self._ready]
        if not rows:
            return
        lay.addSpacing(6)
        lay.addWidget(label(tr("К молитвам"), "faint"))
        for entry, ready in rows:
            obj = entry_object(self.gd, entry)
            row = QFrame()
            row.setObjectName("row")
            row.setToolTip(readiness_tip(ready, self.state.server))
            h = QHBoxLayout(row)
            h.setContentsMargins(10, 6, 12, 6)
            h.setSpacing(10)
            icon = IconLabel(self.icons, 28)
            h.addWidget(icon)
            icon.set_icon(obj.icon, obj.rarity)
            name = ElidedLabel(obj.name)
            name.setStyleSheet("font-weight: 600;")
            h.addWidget(name, 1)
            text, color = readiness_badge(ready, self.state.server)
            badge = label(text)
            badge.setStyleSheet(f"color: {color}; font-weight: 600;")
            h.addWidget(badge)
            lay.addWidget(row)

    def _resin_row(self, icon_mid: int, title: str, subtitle: str, value: str, resin: str) -> QFrame:
        row = QFrame()
        row.setObjectName("row")
        h = QHBoxLayout(row)
        h.setContentsMargins(10, 8, 12, 8)
        h.setSpacing(10)
        mat = self.gd.material(icon_mid)
        icon = IconLabel(self.icons, 36)
        icon.set_icon(mat.icon, mat.rarity)
        h.addWidget(icon)
        texts = QVBoxLayout()
        texts.setSpacing(0)
        t = ElidedLabel(title)
        t.setStyleSheet("font-weight: 600;")
        texts.addWidget(t)
        texts.addWidget(ElidedLabel(subtitle, "faint"))
        h.addLayout(texts, 1)
        right = QVBoxLayout()
        right.setSpacing(0)
        v = label(value)
        v.setStyleSheet(f"color: {TEXT}; font-weight: 700;")
        v.setAlignment(Qt.AlignmentFlag.AlignRight)
        right.addWidget(v)
        r = label(resin, "faint")
        r.setAlignment(Qt.AlignmentFlag.AlignRight)
        right.addWidget(r)
        h.addLayout(right)
        return row
