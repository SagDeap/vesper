"""Экран «Сегодня»: какие подземелья открыты, чего по плану не хватает, еженедельные боссы и смола."""

from __future__ import annotations

from PySide6.QtCore import Qt, QTimer, Signal
from PySide6.QtWidgets import QComboBox, QFrame, QGridLayout, QHBoxLayout, QSplitter, QVBoxLayout, QWidget

from .. import farming
from ..allocate import AllocationResult
from ..farming import BOSS, REVELATION, TALENT, WEALTH, WEAPON, WEEKLY, FarmTask, ResinPlan
from ..gamedata import MORA, GameData
from ..storage import UserState
from .common import entry_object, material_tooltip
from .icons import IconStore
from .result_tab import scroll_host
from .theme import ACCENT, RED, TEXT, fmt_int, fmt_short
from .widgets import ElidedLabel, FlowLayout, IconLabel, MaterialChip, Segmented, SpinBox, card, clear_layout, label

KIND_TITLES = {
    TALENT: "Книги талантов",
    WEAPON: "Материалы оружия",
    BOSS: "Боссы",
    WEEKLY: "Еженедельные боссы",
    WEALTH: "Цветы богатства",
    REVELATION: "Цветы откровения",
}
KIND_ICONS = {TALENT: 104303, WEAPON: 114004, BOSS: 113001, WEEKLY: 113003, WEALTH: MORA, REVELATION: 104003}


def runs_text(n: int, kind: str = TALENT) -> str:
    if kind == WEEKLY:
        return f"{fmt_int(n)} {plural(n, 'раз', 'раза', 'раз')}"
    return f"{fmt_int(n)} {plural(n, 'забег', 'забега', 'забегов')}"


WEEKDAYS_ACC = ("понедельник", "вторник", "среду", "четверг", "пятницу", "субботу", "воскресенье")


def passes_text(rewards: int) -> str:
    """Награды подземелья или цветка проходами: «3 густых + 1 заход»."""
    condensed, double, single = farming.passes(rewards)
    parts = [f"{fmt_int(condensed)} {plural(condensed, 'густая', 'густых', 'густых')}"] if condensed else []
    if double:
        parts.append("заход за 40")
    if single:
        parts.append("заход")
    if len(parts) > 1 and parts[-1] == "заход":
        parts[-1] = "1 заход"
    return " + ".join(parts) or "-"


def passes_tip(task: FarmTask) -> str:
    """Почему проходов меньше, чем забегов: награда стоит 20 смолы при любом способе."""
    return (f"{fmt_int(task.runs)} {plural(task.runs, 'награда', 'награды', 'наград')} по 20 смолы: "
            f"{passes_text(task.runs)}.\n"
            "Густая смола берёт 3 награды за проход, заход за 40 - 2, обычный - 1.\n"
            "Смолы уходит столько же, проходов меньше.")


def plural(n: int, one: str, few: str, many: str) -> str:
    if n % 10 == 1 and n % 100 != 11:
        return one
    if 2 <= n % 10 <= 4 and not 12 <= n % 100 <= 14:
        return few
    return many


