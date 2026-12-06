import re
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
INSTALLER = ROOT / "installer"
ISS = INSTALLER / "Vesper.iss"
ISS_FILES = sorted(INSTALLER.rglob("*.iss"))
ART = INSTALLER / "art"
# картинки установщика (tools/installer_art.py): языковые лежат как <имя>.ru.png и <имя>.en.png
ART_LANG = ["bg_main", "bg_done"] + [f"slide{i}" for i in range(1, 7)]
ART_COMMON = ["bg_plain", "bg_params", "btn_main", "btn_main_hover", "btn_params", "btn_params_hover", "btn_done",
              "btn_done_hover", "btn_prep", "btn_prep_hover", "toggle_on", "toggle_off", "seg_ru", "seg_en",
              "dot_on", "dot_off", "bar_track", "bar_fill"]


def section(text: str, name: str) -> str:
    """Текст секции [name] до следующей секции."""
    m = re.search(rf"^\[{re.escape(name)}\][ \t]*\r?$(.*?)(?=^\[\w+\][ \t]*\r?$|\Z)", text, re.M | re.S)
    return m.group(1) if m else ""


class InstallerScriptTest(unittest.TestCase):
    def setUp(self):
        self.text = ISS.read_bytes().decode("utf-8-sig")
        self.all_text = "\n".join(f.read_bytes().decode("utf-8-sig") for f in ISS_FILES)

    def test_no_control_characters(self):
        # так однажды сломался путь к помощнику: "\t", "\r" и "\v" из пути превратились в символы
        for f in ISS_FILES:
            for n, line in enumerate(f.read_bytes().decode("utf-8-sig").split("\n"), 1):
                line = line.removesuffix("\r")
                self.assertFalse(re.search(r"[\x00-\x08\x0b-\x1f]", line),
                                 f"управляющий символ в {f.name}:{n}: {line!r}")

    def test_encoding(self):
        # Inno Setup читает сценарии как UTF-8 только с BOM, а концы строк в installer/ - CRLF
        for f in ISS_FILES:
            data = f.read_bytes()
            self.assertTrue(data.startswith(b"\xef\xbb\xbf"), f"{f.name}: нет BOM")
            self.assertNotRegex(data, rb"(?<!\r)\n", f"{f.name}: есть концы строк без CR")

    def test_no_long_dashes(self):
        for f in ISS_FILES:
            text = f.read_bytes().decode("utf-8-sig")
            self.assertNotIn("\u2014", text, f.name)
            self.assertNotIn("\u2013", text, f.name)

    def test_custom_messages_pairs(self):
        # каждый текст на экране есть на обоих языках
        names = re.findall(r"^(ru|en)\.(\w+)=", section(self.text, "CustomMessages"), re.M)
        ru = {n for lang, n in names if lang == "ru"}
        en = {n for lang, n in names if lang == "en"}
        self.assertTrue(ru)
        self.assertEqual(ru, en)

    def test_kept_behaviour(self):
        # тихое обновление из программы, язык программы и установка без прав администратора
        for s in ("function IsRelaunch", "{param:relaunch|0}", "--language={language}", "CloseApplications=yes",
                  "PrivilegesRequired=lowest", "AppId={{0A11E2A9-6E83-440E-8589-07619AD0AF1B}"):
            self.assertIn(s, self.all_text)

    def test_russian_titles_without_long_dash(self):
        # в Russian.isl из Inno в этих заголовках длинное тире, переопределяем
        messages = section(self.text, "Messages")
        self.assertIn("ru.SetupWindowTitle=Установка - %1", messages)
        self.assertIn("ru.UninstallAppFullTitle=Деинсталляция - %1", messages)

    def test_setup_directives(self):
        for s in ("WizardStyle=modern dark hidebevels", "WizardBackColor=#0f1117", "ShowLanguageDialog=no",
                  "PrivilegesRequiredOverridesAllowed=commandline", "DisableWelcomePage=yes", "DisableDirPage=yes",
                  "DisableReadyPage=yes", '#include "ui\winapi.iss"'):
            self.assertIn(s, self.text)
        langs = re.findall(r'^Name: "(\w+)"', section(self.text, "Languages"), re.M)
        self.assertEqual(langs, ["en", "ru"])  # английский первым: им становится любой язык системы, кроме русского

    def test_art_present(self):
        for name in ART_COMMON:
            self.assertTrue((ART / f"{name}.png").is_file(), name)
        for name in ART_LANG:
            for lang in ("ru", "en"):
                self.assertTrue((ART / f"{name}.{lang}.png").is_file(), f"{name}.{lang}")
        self.assertTrue((ART / "layout.iss").is_file())

    def test_helper_path(self):
        self.assertIn(r'Source: "..\capture\target\release\vesper-capture.exe"', self.text)
