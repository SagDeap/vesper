import re
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
ISS = ROOT / "installer" / "Vesper.iss"


class InstallerScriptTest(unittest.TestCase):
    def setUp(self):
        self.text = ISS.read_bytes().decode("utf-8-sig")

    def test_no_control_characters(self):
        # так однажды сломался путь к помощнику: "\t", "\r" и "\v" из пути превратились в символы
        for n, line in enumerate(self.text.split("\n"), 1):
            line = line.removesuffix("\r")
            self.assertFalse(re.search(r"[\x00-\x08\x0b-\x1f]", line), f"управляющий символ в строке {n}: {line!r}")

    def test_helper_path(self):
        self.assertIn(r'Source: "..\capture\target\release\vesper-capture.exe"', self.text)
