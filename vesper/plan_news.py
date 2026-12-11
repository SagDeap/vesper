"""Плашка «по делу» для живого склада: что важного для плана принесла пачка изменений из игры.

Пачка приходит на каждый подобранный цветок, и плашка на каждую раздражала бы. Поэтому сравниваем
распределение до пачки и после и говорим только о том, что меняет планы на фарм: на цель хватает всего,
хватает на следующий шаг (уровень, талант), забегов стало меньше, материал плана закрыт, герой из плана
прокачан. Всё остальное меняется тихо. Без Qt, чтобы проверять тестами.
"""

from __future__ import annotations

import dataclasses

from . import farming
from .allocate import AllocationResult, allocate
from .auto_import import level_text, plan_progress, plan_signature, progress_change
from .calc import LEVEL_CAPS, TALENT_CAPS, Requirements, ascension_phase
from .farming import BOSS, TALENT, WEAPON, WEEKLY, FarmTask
from .gamedata import CHARACTER_EXP_ITEMS, MORA, WEAPON_EXP_ITEMS, GameData
from .i18n import N_, plural, tr
from .storage import PlanEntry, UserState, requirements_for

# Дорожки таланта в тексте «хватает на навык до 9»
TRACKS = (N_("атаку"), N_("навык"), N_("взрыв"))
# У каких задач фарма говорим «осталось N забегов». Цветы богатства и откровения не берём: мора капает
# с любого врага, и число прыгало бы на обычной прогулке. Их закрытие и так попадёт в «хватает на весь план».
RUN_KINDS = (TALENT, WEAPON, BOSS, WEEKLY)
EXP_NAMES = {"character": N_("Опыт персонажа"), "weapon": N_("Опыт оружия")}

Position = tuple[int, bool]  # уровень и «возвышен»
Above = list[tuple[str, Requirements]]


def _data(gd: GameData, e: PlanEntry):
    return (gd.characters if e.kind == "character" else gd.weapons)[e.key]


def level_steps(gd: GameData, e: PlanEntry) -> list[Position]:
    """Пороги возвышения строго между текущим и целевым положением, потом сама цель."""
    max_phase = _data(gd, e).max_phase
    cur, tgt = (e.cur_level, e.cur_ascended), (e.tgt_level, e.tgt_ascended)
    steps = [(cap, False) for cap in LEVEL_CAPS[:max_phase + 1] if cur < (cap, False) < tgt]
    return steps + [tgt] if tgt > cur else steps


def talent_steps(gd: GameData, e: PlanEntry, i: int) -> list[int]:
    """Следующие уровни таланта до цели, но не выше, чем игра даст на нынешнем возвышении."""
    cur, tgt = e.talents[i]
    cap = TALENT_CAPS[ascension_phase(e.cur_level, e.cur_ascended, _data(gd, e).max_phase)]
    return list(range(cur + 1, min(tgt, cap) + 1))


def _cut(e: PlanEntry, level: Position | None = None, talent: tuple[int, int] | None = None) -> PlanEntry:
    """Цель, урезанная до одного шага одной дорожки: остальные дорожки остаются на текущем уровне."""
    tgt_level, tgt_ascended = level or (e.cur_level, e.cur_ascended)
    talents = [[cur, cur] for cur, _ in e.talents]
    if talent is not None:
        i, k = talent
        talents[i] = [e.talents[i][0], k]
    return dataclasses.replace(e, tgt_level=tgt_level, tgt_ascended=tgt_ascended, talents=talents)


def _affordable(gd: GameData, state: UserState, above: Above, e: PlanEntry) -> bool:
    """Как в «Распределении»: цели выше по приоритету забирают своё первыми."""
    result = allocate(gd, state.inventory, above + [(e.uid, requirements_for(gd, e))], state.allow_craft)
    return result.entry(e.uid).complete


def _reach(gd: GameData, state: UserState, above: Above, e: PlanEntry) -> dict:
    """Докуда хватает по каждой дорожке: шаги подряд от текущего, пока шаг по карману."""
    reach: dict = {}
    pos = (e.cur_level, e.cur_ascended)
    for step in level_steps(gd, e):
        if not _affordable(gd, state, above, _cut(e, level=step)):
            break
        pos = step
    reach["level"] = pos
    if e.kind == "character":
        for i in range(len(e.talents)):
            got = e.talents[i][0]
            for k in talent_steps(gd, e, i):
                if not _affordable(gd, state, above, _cut(e, talent=(i, k))):
                    break
                got = k
            reach[i] = got
    return reach


def _reaches(gd: GameData, state: UserState, uids: set[str]) -> dict[str, dict]:
    out, above = {}, []
    for e in (e for e in state.plan if e.enabled):
        if e.uid in uids:
            out[e.uid] = _reach(gd, state, above, e)
        above.append((e.uid, requirements_for(gd, e)))
    return out