class TodayTab(QWidget):
    changed = Signal()  # поменяли сервер или смолу в день - надо сохранить

    def __init__(self, gd: GameData, state: UserState, icons: IconStore):
        super().__init__()
        self.gd, self.state, self.icons = gd, state, icons
        self._result: AllocationResult | None = None
        self._plan: ResinPlan | None = None
        self._today = farming.server_weekday(state.server)
        self._day = self._today

        lay = QVBoxLayout(self)
        lay.setContentsMargins(28, 24, 28, 20)
        lay.setSpacing(16)
        head = QHBoxLayout()
        head.setSpacing(12)
        texts = QVBoxLayout()
        texts.setSpacing(2)
        texts.addWidget(label("Что фармить сегодня", "h1"))
        self.subtitle = label("", "muted")
        texts.addWidget(self.subtitle)
        head.addLayout(texts, 1)
        head.addWidget(label("Сервер", "muted"))
        self.server = QComboBox()
        for key, (name, _) in farming.SERVERS.items():
            self.server.addItem(name, key)
        self.server.setCurrentIndex(max(0, self.server.findData(state.server)))
        self.server.setToolTip("От сервера зависит, когда начинается новый день: в 04:00 по времени сервера")
        self.server.currentIndexChanged.connect(self._on_server)
        head.addWidget(self.server)
        lay.addLayout(head)

        self.days = Segmented(list(farming.WEEKDAYS_SHORT), self._day)
        self.days.changed.connect(self._on_day)
        lay.addWidget(self.days)

        split = QSplitter(Qt.Orientation.Horizontal)
        split.setHandleWidth(14)
        lay.addWidget(split, 1)
        left_scroll, self.left = scroll_host(10)
        split.addWidget(left_scroll)

        side, side_lay = card(16, 10)
        side_lay.addWidget(label("Смола на весь план", "h2"))
        resin_scroll, resin_lay = scroll_host(8)
        inputs = QGridLayout()
        inputs.setHorizontalSpacing(10)
        inputs.setVerticalSpacing(6)
        inputs.setColumnStretch(0, 1)
        self.resin_inputs = {}
        for row, (attr, text, hi, tip) in enumerate((
            ("resin_per_day", "Смолы в день", 2000,
             "Сколько смолы вы тратите за день. Сама она восстанавливается на 180 в сутки,\n"
             "остальное - хрупкая смола, покупка за камни истока и награды"),
            ("resin_now", "Оригинальной сейчас", 2000, "Сколько оригинальной смолы у вас прямо сейчас"),
            ("condensed_resin", "Густой, шт.", farming.CONDENSED_MAX,
             "Уже сделанная густая смола: по 60, тратится только на подземелья и цветы,\n"
             "за проход берёт 3 награды. На боссов её потратить нельзя"),
            ("fragile_resin", "Хрупкой и мимолётной, шт.", 999, "Каждая восстанавливает 60 оригинальной смолы"),
        )):
            spin = SpinBox(20 if attr == "resin_per_day" else 0, hi)
            spin.setSingleStep(10 if hi >= 1000 else 1)
            spin.setFixedWidth(90)
            spin.setValue(getattr(state, attr))
            spin.setToolTip(tip)
            spin.valueChanged.connect(lambda value, attr=attr: self._on_resin_input(attr, value))
            name = label(text, "muted")
            name.setToolTip(tip)
            inputs.addWidget(name, row, 0)
            inputs.addWidget(spin, row, 1)
            self.resin_inputs[attr] = spin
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

    # --- день и сервер

    def _update_subtitle(self):
        name = farming.WEEKDAYS[self._day].capitalize()
        when = " (сегодня)" if self._day == self._today else ""
        server = farming.SERVERS.get(self.state.server, farming.SERVERS[farming.DEFAULT_SERVER])[0]
        self.subtitle.setText(f"{name}{when} · сервер {server}: что открыто и чего не хватает по плану")
        for i in range(7):
            self.days.group.button(i).setToolTip("Сегодня" if i == self._today else farming.WEEKDAYS[i].capitalize())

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

    def _on_resin_input(self, attr: str, value: int):
        setattr(self.state, attr, value)
        self._reschedule()
        self.changed.emit()

    # --- данные

    def set_result(self, result: AllocationResult):
        self._result = result
        self._plan = farming.farm_tasks(self.gd, result, self.state.allow_craft)
        self._reschedule()

    def _reschedule(self):
        if self._plan is None:
            return
        st = self.state
        farming.schedule(self._plan, st.resin_per_day, self._today,
                         st.resin_now + st.fragile_resin * farming.FRAGILE_RESIN, st.condensed_resin)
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
        resin = f"{fmt_int(task.resin)} смолы"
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
                                        material_tooltip(self.gd, mid), "не хватает", RED))
        v.addWidget(chips)
        if names := self._names(task.uids):
            v.addWidget(ElidedLabel(f"Для: {names}", "faint"))
        row.setToolTip(f"{title}\n{subtitle}")
        return row

    def _domain_texts(self, task: FarmTask) -> tuple[str, str]:
        top = self.gd.material(self.gd.family(task.family)[-1])
        domain = self.gd.domains.get(task.key)
        if domain is None:
            return top.name, f"{KIND_TITLES[task.kind]} · {top.weekdays}"
        where = ", ".join(x for x in (domain.place, domain.region) if x)
        return domain.name, f"{top.name} · {where}"

    def _fill_days(self):
        clear_layout(self.left)
        plan = self._plan
        if plan is None or self._result is None:
            self.left.addStretch(1)
            return
        if not self._result.entries:
            self._empty("Нет целей в расчёте", "Добавьте персонажей или оружие на экране «План».")
            self.left.addStretch(1)
            return

        self._day_plan(plan)
        today = plan.domains_on(self._day)
        self._section("Подземелья", "в воскресенье открыты все" if self._day != 6 else "сегодня открыты все")
        if today:
            for task in today:
                title, subtitle = self._domain_texts(task)
                self.left.addWidget(self._task_card(task, title, subtitle, self.gd.family(task.family)[-1]))
        else:
            self._empty("В этот день из подземелий ничего не нужно",
                        "Книги и материалы оружия, которых не хватает, падают в другие дни - они ниже."
                        if plan.of(TALENT) or plan.of(WEAPON) else "Книг и материалов оружия на план хватает.")

        weekly = plan.of(WEEKLY)
        self._section("Еженедельные боссы", "каждого - раз в неделю, три первых - за 30 смолы")
        if weekly:
            for task in weekly:
                boss = self.gd.bosses.get(task.key)
                first = min(task.missing, key=lambda m: self.gd.material(m).sort_key)
                title = boss.name if boss else "Еженедельный босс из беты"
                if boss is None:
                    subtitle = "Какой босс - станет известно ближе к выходу"
                elif self.state.allow_craft:
                    subtitle = "Выпадает случайный из трёх материалов, лишнее меняется Сном мечты"
                else:
                    subtitle = "Выпадает случайный из трёх материалов"
                self.left.addWidget(self._task_card(task, title, subtitle, first))
        else:
            self._empty("Материалов еженедельных боссов хватает", "")

        later = [t for t in plan.of(TALENT) + plan.of(WEAPON) if t not in today]
        if later:
            self._section("В другие дни")
            for task in later:
                self.left.addWidget(self._later_row(task))
        self.left.addStretch(1)

    def _task_title(self, task: FarmTask) -> str:
        if task.kind in (TALENT, WEAPON):
            return self._domain_texts(task)[0]
        if task.kind in (BOSS, WEEKLY):
            if boss := self.gd.bosses.get(task.key):
                return boss.name
            return "Еженедельный босс из беты" if task.kind == WEEKLY else self.gd.material(next(iter(task.missing))).name
        return KIND_TITLES[task.kind]

    def _task_icon(self, task: FarmTask) -> int:
        if task.kind in (TALENT, WEAPON):
            return self.gd.family(task.family)[-1]
        if task.missing:
            return min(task.missing, key=lambda m: self.gd.material(m).sort_key)
        return KIND_ICONS[task.kind]

    def _day_plan(self, plan: ResinPlan):
        """Что делать в выбранный день по раскладке: куда и сколько заходов."""
        offset = (self._day - self._today) % 7
        when = ("сегодня", "завтра")[offset] if offset < 2 else WEEKDAYS_ACC[self._day]
        day = plan.log[offset] if offset < len(plan.log) else None
        self._section(f"План на {when}", f"{fmt_int(day.total)} смолы" if day and day.total else "")
        if day is None:
            self._empty("По плану смола к этому дню уже не понадобится", "")
            return
        if not day.runs:
            self._empty("В этот день тратить смолу некуда",
                        "Сделайте из неё густую про запас: нужные подземелья откроются в другие дни.")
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
            texts.addWidget(ElidedLabel(KIND_TITLES[task.kind], "faint"))
            row.addLayout(texts, 1)
            if task.kind in farming.CONDENSED_OK:
                what = passes_text(n)
                note = f"{fmt_int(n)} {plural(n, 'награда', 'награды', 'наград')}"
            elif task.kind == BOSS:
                what, note = f"{fmt_int(n)} {plural(n, 'раз', 'раза', 'раз')}", "по 40 смолы"
            else:
                what, note = "1 раз", f"за {fmt_int(day.resin[i])} смолы"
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
        tip = "\n".join(f"{self.gd.material(m).name}: не хватает {fmt_int(c)}" for m, c in task.missing.items())
        if names := self._names(task.uids):
            tip += f"\n\nДля: {names}"
        row.setToolTip(tip)
        return row

    # --- правая колонка: смола

    def _fill_resin(self):
        lay = self.side
        clear_layout(lay)
        plan = self._plan
        if plan is None or not plan.tasks:
            done = plan is not None and bool(self._result and self._result.entries)
            lay.addWidget(label("Смола не нужна" if done else "-", "metricValue"))
            if done:
                lay.addWidget(label("Всё, что добывается смолой, на план уже есть.", "muted", wrap=True))
            lay.addStretch(1)
            return

        weeks = f"{fmt_int(plan.weeks)} {plural(plan.weeks, 'неделя', 'недели', 'недель')}"
        if plan.days:
            lay.addWidget(label(f"≈ {fmt_int(plan.days)} {plural(plan.days, 'день', 'дня', 'дней')}", "metricValue"))
            caption = f"{fmt_int(plan.days_resin)} смолы при {fmt_int(plan.resin_per_day)} в день"
            if plan.stock:
                caption += f", из них {fmt_int(plan.stock)} из запаса"
            lay.addWidget(label(caption, "muted", wrap=True))
            per_day = plan.resin_per_day // farming.DOMAIN_RESIN
            lay.addWidget(label(f"Каждый день - {fmt_int(per_day)} {plural(per_day, 'награда', 'награды', 'наград')} "
                                f"в подземельях и цветах: {passes_text(per_day)}.", "faint", wrap=True))
            plain = -(-max(0, plan.days_resin - plan.stock) // plan.resin_per_day)
            if plan.days > plain:
                lay.addWidget(label(f"Дольше, чем {fmt_int(plain)} {plural(plain, 'день', 'дня', 'дней')}: нужные "
                                    "подземелья открыты не каждый день.", "faint", wrap=True))
            if plan.total_days > plan.days:
                lay.addWidget(label(f"Еженедельные боссы займут не меньше: {weeks}. Каждого можно бить раз в неделю.",
                                    "faint", wrap=True))
        else:
            lay.addWidget(label(f"≈ {weeks}", "metricValue"))
            lay.addWidget(label(f"Только еженедельные боссы: {fmt_int(plan.resin)} смолы, каждого - раз в неделю.",
                                "muted", wrap=True))
        lay.addSpacing(6)

        for kind in (TALENT, WEAPON, BOSS, WEEKLY, WEALTH, REVELATION):
            tasks = plan.of(kind)
            if not tasks:
                continue
            runs = plan.runs(kind)
            tip = ""
            if kind == WEALTH:
                sub = f"{fmt_int(tasks[0].amount)} моры"
                tip = f"Не хватает моры: {fmt_int(self._result.missing.get(MORA, 0))}"
                if plan.craft_mora:
                    tip += f"\nНа алхимию из того, что нафармите: {fmt_int(plan.craft_mora)}"
                if plan.run_mora:
                    tip += f"\nВыпадет в подземельях и с боссов: −{fmt_int(plan.run_mora)}"
            elif kind == REVELATION:
                sub = f"{fmt_int(tasks[0].amount)} опыта персонажа"
            elif kind == WEEKLY:
                sub = f"{len(tasks)} {plural(len(tasks), 'босс', 'босса', 'боссов')}, раз в неделю"
            elif kind == BOSS:
                sub = f"{len(tasks)} {plural(len(tasks), 'босс', 'босса', 'боссов')}"
            else:
                sub = f"{len(tasks)} {plural(len(tasks), 'подземелье', 'подземелья', 'подземелий')}"
            row = self._resin_row(KIND_ICONS[kind], KIND_TITLES[kind], sub, runs_text(runs, kind),
                                  f"{fmt_int(plan.resin_of(kind))} смолы")
            if kind in farming.CONDENSED_OK:
                tip = (tip + "\n\n" if tip else "") + "\n".join(
                    f"{self._task_title(t)}: {runs_text(t.runs)}, {passes_text(t.runs)}" for t in tasks)
            row.setToolTip(tip or f"{KIND_TITLES[kind]}: {sub}")
            lay.addWidget(row)

        notes = []
        if plan.skipped:
            n = len(plan.skipped)
            notes.append(f"Смолой не добыть {n} {plural(n, 'материал', 'материала', 'материалов')}: враги, диковинки, "
                         "камни возвышения. Список - в «Распределение» → «Фарм».")
        if plan.skipped_exp:
            notes.append("Опыт оружия (руда усиления) за смолу не падает.")
        notes.append("Забег - одна награда за 20 смолы. Густой смолой за проход берётся 3 награды, за 40 смолы - 2: "
                     "проходов меньше, а смолы столько же. Густую нельзя тратить на боссов, зато в неё можно "
                     "отложить смолу до дня, когда откроется нужное подземелье.")
        notes.append("Оценка по средним выпадениям на 8 уровне мира, подземелья IV ступени"
                     + (", с алхимией 3 → 1 и Сном мечты." if self.state.allow_craft else ", без алхимии.")
                     + " Мора, которая выпадет попутно, вычтена.")
        lay.addSpacing(4)
        for text in notes:
            lay.addWidget(label(text, "faint", wrap=True))
        lay.addStretch(1)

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
