"""Перевод интерфейса: всё переведено, поля совпадают, русских строк в обход tr() нет, числа по правилам языка."""

import ast
import json
import re
import string
import tempfile
import unittest
from pathlib import Path
from unittest import mock

from vesper import gamedata, i18n
from vesper.gamedata import GameData
from vesper.i18n import EN, RU, fmt_int, fmt_short, plural, tr
from vesper.i18n_en import EN_TEXTS
from vesper.storage import UserState

ROOT = Path(__file__).resolve().parent.parent
PACKAGE = ROOT / "vesper"
CYRILLIC = re.compile("[А-Яа-яЁё]")
MARKERS = {"tr", "N_", "plural"}

# Русские строки в коде, которые не текст интерфейса (файл, строка)
NOT_UI = {
    ("updater.py", "Даника"): "BETA_NAMES_RU: русские имена беты - данные, а не интерфейс",
    ("updater.py", "Царица (Анастасия)"): "то же",
    ("updater.py", "Путешественник ("): "русское имя Путешественника в базе, английское лежит рядом",
    ("updater.py", "Обновить игровую базу Vesper"): "консольная утилита для мейнтейнеров (tools/build_data.py)",
    ("updater.py", "перекачать genshin-db, даже если версия та же"): "то же",
    ("updater.py", "Бета-персонажи:"): "то же",
    ("updater.py", "Бета-оружие:"): "то же",
    ("pickers.py", "ё"): "ключ сортировки русских имён: «Ё» рядом с «Е»",
    ("pickers.py", "е"): "то же",
}


def _sources() -> list[Path]:
    """Все модули программы, кроме самого перевода (там самоназвания языков и русские «тыс.», «млн»)."""
    return [p for p in sorted(PACKAGE.rglob("*.py")) if not p.name.startswith("i18n")]


def _marked(tree: ast.AST) -> list[tuple[str, ast.Call]]:
    """Вызовы tr/N_/plural со строкой-ключом: (имя функции, вызов)."""
    calls = []
    for node in ast.walk(tree):
        if isinstance(node, ast.Call) and isinstance(node.func, ast.Name) and node.func.id in MARKERS:
            calls.append((node.func.id, node))
    return calls


def _key(name: str, call: ast.Call) -> ast.expr | None:
    args = call.args[1:2] if name == "plural" else call.args[:1]
    return args[0] if args else None


def _fields(text: str) -> set[str]:
    return {f for _, f, _, _ in string.Formatter().parse(text) if f is not None}


class TranslationsTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.keys: dict[str, str] = {}  # ключ -> где встретился
        cls.plurals: set[str] = set()
        cls.stray: list[str] = []
        for path in _sources():
            tree = ast.parse(path.read_text(encoding="utf-8"))
            inside: set[int] = set()
            for name, call in _marked(tree):
                key = _key(name, call)
                if isinstance(key, ast.Constant) and isinstance(key.value, str):
                    cls.keys.setdefault(key.value, f"{path.name}:{call.lineno}")
                    if name == "plural":
                        cls.plurals.add(key.value)
                if key is not None:
                    inside.update(id(n) for n in ast.walk(key))
            for node in ast.walk(tree):  # докстринги и строки-комментарии не в счёт
                if isinstance(node, ast.Expr) and isinstance(node.value, ast.Constant):
                    inside.add(id(node.value))
            for node in ast.walk(tree):
                if (isinstance(node, ast.Constant) and isinstance(node.value, str) and CYRILLIC.search(node.value)
                        and id(node) not in inside and (path.name, node.value) not in NOT_UI):
                    cls.stray.append(f"{path.relative_to(ROOT)}:{node.lineno}: {node.value[:70]!r}")

    def test_everything_translated(self):
        missing = [f"{where}: {key!r}" for key, where in self.keys.items() if key not in EN_TEXTS]
        self.assertEqual(missing, [], "нет английского перевода (добавьте в vesper/i18n_en.py)")

    def test_no_russian_outside_tr(self):
        self.assertEqual(self.stray, [], "русский текст в обход tr(): оберните его или добавьте в NOT_UI с причиной")

    def test_no_unused_translations(self):
        unused = [key for key in EN_TEXTS if key not in self.keys]
        self.assertEqual(unused, [], "перевод строк, которых в коде больше нет")

    def test_fields_match(self):
        for key, text in EN_TEXTS.items():
            if key in self.plurals:
                ru, en = key.split("|"), text.split("|")
                self.assertEqual((len(ru), len(en)), (3, 2), f"формы: русских 3, английских 2: {key!r}")
                for form in ru + en:
                    self.assertEqual(_fields(form), _fields(ru[0]), f"поля в форме {form!r}")
            else:
                self.assertEqual(_fields(text), _fields(key), f"поля в переводе {key!r}")

    def test_english_is_english(self):
        for key, text in EN_TEXTS.items():
            self.assertFalse(CYRILLIC.search(text), f"кириллица в переводе {key!r}")
            self.assertNotIn("\u2014", text)
            self.assertNotIn("\u2013", text)