def _allocation(gd: GameData, state: UserState) -> AllocationResult:
    reqs = [(e.uid, requirements_for(gd, e)) for e in state.plan if e.enabled]
    return allocate(gd, state.inventory, reqs, state.allow_craft)


def _task_key(task: FarmTask) -> tuple:
    return (task.kind, task.family) if task.kind in (TALENT, WEAPON) else (task.kind, task.key)


def _task_name(gd: GameData, task: FarmTask) -> str:
    """Как на «Сегодня»: подземелье или босс, а если их нет в базе (бета) - материал."""
    if task.kind in (TALENT, WEAPON):
        domain = gd.domains.get(task.key)
        return domain.name if domain else gd.material(gd.family(task.family)[-1]).name
    boss = gd.bosses.get(task.key)
    return boss.name if boss else gd.material(min(task.missing, key=lambda m: gd.material(m).sort_key)).name


def _plan_materials(gd: GameData, state: UserState) -> set[int]:
    """Всё, от чего зависит распределение: материалы целей с цепочками крафта, книги опыта, руда и мора."""
    mids = {MORA, *(m for m, _ in CHARACTER_EXP_ITEMS), *(m for m, _ in WEAPON_EXP_ITEMS)}
    for e in state.plan:
        if e.enabled:
            for mid in requirements_for(gd, e).materials:
                mids.update(gd.family(mid))
    return mids


def _untouched(gd: GameData, before: UserState, after: UserState) -> bool:
    """Пачка не тронула ни целей, ни их материалов: новостей быть не может. Это почти каждая пачка на прогулке."""
    if plan_signature(before) != plan_signature(after) or before.allow_craft != after.allow_craft:
        return False
    return all(before.inventory.get(m, 0) == after.inventory.get(m, 0) for m in _plan_materials(gd, after))


def plan_news(gd: GameData, before: UserState, after: UserState) -> list[str]:
    """Новости для плашки по порядку: вся цель, шаг, меньше забегов, материал закрыт, прокачка."""
    if _untouched(gd, before, after):
        return []
    old_result, new_result = _allocation(gd, before), _allocation(gd, after)
    entries = [e for e in after.plan if e.enabled]
    old_entries = {e.uid for e in before.plan if e.enabled}

    goals, steps = [], []
    open_uids = set()
    for e in entries:
        old, new = old_result.entry(e.uid), new_result.entry(e.uid)
        if e.uid not in old_entries or old is None or new is None or old.complete:
            continue
        if new.complete:
            goals.append(tr("{name} - хватает на всю цель", name=_data(gd, e).name))
        else:
            open_uids.add(e.uid)
    if open_uids:
        old_reach, new_reach = _reaches(gd, before, open_uids), _reaches(gd, after, open_uids)
        for e in entries:
            if e.uid not in open_uids:
                continue
            name = _data(gd, e).name
            old, new = old_reach[e.uid], new_reach[e.uid]
            if new["level"] > old["level"] and new["level"] > (e.cur_level, e.cur_ascended):
                steps.append(tr("{name} - хватает на уровень {level}", name=name, level=level_text(*new["level"])))
            for i, track in enumerate(TRACKS):
                if i in new and new[i] > old[i] and new[i] > e.talents[i][0]:
                    steps.append(tr("{name} - хватает на {talent} до {level}", name=name, talent=tr(track),
                                    level=new[i]))

    old_tasks = {_task_key(t): t for t in farming.farm_tasks(gd, old_result, before.allow_craft).tasks}
    runs = []
    for task in farming.farm_tasks(gd, new_result, after.allow_craft).tasks:
        old = old_tasks.get(_task_key(task))
        if task.kind in RUN_KINDS and old is not None and 0 < task.runs < old.runs:
            runs.append(plural(task.runs, "{name} - остался {n} забег|{name} - осталось {n} забега|"
                                          "{name} - осталось {n} забегов", name=_task_name(gd, task)))

    closed = [tr("{name} - хватает на весь план", name=gd.material(mid).name)
              for mid in sorted(old_result.missing, key=lambda m: gd.material(m).sort_key)
              if old_result.missing[mid] > 0 and not new_result.missing.get(mid)]
    closed += [tr("{name} - хватает на весь план", name=tr(text)) for kind, text in EXP_NAMES.items()
               if old_result.missing_exp.get(kind) and not new_result.missing_exp.get(kind)]

    progress_before = plan_progress(before)
    progress = [text for e in entries if e.uid in progress_before
                and (text := progress_change(gd, e, progress_before[e.uid]))]
    return goals + steps + runs + closed + progress


def news_text(news: list[str]) -> str:
    """Две первые новости через запятую, остальные - «и ещё N»."""
    text = ", ".join(news[:2])
    if len(news) > 2:
        text += " " + tr("и ещё {n}", n=len(news) - 2)
    return text
