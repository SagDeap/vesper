"""Автоимпорт без игры и без окна: статус по событиям, запуск и опрос поддельного помощника, сводка."""

import time
import unittest
from datetime import datetime, timedelta

from tests.test_capture import FAKE, fake_launcher
from vesper import auto_import, capture
from vesper.auto_import import (FAILED, LIVE, LOST, OFF, PROBLEM, READING, STARTING, WAITING, AutoImport,
                                 WatchTracker, plan_signature, updated_ago, watch_status)
from vesper.gamedata import MORA, GameData
from vesper.good_import import apply_good, parse_good
from vesper.i18n import fmt_short
from vesper.storage import PlanEntry, UserState

GD = GameData.load()


def ev(*names: str, **data) -> list[dict]:
    return [{"event": name, **data} for name in names]


class WatchStatusTest(unittest.TestCase):
    def test_starting_until_capturing(self):
        self.assertEqual(watch_status(ev("started")).kind, STARTING)
        self.assertEqual(watch_status(ev("started", "capturing")).kind, WAITING)

    def test_reading_after_login_and_live_after_done(self):
        events = ev("started", "capturing", "traffic", "login")
        self.assertEqual(watch_status(events).kind, READING)
        self.assertEqual(watch_status(events + ev("items", "done")).kind, LIVE)

    def test_live_after_done_and_lost(self):
        events = ev("capturing", "login") + [{"event": "done", "n": 1}]
        status = watch_status(events)
        self.assertEqual((status.kind, status.text), (LIVE, "склад живой"))
        self.assertIn("Правки склада руками заменит игра", status.detail)
        self.assertEqual(watch_status(events + [{"event": "live", "n": 2}]).kind, LIVE)
        lost = watch_status(events + ev("live_lost"))
        self.assertEqual((lost.kind, lost.text), (LOST, "склад мог отстать"))
        self.assertIn("Паймон", lost.detail)
        self.assertEqual(watch_status(events + ev("live_lost", "login")).kind, READING)

    def test_game_closed_ends_live(self):
        events = ev("capturing", "login") + [{"event": "done", "n": 1}]
        self.assertEqual(watch_status(events + ev("game_closed")).kind, WAITING)
        self.assertEqual(watch_status(events + ev("live_lost", "game_closed")).kind, WAITING)

    def test_tracker_in_chunks_equals_all_at_once(self):
        events = (ev("started", "capturing", "traffic", "login") + [{"event": "done", "n": 1}]
                  + [{"event": "live", "n": n} for n in range(2, 6)] + ev("game_closed", "login")
                  + [{"event": "done", "n": 6}, {"event": "live", "n": 7}] + ev("live_lost"))
        whole = WatchTracker()
        whole.update(events)
        chunks = WatchTracker()
        for i in range(0, len(events), 3):
            chunks.update(events[i:i + 3])
        self.assertEqual(chunks.status(), whole.status())
        self.assertEqual((chunks.last_n, chunks.last_login_n), (whole.last_n, whole.last_login_n))
        self.assertEqual((whole.last_n, whole.last_login_n, whole.status().kind), (7, 6, LOST))

    def test_updated_ago(self):
        at = datetime(2026, 12, 11, 14, 5)
        self.assertEqual(updated_ago(at, at + timedelta(seconds=3)), "обновлён только что")
        self.assertEqual(updated_ago(at, at + timedelta(seconds=12)), "обновлён 12 с назад")
        self.assertEqual(updated_ago(at, at + timedelta(minutes=5, seconds=40)), "обновлён 5 мин назад")
        self.assertEqual(updated_ago(at, at + timedelta(hours=2)), "обновлён в 14:05")

    def test_plan_signature_ignores_inventory(self):
        state = UserState(inventory={104003: 5}, plan=[PlanEntry(kind="character", key="ganyu")])
        before = plan_signature(state)
        state.inventory[104003] = 50
        self.assertEqual(plan_signature(state), before)
        state.plan[0].talents[1][0] = 2
        self.assertNotEqual(plan_signature(state), before)

    def test_relogin_until_new_login(self):
        events = ev("capturing", "traffic", "need_relogin")
        status = watch_status(events)
        self.assertEqual(status.kind, PROBLEM)
        self.assertIn("закройте игру целиком", status.detail)
        self.assertEqual(watch_status(events + ev("login")).kind, READING)

    def test_no_data_mentions_packet_loss_only_when_lost(self):
        events = ev("capturing", "login")
        lost = watch_status(events + ev("no_data", packet_loss=True))
        self.assertEqual(lost.kind, PROBLEM)
        self.assertIn("теряла пакеты", lost.detail)
        self.assertNotIn("теряла пакеты", watch_status(events + ev("no_data", packet_loss=False)).detail)
        self.assertEqual(watch_status(events + ev("no_data", "login")).kind, READING)

    def test_no_traffic_clears_when_packets_appear(self):
        events = ev("capturing", "game_started", "no_traffic")
        status = watch_status(events)
        self.assertEqual(status.kind, PROBLEM)
        self.assertIn("VPN", status.detail)
        self.assertEqual(watch_status(events + ev("traffic")).kind, WAITING)
        self.assertEqual(watch_status(events + ev("game_closed")).kind, WAITING)

    def test_texts_use_short_dash_only(self):
        for events in (ev("capturing", "need_relogin"), ev("capturing", "no_data", packet_loss=True),
                       ev("capturing", "no_traffic")):
            status = watch_status(events)
            self.assertNotIn("\u2014", status.text + status.detail)