class LanguageTest(unittest.TestCase):
    def tearDown(self):
        i18n.set_language(RU)

    def test_tr(self):
        self.assertEqual(tr("Сохранено"), "Сохранено")
        self.assertEqual(tr("Нужно: {n}", n=5), "Нужно: 5")
        i18n.set_language(EN)
        self.assertEqual(tr("Сохранено"), "Saved")
        self.assertEqual(tr("Нужно: {n}", n=5), "Needed: 5")
        self.assertEqual(tr("строка без перевода"), "строка без перевода")  # лучше по-русски, чем пусто

    def test_numbers(self):
        self.assertEqual(fmt_int(12345), "12\u00a0345")
        self.assertEqual(fmt_short(420_500), "420\u00a0тыс.")
        self.assertEqual(fmt_short(2_090_000), "2,09\u00a0млн")
        self.assertEqual(fmt_short(3_000_000), "3\u00a0млн")
        i18n.set_language(EN)
        self.assertEqual(fmt_int(12345), "12,345")
        self.assertEqual(fmt_short(99_999), "99,999")
        self.assertEqual(fmt_short(420_500), "420k")
        self.assertEqual(fmt_short(2_090_000), "2.09M")
        self.assertEqual(i18n.fmt_float(2.5), "2.5")

    def test_plural(self):
        forms = "{n} день|{n} дня|{n} дней"
        self.assertEqual([plural(n, forms) for n in (1, 2, 5, 11, 21, 22, 112, 1000)],
                         ["1 день", "2 дня", "5 дней", "11 дней", "21 день", "22 дня", "112 дней", "1\u00a0000 дней"])
        i18n.set_language(EN)
        self.assertEqual([plural(n, forms) for n in (0, 1, 2, 21, 1000)],
                         ["0 days", "1 day", "2 days", "21 days", "1,000 days"])

    def test_detect(self):
        self.assertEqual(i18n.detect(["ru-RU", "en-US"]), RU)
        self.assertEqual(i18n.detect(["en-US", "ru-RU"]), EN)
        self.assertEqual(i18n.detect(["de-DE"]), EN)
        self.assertEqual(i18n.detect([]), EN)

    def test_from_args(self):
        self.assertEqual(i18n.from_args(["Vesper.exe", "--language=en"]), EN)
        self.assertEqual(i18n.from_args(["Vesper.exe", "--language=RU"]), RU)
        self.assertEqual(i18n.from_args(["Vesper.exe", "--language=de"]), "")
        self.assertEqual(i18n.from_args(["Vesper.exe"]), "")

    def test_state(self):
        self.assertEqual(UserState.from_json(UserState(language=EN).to_json()).language, EN)
        # сохранения до 1.3 - из русской версии: язык системы им не навязываем
        self.assertEqual(UserState.from_json({"version": 1, "plan": []}).language, RU)
        self.assertEqual(UserState().language, "")


class GameDataLanguageTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.ru = GameData.load(lang=RU)
        cls.en = GameData.load(lang=EN)

    def test_names(self):
        ru, en = self.ru.characters["aino"], self.en.characters["aino"]
        self.assertEqual((ru.name, ru.element, ru.weapon), ("Айно", "Гидро", "Двуручное"))
        self.assertEqual((en.name, en.element, en.weapon), ("Aino", "Hydro", "Claymore"))
        self.assertEqual(en.talent_names[1], "Musecatcher")
        self.assertEqual(self.en.material(104301).name, "Teachings of Freedom")

    def test_weekdays_follow_interface(self):
        # дни подземелий - текст интерфейса, а не базы: переводятся по текущему языку
        mat = self.en.material(104301)
        self.assertEqual(mat.weekdays, "Пн · Чт · Вс")
        i18n.set_language(EN)
        self.addCleanup(i18n.set_language, RU)
        self.assertEqual(mat.weekdays, "Mon · Thu · Sun")

    def test_released_english_has_no_cyrillic(self):
        texts = []
        for c in self.en.characters.values():
            if not c.beta:
                texts += [c.name, c.element, c.weapon, *c.talent_names]
        texts += [w.name + w.weapon for w in self.en.weapons.values() if not w.beta]
        for m in self.en.materials.values():
            if not m.beta:
                texts += [m.name, *m.sources]
        texts += [d.name + d.place + d.region for d in self.en.domains.values()]
        texts += [b.name for b in self.en.bosses.values()]
        self.assertEqual([t for t in texts if CYRILLIC.search(t)], [])
        self.assertTrue(all(c.talent_names[0] for c in self.en.characters.values() if not c.beta))

    def test_no_game_placeholders(self):
        for gd in (self.ru, self.en):
            self.assertEqual([s for m in gd.materials.values() for s in m.sources if "{" in s], [])


class OldReleasedFormatTest(unittest.TestCase):
    """Обновлённая база из 1.1 (без английских полей) не должна прятать английские таланты вшитой."""

    def setUp(self):
        self.dir = Path(tempfile.mkdtemp())
        (self.dir / "bundled").mkdir()
        (self.dir / "updated").mkdir()
        self.bundled = {"meta": {"genshin_db": "5.2.15", "schema": gamedata.RELEASED_SCHEMA}, "materials": {}}
        self.write("bundled", self.bundled)
        patchers = (mock.patch.object(gamedata, "BUNDLED_DATA_DIR", self.dir / "bundled"),
                    mock.patch.object(gamedata, "data_file", lambda name: self.dir / "updated" / name))
        for p in patchers:
            p.start()
            self.addCleanup(p.stop)

    def write(self, folder: str, data: dict):
        (self.dir / folder / "released.json").write_text(json.dumps(data), encoding="utf-8")

    def test_old_format_same_version_uses_bundled(self):
        self.write("updated", {"meta": {"genshin_db": "5.2.15"}, "materials": {}})
        self.assertEqual(gamedata._load_released()["meta"], self.bundled["meta"])

    def test_newer_update_kept(self):
        # в обновлённой могут быть персонажи из плана, которых во вшитой нет: её не трогаем
        newer = {"meta": {"genshin_db": "5.2.16"}, "materials": {}}
        self.write("updated", newer)
        self.assertEqual(gamedata._load_released()["meta"], newer["meta"])

    def test_old_format_characters_fall_back(self):
        old = {"key": "x", "id": 1, "name": "Икс", "name_en": "Ex", "rarity": 4, "element": "Гидро",
               "element_en": "Hydro", "weapon": "Лук", "weapon_type": "WEAPON_BOW", "icon": "", "ascension": [],
               "talents": [], "talent_names": ["А", "Б", "В"], "talent_icons": ["", "", ""]}
        gd = GameData({"characters": [old]}, lang=EN)
        self.assertEqual(gd.characters["x"].weapon, "Bow")
        self.assertEqual(gd.characters["x"].talent_names, ("", "", ""))  # экран подпишет «Normal Attack» и т.п.


if __name__ == "__main__":
    unittest.main()
