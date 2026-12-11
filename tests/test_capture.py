"""Импорт из игры без игры: разбор событий помощника, коды ошибок, остановка и результат."""

import os
import shutil
import subprocess
import sys
import tempfile
import time
import unittest
from pathlib import Path

from vesper import capture
from vesper.gamedata import MORA, GameData
from vesper.good_import import apply_good, parse_good
from vesper.storage import UserState

GD = GameData.load()
FAKE = Path(__file__).with_name("fake_capture.py")


class PopenProcess:
    def __init__(self, popen: subprocess.Popen):
        self.popen = popen

    def poll(self):
        return self.popen.poll()

    def close(self):
        if self.popen.poll() is None:
            self.popen.kill()
        self.popen.wait()


def fake_launcher(mode: str):
    def launch(exe, args, hwnd):
        env = dict(os.environ, FAKE_CAPTURE=mode)
        return PopenProcess(subprocess.Popen([sys.executable, str(FAKE), *args], env=env))
    return launch


def plain_launcher(exe, args, hwnd):
    """Настоящий помощник, но без UAC: так проверяется протокол на собранном exe."""
    return PopenProcess(subprocess.Popen([str(exe), *args], creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0)))


def wait_exit(run: capture.CaptureRun, timeout: float = 30) -> int:
    deadline = time.monotonic() + timeout
    while (code := run.exit_code()) is None:
        if time.monotonic() > deadline:
            raise AssertionError("помощник не завершился")
        run.poll()
        time.sleep(0.05)
    run.poll()
    return code


class CaptureRunTest(unittest.TestCase):
    def make_run(self, mode: str, **kwargs) -> capture.CaptureRun:
        run = capture.CaptureRun(FAKE, launcher=fake_launcher(mode), **kwargs)
        self.addCleanup(run.cleanup)
        return run

    def test_success_gives_good_with_mora(self):
        run = self.make_run("ok")
        run.start()
        self.assertEqual(wait_exit(run), capture.DONE)
        self.assertIsNone(capture.explain(capture.DONE, run))
        names = [e["event"] for e in run.events]
        self.assertEqual(names[:3], ["started", "capturing", "traffic"])
        self.assertIn("mora", names)
        self.assertEqual(names[-1], "exit")

        imp = parse_good(GD, run.result())
        self.assertEqual(imp.source, "Vesper")
        self.assertEqual(imp.materials[MORA], 4_200_000)
        self.assertEqual(imp.skipped_materials, ["999999"])  # не материал прокачки
        state = UserState(inventory={MORA: 1})
        report = apply_good(GD, state, imp)
        self.assertFalse(report.kept_mora)
        self.assertEqual(state.inventory[MORA], 4_200_000)

    def test_relogin_is_explained(self):
        run = self.make_run("relogin")
        run.start()
        code = wait_exit(run)
        self.assertEqual(code, capture.NEED_RELOGIN)
        self.assertTrue(run.saw("need_relogin"))
        self.assertIsNone(run.result())
        self.assertIn("закройте игру целиком", capture.explain(code, run).text)

    def test_stop_file_cancels_quietly(self):
        run = self.make_run("wait_stop")
        run.start()
        time.sleep(0.3)
        self.assertIsNone(run.exit_code())
        run.stop()
        self.assertEqual(wait_exit(run), capture.CANCELLED)
        self.assertIsNone(capture.explain(capture.CANCELLED, run))

    def test_watch_gives_several_results_until_stop(self):
        run = self.make_run("watch", watch=True)
        run.start()
        deadline = time.monotonic() + 15
        while sum(e["event"] == "done" for e in run.events) < 2:
            self.assertLess(time.monotonic(), deadline, "второго результата нет")
            self.assertIsNone(run.exit_code(), "в режиме наблюдения помощник не выходит сам")
            run.poll()
            time.sleep(0.05)
        self.assertEqual([e["n"] for e in run.events if e["event"] == "done"], [1, 2])
        self.assertEqual(parse_good(GD, run.result()).characters["ganyu"].level, 90)
        self.assertIsNone(run.exit_code())
        run.stop()
        self.assertEqual(wait_exit(run), capture.CANCELLED)

    def test_partial_line_waits_for_newline(self):
        run = self.make_run("crash")
        run.start()
        self.assertEqual(wait_exit(run), 1)
        self.assertEqual([e["event"] for e in run.events], ["started", "capturing"])
        self.assertIn("1", capture.explain(1, run).text)

    def test_args_and_cleanup(self):
        run = capture.CaptureRun(FAKE, disable_rsc=True, timeout=42, launcher=fake_launcher("ok"))
        args = run.args()
        self.assertIn("--disable-rsc", args)
        self.assertEqual(args[args.index("--timeout") + 1], "42")
        self.assertEqual(args[args.index("--parent-pid") + 1], str(os.getpid()))
        plain = capture.CaptureRun(FAKE, disable_rsc=False)
        self.assertNotIn("--disable-rsc", plain.args())
        self.assertNotIn("--watch", plain.args())
        watch = capture.CaptureRun(FAKE, watch=True)
        self.assertIn("--watch", watch.args())
        self.assertNotIn("--timeout", watch.args())  # наблюдение без таймаута
        for r in (run, plain, watch):
            r.cleanup()
            self.assertFalse(r.dir.exists())

    @unittest.skipUnless(sys.platform == "win32", "права NTFS")
    def test_workdir_keeps_inherited_user_access(self):
        """Файлы помощника с правами администратора принадлежат группе «Администраторы». Читать их
        Vesper может, только если у самого пользователя есть доступ к папке по наследству, а не
        через «Права владельца», как у tempfile.mkdtemp в Python 3.13+."""
        run = capture.CaptureRun(FAKE)
        self.addCleanup(run.cleanup)
        acl = subprocess.run(["icacls", str(run.dir)], capture_output=True, text=True).stdout
        acl = acl.replace(str(run.dir), "")  # в пути тоже бывает имя пользователя
        # у самого пользователя (а не у «Прав владельца») есть доступ, и он переходит на файлы внутри
        user_lines = [line for line in acl.splitlines() if os.environ["USERNAME"].lower() in line.lower()]
        self.assertTrue(user_lines, acl)
        self.assertTrue(any("(OI)" in line for line in user_lines), acl)

    def test_every_error_code_has_text(self):
        for code in (capture.NOT_ADMIN, capture.CAPTURE_FAILED, capture.NO_GAME, capture.NEED_RELOGIN,
                     capture.NO_DATA, capture.NO_TRAFFIC, capture.PACKET_LOSS, capture.INTERNAL, 77):
            failure = capture.explain(code)
            self.assertTrue(failure.title and failure.text, code)
            self.assertNotIn("\u2014", failure.title + failure.text)  # только короткое тире
        self.assertIn("VPN", capture.explain(capture.NO_TRAFFIC).text)
        self.assertIn("RSC", capture.explain(capture.PACKET_LOSS).text)

    def test_parse_events_skips_garbage(self):
        events = capture.parse_events('{"event": "a"}\nnot json\n[1]\n{"no": 1}\n{"event": "b", "count": 3}\n')
        self.assertEqual([e["event"] for e in events], ["a", "b"])