def poll_until(test: unittest.TestCase, ai: AutoImport, check, timeout: float = 15) -> list[dict]:
    """Опрашивает, как таймер окна, пока check() не станет истинным. Возвращает пришедшие результаты."""
    results = []
    deadline = time.monotonic() + timeout
    while not check(results):
        test.assertLess(time.monotonic(), deadline, "не дождались")
        if (result := ai.poll()) is not None:
            results.append(result)
        time.sleep(0.02)
    return results


class AutoImportTest(unittest.TestCase):
    def make(self, mode: str, launcher=None) -> AutoImport:
        ai = AutoImport(FAKE, launcher or fake_launcher(mode))
        self.addCleanup(ai.shutdown, 10)
        return ai

    def test_every_login_gives_result_until_stop(self):
        ai = self.make("watch")
        self.assertEqual(ai.status().kind, OFF)
        self.assertTrue(ai.start())
        results = poll_until(self, ai, lambda r: r and r[-1].data["characters"][0]["level"] == 90)
        self.assertIn(len(results), (1, 2))  # если оба входа успели до опроса, в файле уже второй
        self.assertFalse(any(r.live for r in results), "это входы, а не живые пачки")
        self.assertIsNotNone(ai.updated_at)
        self.assertTrue(ai.running, "в режиме наблюдения помощник не выходит сам")
        self.assertEqual(ai.status().kind, LIVE)
        workdir = ai.run.dir
        ai.stop()
        self.assertEqual(ai.status().kind, OFF)
        ai.shutdown(10)
        self.assertFalse(workdir.exists())

    def test_live_update_is_marked_live(self):
        ai = self.make("watch_live")
        ai.start()
        results = poll_until(self, ai, lambda r: len(r) == 2)
        self.assertEqual([r.live for r in results], [False, True])
        self.assertEqual(results[1].data["materialIds"]["104003"], 150)
        poll_until(self, ai, lambda _: ai.status().kind == LOST)

    def test_unreadable_result_is_read_again(self):
        """Файл теперь переписывается часто, и чтение на Windows может сорваться: вход не должен потеряться."""
        ai = self.make("watch_live")
        ai.start()
        real, calls = ai.run.result, []

        def flaky():
            calls.append(1)
            return None if len(calls) == 1 else real()

        ai.run.result = flaky
        first = poll_until(self, ai, bool)[0]
        self.assertGreater(len(calls), 1)
        self.assertFalse(first.live, "вход пришёл бы живой пачкой")
        self.assertEqual(first.data["materialIds"]["104003"], 120)

    def test_no_data_is_a_problem_not_a_failure(self):
        ai = self.make("watch_no_data")
        ai.start()
        poll_until(self, ai, lambda _: ai.status().kind == PROBLEM)
        self.assertTrue(ai.running)
        self.assertIsNone(ai.failure)

    def test_crash_is_shown_and_not_restarted(self):
        launches = []

        def launch(exe, args, hwnd):
            launches.append(args)
            return fake_launcher("watch_crash")(exe, args, hwnd)

        ai = self.make("", launch)
        ai.start()
        poll_until(self, ai, lambda _: not ai.running)
        status = ai.status()
        self.assertEqual(status.kind, FAILED)
        self.assertEqual(status.text, capture.explain(capture.CAPTURE_FAILED).title)
        for _ in range(5):
            ai.poll()
        self.assertEqual(len(launches), 1)

    def test_declined_uac_stays_failed(self):
        def declined(exe, args, hwnd):
            raise capture.CaptureDeclined()

        ai = self.make("", declined)
        self.assertFalse(ai.start())
        self.assertFalse(ai.running)
        self.assertEqual(ai.status().kind, FAILED)
        self.assertEqual(ai.status().text, capture.explain(capture.NOT_ADMIN).title)
        self.assertIsNone(ai.poll())
        self.assertEqual(ai.status().kind, FAILED, "сам UAC не повторяем")

    def test_restart_waits_for_old_helper(self):
        procs = []

        def launch(exe, args, hwnd):
            self.assertTrue(all(p.popen.poll() is not None for p in procs), "старый помощник ещё работает")
            procs.append(fake_launcher("watch")(exe, args, hwnd))
            return procs[-1]

        ai = self.make("", launch)
        ai.start()
        poll_until(self, ai, bool)
        ai.stop()
        ai.start()  # выключили и сразу включили
        self.assertTrue(ai.active, "ручной захват сейчас запускать нельзя")
        poll_until(self, ai, lambda _: ai.running)
        self.assertEqual(len(procs), 2)

    def test_helper_missing(self):
        ai = AutoImport(None)
        self.assertFalse(ai.start())
        self.assertEqual(ai.status().kind, OFF)


