"""Автоимпорт: помощник захвата работает в фоне, пока открыт Vesper, и каждый вход в мир применяется
как ручной импорт. Здесь всё без Qt: запуск и опрос помощника, строка статуса и сводка изменений.

Помощник запускается с --watch (capture/README.md): после каждого входа он заново пишет result.json
и выдаёт событие done с номером захвата. Новый номер - значит, пора применить файл.
"""

from __future__ import annotations

import time
from dataclasses import dataclass
from datetime import datetime
from pathlib import Path

from . import capture
from .gamedata import MORA, GameData
from .i18n import N_, fmt_short, plural, tr
from .storage import PlanEntry, UserState

OFF, STARTING, WAITING, READING, PROBLEM, FAILED = "off", "starting", "waiting", "reading", "problem", "failed"


@dataclass
class WatchStatus:
    kind: str
    text: str  # коротко, для строки под тумблером
    detail: str = ""  # подробно, для подсказки


def watch_status(events: list[dict]) -> WatchStatus:
    """Что показать, пока помощник работает. Проблема держится, пока её не снимет следующее событие:
    новый вход снимает «перезайдите» и «не прочиталось», появившийся трафик - «трафика не видно»."""
    if not any(e["event"] == "capturing" for e in events):
        return WatchStatus(STARTING, tr("запускаю захват…"))
    reading, problem, loss = False, "", False
    for e in events:
        name = e["event"]
        if name in ("login", "decrypted"):
            reading, problem = True, ""
        elif name == "done":
            reading, problem = False, ""
        elif name == "no_data":
            reading, problem, loss = False, name, bool(e.get("packet_loss"))
        elif name in ("need_relogin", "no_traffic"):
            problem = name
        elif name in ("traffic", "game_closed") and problem == "no_traffic":
            problem = ""
    if problem == "need_relogin":
        return WatchStatus(PROBLEM, tr("перезапустите игру"),
                           tr("Vesper не застал первый вход в мир после запуска игры, а ключ шифрования игра получает "
                              "только при нём. Перезаход через меню Паймон не поможет: закройте игру целиком "
                              "и запустите снова, данные подтянутся сами."))
    if problem == "no_data":
        hint = tr(" Ещё Windows теряла пакеты, это тоже могло помешать.") if loss else ""
        return WatchStatus(PROBLEM, tr("данные не прочитались"),
                           tr("Вход в игру видно, а склад прочитать не вышло. Скорее всего, игра обновилась и "
                              "помощнику нужно обновление. Vesper попробует снова при следующем входе.") + hint)
    if problem == "no_traffic":
        return WatchStatus(PROBLEM, tr("трафика игры не видно"),
                           tr("Игра запущена, но её пакеты до сетевой карты не доходят. Почти всегда это VPN "
                              "или прокси: выключите его или уберите из него GenshinImpact.exe."))
    if reading:
        return WatchStatus(READING, tr("читаю данные…"))
    return WatchStatus(WAITING, tr("ждёт входа в мир"))