class GoodByIdTest(unittest.TestCase):
    def test_material_ids_win_over_names(self):
        data = {"format": "GOOD", "source": "Vesper", "materials": {"HerosWit": 1},
                "materialIds": {"104003": 77, "abc": 5}}
        imp = parse_good(GD, data)
        self.assertEqual(imp.materials, {104003: 77})
        self.assertEqual(imp.skipped_materials, ["abc"])


@unittest.skipUnless(sys.platform == "win32" and capture.find_helper(), "помощник не собран")
class RealHelperTest(unittest.TestCase):
    """Собранный vesper-capture.exe без UAC: без прав выходит с кодом 10, с правами (как в CI) ждёт игру."""

    def test_protocol_with_real_binary(self):
        workdir = Path(tempfile.mkdtemp(prefix="vesper-capture-test-"))
        self.addCleanup(shutil.rmtree, workdir, True)
        run = capture.CaptureRun(capture.find_helper(), timeout=3, disable_rsc=False,
                                 launcher=plain_launcher, workdir=workdir)
        run.start()
        code = wait_exit(run, timeout=60)
        self.assertIn(code, (capture.NOT_ADMIN, capture.CAPTURE_FAILED, capture.NO_GAME))
        self.assertEqual(run.events[0]["event"], "started")
        self.assertEqual(run.events[-1], {**run.events[-1], "event": "exit", "code": code})
        if code == capture.NOT_ADMIN:
            self.assertTrue(run.saw("error"))
        self.assertIsNone(run.result())


if __name__ == "__main__":
    unittest.main()