class SummaryTest(unittest.TestCase):
    def setUp(self):
        self.ganyu = PlanEntry(kind="character", key="ganyu", cur_level=80, cur_ascended=True,
                               talents=[[6, 10], [8, 10], [9, 10]])
        self.bow = PlanEntry(kind="weapon", key="amosbow", cur_level=70, owner=self.ganyu.uid)
        self.state = UserState(inventory={MORA: 4_200_000, 104003: 120, 104002: 5},
                               plan=[self.ganyu, self.bow])

    def summary(self, change) -> str:
        inventory, progress = dict(self.state.inventory), auto_import.plan_progress(self.state)
        change()
        return auto_import.summarize(GD, inventory, progress, self.state)

    def test_nothing_changed(self):
        self.assertEqual(self.summary(lambda: None), "")

    def test_materials_mora_and_levels(self):
        def change():
            self.state.inventory.update({104003: 20, MORA: 4_320_000})
            self.state.inventory.pop(104002)
            self.ganyu.cur_level, self.ganyu.cur_ascended = 90, False

        text = self.summary(change)
        name = GD.characters["ganyu"].name
        self.assertEqual(text, f"2 материала, мора +{fmt_short(120_000)}, {name} 80+ → 90")

    def test_mora_down_and_talents(self):
        def change():
            self.state.inventory[MORA] = 4_000_000
            self.ganyu.talents[2][0] = 10

        name = GD.characters["ganyu"].name
        self.assertEqual(self.summary(change), f"мора -{fmt_short(200_000)}, {name}: таланты 6/8/9 → 6/8/10")

    def test_resin(self):
        inventory, progress = dict(self.state.inventory), auto_import.plan_progress(self.state)
        resin = auto_import.resin_counts(self.state)
        self.state.fragile_resin, self.state.transient_resin = 3, 0
        text = auto_import.summarize(GD, inventory, progress, self.state, resin)
        self.assertEqual(text, "хрупкая смола 0 → 3")

    def test_at_most_two_names(self):
        extra = [PlanEntry(kind="character", key=key, cur_level=20) for key in ("jean", "candace")]
        self.state.plan += extra

        def change():
            for e in self.state.plan:
                e.cur_level += 10

        text = self.summary(change)
        self.assertTrue(text.endswith(", и ещё 2"), text)
        self.assertEqual(text.count("→"), 2)

    def test_real_import_is_summarized(self):
        """Тот же путь, что у окна: снимок, apply_good, сводка."""
        result = {"format": "GOOD", "source": "Vesper", "materialIds": {"104003": 20, "202": 4_320_000},
                  "characters": [{"key": "Ganyu", "level": 90, "ascension": 6,
                                  "talent": {"auto": 6, "skill": 8, "burst": 9}}]}
        text = self.summary(lambda: apply_good(GD, self.state, parse_good(GD, result)))
        self.assertIn("2 материала", text)  # книг стало меньше, а лишние обнулились
        self.assertIn(f"мора +{fmt_short(120_000)}", text)
        self.assertIn("→ 90", text)


if __name__ == "__main__":
    unittest.main()
