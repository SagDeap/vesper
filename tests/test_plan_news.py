"""Плашка «по делу» для живого склада: какие новости для плана даёт пачка изменений из игры. Без Qt."""

import copy
import dataclasses
import math
import unittest
from unittest import mock

from vesper import plan_news as plan_news_module
from vesper.gamedata import CHARACTER_EXP_ITEMS, MORA, GameData
from vesper.plan_news import news_text, plan_news
from vesper.storage import PlanEntry, UserState, requirements_for

GD = GameData.load()


def stock_for(entry: PlanEntry) -> dict[int, int]:
    """Склад ровно на цель: материалы, мора и опыт самыми крупными книгами."""
    req = requirements_for(GD, entry)
    stock = {mid: n for mid, n in req.materials.items() if n > 0}
    if req.exp:
        book, exp = CHARACTER_EXP_ITEMS[0]
        stock[book] = stock.get(book, 0) + math.ceil(req.exp / exp)
    return stock


def of_group(stock: dict[int, int], group: str) -> int:
    return next(mid for mid in sorted(stock) if GD.material(mid).group == group)


def without_one(stock: dict[int, int], mid: int) -> dict[int, int]:
    return {**stock, mid: stock[mid] - 1}


class PlanNewsTest(unittest.TestCase):
    def setUp(self):
        self.ganyu = PlanEntry(kind="character", key="ganyu", cur_level=80, cur_ascended=True,
                               talents=[[6, 10], [8, 10], [6, 10]])
        self.name = GD.characters["ganyu"].name
        self.state = UserState(plan=[self.ganyu])

    def news(self, before: dict[int, int], after: dict[int, int], change=None) -> list[str]:
        old, new = copy.deepcopy(self.state), copy.deepcopy(self.state)
        old.inventory, new.inventory = dict(before), dict(after)
        if change:
            change(new)
        return plan_news(GD, old, new)

    def step(self, entry: PlanEntry, **target) -> PlanEntry:
        """Цель, урезанная до шага: по умолчанию все дорожки на текущем уровне."""
        base = dict(tgt_level=entry.cur_level, tgt_ascended=entry.cur_ascended,
                    talents=[[cur, cur] for cur, _ in entry.talents])
        return dataclasses.replace(entry, **{**base, **target})

    def test_quiet_when_nothing_for_plan_changed(self):
        needed = {m for mid in requirements_for(GD, self.ganyu).materials for m in GD.family(mid)}
        unused = next(mid for mid in sorted(GD.materials) if mid not in needed and GD.material(mid).group != "mora_exp")
        self.assertEqual(self.news({}, {unused: 100}), [])

    def test_batch_without_plan_materials_skips_allocation(self):
        """Цветок не из плана - самая частая пачка: на неё не считаем распределение вовсе."""
        needed = {m for mid in requirements_for(GD, self.ganyu).materials for m in GD.family(mid)}
        unused = next(mid for mid in sorted(GD.materials) if mid not in needed and GD.material(mid).group != "mora_exp")
        with mock.patch.object(plan_news_module, "allocate", wraps=plan_news_module.allocate) as spy:
            self.assertEqual(self.news({unused: 1}, {unused: 2}), [])
        self.assertEqual(spy.call_count, 0)

    def test_step_talent(self):
        full = stock_for(self.step(self.ganyu, talents=[[6, 6], [8, 9], [6, 6]]))
        news = self.news(without_one(full, of_group(full, "book")), full)
        self.assertIn(f"{self.name} - хватает на навык до 9", news)

    def test_step_level(self):
        self.ganyu.cur_level, self.ganyu.cur_ascended = 60, False
        self.ganyu.talents = [[1, 1], [1, 1], [1, 1]]
        full = stock_for(self.step(self.ganyu, tgt_level=70, tgt_ascended=False))
        news = self.news(without_one(full, of_group(full, "local")), full)
        self.assertIn(f"{self.name} - хватает на уровень 70", news)

    def test_whole_goal_replaces_steps(self):
        self.ganyu.tgt_level, self.ganyu.tgt_ascended = 80, True
        self.ganyu.talents = [[8, 9], [8, 9], [8, 9]]
        full = stock_for(self.ganyu)
        news = self.news(without_one(full, of_group(full, "book")), full)
        self.assertEqual([n for n in news if n.startswith(self.name)], [f"{self.name} - хватает на всю цель"])
        self.assertEqual(news[0], f"{self.name} - хватает на всю цель")

    def test_priority_first(self):
        low = dataclasses.replace(self.ganyu, uid="low", talents=[[6, 6], [8, 9], [6, 6]])
        self.ganyu.talents = [[8, 9], [6, 6], [6, 6]]
        self.state.plan.append(low)
        full = stock_for(self.step(self.ganyu, talents=[[8, 9], [6, 6], [6, 6]]))
        news = self.news(without_one(full, of_group(full, "book")), full)
        self.assertIn(f"{self.name} - хватает на атаку до 9", news)
        self.assertNotIn(f"{self.name} - хватает на навык до 9", news, "книги забрала цель выше")

    def test_talent_steps_capped_by_ascension(self):
        self.ganyu.cur_level, self.ganyu.cur_ascended = 70, False  # фаза 4: таланты не выше 6
        self.ganyu.talents = [[1, 1], [4, 10], [1, 1]]
        full = stock_for(self.step(self.ganyu, talents=[[1, 1], [4, 9], [1, 1]]))
        news = self.news({}, full)
        self.assertIn(f"{self.name} - хватает на навык до 6", news)
        self.assertNotIn(f"{self.name} - хватает на навык до 9", news)

    def test_runs_countdown_domain_not_ley_lines(self):
        self.ganyu.cur_level, self.ganyu.cur_ascended = 1, False
        self.ganyu.talents = [[1, 10], [1, 10], [1, 10]]
        gold = of_group(stock_for(self.step(self.ganyu, talents=[[8, 9], [1, 1], [1, 1]])), "book")
        domain = GD.domains[GD.material(gold).domain].name
        news = self.news({}, {gold: 30})
        self.assertTrue(any(n.startswith(f"{domain} - остал") for n in news), news)
        self.assertFalse(any("забег" in n for n in self.news({}, {MORA: 100_000})), "мора с врагов - не повод")

    def test_material_closed(self):
        self.ganyu.tgt_level, self.ganyu.tgt_ascended = 80, True
        self.ganyu.talents = [[8, 9], [6, 6], [6, 6]]
        need = stock_for(self.ganyu)
        gold = of_group(need, "book")
        domain = GD.domains[GD.material(gold).domain].name
        news = self.news({}, {gold: need[gold]})
        self.assertIn(f"{GD.material(gold).name} - хватает на весь план", news)
        self.assertFalse(any(n.startswith(domain) for n in news), "забегов не осталось - это не «осталось 0»")

    def test_progress_like_summary(self):
        def level_up(state):
            state.plan[0].talents[1][0] = 9

        # талант подняли: материалы на шаг ушли со склада, а нужно плану ровно на столько же меньше
        news = self.news(stock_for(self.step(self.ganyu, talents=[[6, 6], [8, 9], [6, 6]])), {}, level_up)
        self.assertEqual(news, [f"{self.name}: таланты 6/8/6 → 6/9/6"])

    def test_disabled_entries_ignored(self):
        self.ganyu.enabled = False
        full = stock_for(self.step(self.ganyu, talents=[[6, 6], [8, 9], [6, 6]]))
        self.assertEqual(self.news({}, full), [])

    def test_news_text_two_and_more(self):
        self.assertEqual(news_text([]), "")
        self.assertEqual(news_text(["a"]), "a")
        self.assertEqual(news_text(["a", "b", "c"]), "a, b и ещё 1")


if __name__ == "__main__":
    unittest.main()