class AutoImport:
    """Помощник в режиме наблюдения. Один на главное окно и живёт, пока открыт Vesper."""

    def __init__(self, helper: Path | None, launcher: capture.Launcher | None = None):
        self.helper = helper
        self.launcher = launcher
        self.run: capture.CaptureRun | None = None
        self.failure: capture.Failure | None = None  # не запустился или упал; сам не перезапускаемся
        self.updated_at: datetime | None = None
        self._leaving: list[capture.CaptureRun] = []  # остановленные, ждут выхода
        self._pending = False  # просили запустить, пока старый помощник ещё выходит
        self._last_n = 0

    @property
    def running(self) -> bool:
        return self.run is not None

    @property
    def active(self) -> bool:
        """Работает или вот-вот запустится: второй захват (ручной импорт) сейчас запускать нельзя."""
        return self.run is not None or self._pending

    @property
    def idle(self) -> bool:
        """Не работает, не запускается и не ждёт выхода старого помощника: опрашивать больше нечего."""
        self._reap()
        return self.run is None and not self._leaving and not self._pending

    def start(self, hwnd: int = 0) -> bool:
        """Запуск через UAC. Отказ или ошибка запуска попадают в failure. Если прежний помощник ещё
        не вышел, запуск откладывается до его выхода (два PktMon разом не работают)."""
        if self.run is not None or self.helper is None:
            return False
        self.failure = None
        self._reap()
        if self._leaving:
            self._pending = True
            return False
        self._pending = False
        run = capture.CaptureRun(self.helper, launcher=self.launcher, watch=True)
        try:
            run.start(hwnd)
        except capture.CaptureDeclined:
            self.failure = capture.explain(capture.NOT_ADMIN)
        except OSError as exc:
            self.failure = capture.Failure(tr("Помощник не запустился"), str(exc))
        if self.failure is not None:
            run.cleanup()
            return False
        self.run, self._last_n = run, 0
        return True

    def stop(self) -> None:
        self._pending = False
        self.failure = None
        if self.run is not None:
            self.run.stop()
            self._leaving.append(self.run)
            self.run = None

    def poll(self, hwnd: int = 0) -> dict | None:
        """Свежий результат, если с прошлого раза был новый вход в мир. Если их было несколько,
        в файле уже последний."""
        self._reap()
        if self._pending and not self._leaving:
            self.start(hwnd)
        run = self.run
        if run is None:
            return None
        run.poll()
        code = run.exit_code()
        if code is not None:
            run.poll()  # события, дописанные перед выходом
        result = None
        last = max((e.get("n", 0) for e in run.events if e["event"] == "done"), default=0)
        if last > self._last_n:
            self._last_n = last
            result = run.result()
            if result is not None:
                self.updated_at = datetime.now()
        if code is not None:  # остановленные уже в _leaving, так что любой выход здесь - неожиданный
            self.failure = capture.explain(code, run) or capture.Failure(
                tr("Помощник завершился с ошибкой"),
                tr("Код выхода {code}. Журнал лежит в cache/capture.log.", code=code))
            run.cleanup()
            self.run = None
        return result

    def status(self) -> WatchStatus:
        if self.failure is not None:
            return WatchStatus(FAILED, self.failure.title, self.failure.text)
        if self.run is None:
            return WatchStatus(STARTING, tr("запускаю захват…")) if self._pending else WatchStatus(OFF, "")
        return watch_status(self.run.events)

    def shutdown(self, wait: float = 3.0) -> None:
        """Vesper закрывается: просим помощника выйти (он вернёт RSC) и недолго ждём."""
        self.stop()
        deadline = time.monotonic() + wait
        while self._leaving and time.monotonic() < deadline:
            self._reap()
            time.sleep(0.1)
        for run in self._leaving:  # не дождались: помощник выйдет сам, когда закроется Vesper (--parent-pid)
            run.cleanup()
        self._leaving.clear()

    def _reap(self) -> None:
        for run in [r for r in self._leaving if r.exit_code() is not None]:
            run.cleanup()
            self._leaving.remove(run)


# --- сводка изменений для плашки

Progress = tuple[int, bool, tuple[int, ...]]


def _progress(e: PlanEntry) -> Progress:
    return e.cur_level, e.cur_ascended, tuple(t[0] for t in e.talents)


def plan_progress(state: UserState) -> dict[str, Progress]:
    """Текущие уровень, возвышение и таланты целей плана: снимок до применения импорта."""
    return {e.uid: _progress(e) for e in state.plan}


def level_text(level: int, ascended: bool) -> str:
    return f"{level}+" if ascended else str(level)


def progress_change(gd: GameData, entry: PlanEntry, old: Progress) -> str | None:
    """«Гань Юй 80 → 90» или «Гань Юй: таланты 6/8/9 → 6/8/10». None - не поменялось."""
    new = _progress(entry)
    if old == new:
        return None
    name = (gd.characters if entry.kind == "character" else gd.weapons)[entry.key].name
    if old[:2] != new[:2]:
        return tr("{name} {old} → {new}", name=name, old=level_text(*old[:2]), new=level_text(*new[:2]))
    return tr("{name}: таланты {old} → {new}", name=name, old="/".join(map(str, old[2])),
              new="/".join(map(str, new[2])))


def resin_counts(state: UserState) -> tuple[int, int]:
    """Хрупкая и мимолётная смола: снимок до применения импорта."""
    return state.fragile_resin, state.transient_resin


def summarize(gd: GameData, inventory_before: dict[int, int], plan_before: dict[str, Progress],
              state: UserState, resin_before: tuple[int, int] | None = None) -> str:
    """«12 материалов, мора +120 тыс., Гань Юй 80 → 90». Пустая строка - ничего не поменялось."""
    after = state.inventory
    parts = []
    changed = sum(1 for mid in (inventory_before.keys() | after.keys()) - {MORA}
                  if inventory_before.get(mid, 0) != after.get(mid, 0))
    if changed:
        parts.append(plural(changed, "{n} материал|{n} материала|{n} материалов"))
    delta = after.get(MORA, 0) - inventory_before.get(MORA, 0)
    if delta:
        parts.append(tr("мора {delta}", delta=("+" if delta > 0 else "-") + fmt_short(abs(delta))))
    if resin_before is not None:
        for text, old, new in zip((N_("хрупкая смола {old} → {new}"), N_("мимолётная смола {old} → {new}")),
                                  resin_before, resin_counts(state)):
            if old != new:
                parts.append(tr(text, old=old, new=new))
    names = [text for e in state.plan if e.uid in plan_before
             and (text := progress_change(gd, e, plan_before[e.uid]))]
    parts += names[:2]
    if len(names) > 2:
        parts.append(tr("и ещё {n}", n=len(names) - 2))
    return ", ".join(parts)
