import hashlib
import tempfile
import unittest
from pathlib import Path
from unittest import mock

from vesper import app_update
from vesper.app_update import INSTALLER, PORTABLE, Asset


def release_json(tag="v1.2.0", **extra):
    data = {
        "tag_name": tag,
        "body": "Что нового",
        "html_url": "https://github.com/SagDeap/vesper-app/releases/tag/" + tag,
        "assets": [
            {"name": f"VesperSetup-{tag[1:]}.exe", "browser_download_url": "https://x/setup.exe", "size": 10,
             "digest": "sha256:" + "a" * 64},
            {"name": f"Vesper-{tag[1:]}-portable.exe", "browser_download_url": "https://x/portable.exe", "size": 20},
            {"name": "Vesper.exe", "browser_download_url": "https://x/Vesper.exe", "size": 30},
        ],
    }
    data.update(extra)
    return data


class VersionTest(unittest.TestCase):
    def test_parse(self):
        self.assertEqual(app_update.parse_version("v1.2.3"), (1, 2, 3))
        self.assertEqual(app_update.parse_version("1.2"), (1, 2, 0))
        self.assertIsNone(app_update.parse_version("v1.2.3-beta"))
        self.assertIsNone(app_update.parse_version("latest"))

    def test_newer(self):
        self.assertTrue(app_update.is_newer("v1.1.1", "1.1.0"))
        self.assertTrue(app_update.is_newer("v1.10.0", "1.9.9"))
        self.assertFalse(app_update.is_newer("v1.1", "1.1.0"))
        self.assertFalse(app_update.is_newer("v1.0.9", "1.1.0"))
        self.assertFalse(app_update.is_newer("nightly", "1.1.0"))


class ReleaseTest(unittest.TestCase):
    def test_assets(self):
        rel = app_update.parse_release(release_json())
        self.assertEqual(rel.version, "1.2.0")
        self.assertEqual(rel.assets[INSTALLER].name, "VesperSetup-1.2.0.exe")
        self.assertEqual(rel.assets[INSTALLER].sha256, "a" * 64)
        self.assertEqual(rel.assets[PORTABLE].size, 20)
        self.assertEqual(rel.assets[PORTABLE].sha256, "")
        self.assertEqual(len(rel.assets), 2)

    def test_notes_by_language(self):
        rel = app_update.parse_release(release_json(body="## Что нового\n\n- Сегодня\n<!-- en -->\n## What's new\n\n- Today"))
        self.assertEqual(rel.notes_for("ru"), "## Что нового\n\n- Сегодня")
        self.assertEqual(rel.notes_for("en"), "## What's new\n\n- Today")
        # без английской части показываем то, что есть
        self.assertEqual(app_update.parse_release(release_json()).notes_for("en"), "Что нового")

    def test_skip_drafts_and_prereleases(self):
        self.assertIsNone(app_update.parse_release(release_json(draft=True)))
        self.assertIsNone(app_update.parse_release(release_json(prerelease=True)))
        self.assertIsNone(app_update.parse_release({"tag_name": "weird"}))


class FileCheckTest(unittest.TestCase):
    def setUp(self):
        self.dir = Path(tempfile.mkdtemp())
        self.file = self.dir / "VesperSetup-1.2.0.exe"
        self.file.write_bytes(b"0123456789")

    def test_ok(self):
        digest = hashlib.sha256(b"0123456789").hexdigest()
        self.assertIsNone(app_update.check_file(self.file, Asset("x", "u", 10, digest)))
        self.assertIsNone(app_update.check_file(self.file, Asset("x", "u")))  # без размера и суммы не придираемся

    def test_bad(self):
        self.assertIn("не полностью", app_update.check_file(self.file, Asset("x", "u", 11)))
        self.assertIn("контрольная сумма", app_update.check_file(self.file, Asset("x", "u", 10, "b" * 64)))


class CleanupTest(unittest.TestCase):
    def setUp(self):
        self.dir = Path(tempfile.mkdtemp())
        self.current = self.dir / "Vesper-1.2.0-portable.exe"
        self.old = self.dir / "Vesper-1.1.0-portable.exe"
        for p in (self.current, self.old):
            p.write_bytes(b"exe")

    def test_safe(self):
        self.assertTrue(app_update.safe_to_remove(self.old, self.current))
        self.assertFalse(app_update.safe_to_remove(self.current, self.current))  # не себя
        other = self.dir / "notes.txt"
        other.write_text("x")
        self.assertFalse(app_update.safe_to_remove(other, self.current))  # не чужие файлы
        stranger = self.dir / "game.exe"
        stranger.write_bytes(b"x")
        self.assertFalse(app_update.safe_to_remove(stranger, self.current))
        elsewhere = Path(tempfile.mkdtemp()) / "Vesper.exe"
        elsewhere.write_bytes(b"x")
        self.assertFalse(app_update.safe_to_remove(elsewhere, self.current))  # только из той же папки

    def test_remove_when_free(self):
        app_update._remove_when_free(self.old, attempts=1, delay=0)
        self.assertFalse(self.old.exists())

    def test_cleanup_arg(self):
        with mock.patch.object(app_update.sys, "executable", str(self.current)):
            with mock.patch.object(app_update, "_remove_when_free") as remove:
                app_update.cleanup_old(["Vesper.exe", app_update.CLEANUP_ARG, str(self.old)])
                for t in app_update.threading.enumerate():
                    if t is not app_update.threading.current_thread() and t.daemon:
                        t.join(1)
                remove.assert_called_once()
                remove.reset_mock()
                app_update.cleanup_old(["Vesper.exe", app_update.CLEANUP_ARG, str(self.current)])
                remove.assert_not_called()


class KindTest(unittest.TestCase):
    def test_kinds(self):
        folder = Path(tempfile.mkdtemp())
        with mock.patch.object(app_update, "FROZEN", False):
            self.assertIsNone(app_update.install_kind())
        with mock.patch.object(app_update, "FROZEN", True), mock.patch.object(app_update, "INSTALL_DIR", folder):
            self.assertEqual(app_update.install_kind(), PORTABLE)
            (folder / "unins000.exe").write_bytes(b"x")
            self.assertEqual(app_update.install_kind(), INSTALLER)

    def test_download_path(self):
        folder = Path(tempfile.mkdtemp())
        asset = Asset("Vesper-1.2.0-portable.exe", "u")
        with mock.patch.object(app_update, "INSTALL_DIR", folder), mock.patch.object(app_update, "APP_DIR", folder):
            self.assertEqual(app_update.download_path(PORTABLE, asset), folder / asset.name)
        with mock.patch.object(app_update, "INSTALL_DIR", folder), \
                mock.patch.object(app_update, "APP_DIR", Path(tempfile.mkdtemp())):
            self.assertIsNone(app_update.download_path(PORTABLE, asset))  # папка с exe только для чтения
        self.assertIsNone(app_update.download_path(None, asset))
        self.assertEqual(app_update.download_path(INSTALLER, Asset("VesperSetup-1.2.0.exe", "u")).name,
                         "VesperSetup-1.2.0.exe")


if __name__ == "__main__":
    unittest.main()
