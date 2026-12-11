"""Карточка прогресса цели: что на неё попадает (без Qt), отрисовка и окно «Поделиться» (с PySide6, без экрана)."""

import math
import os
import tempfile
import unittest
from pathlib import Path

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
if Path("C:/Windows/Fonts").is_dir():
    os.environ.setdefault("QT_QPA_FONTDIR", "C:/Windows/Fonts")

try:
    from PySide6.QtGui import QColor, QImage, QPixmap
    from PySide6.QtWidgets import QApplication
except ImportError:
    QApplication = None

from vesper.gamedata import MORA, GameData
from vesper.share_card import CardRow, ShareCard, allocation_for, art_name, build, file_name, image_names
from vesper.storage import PlanEntry, UserState, requirements_for

G, B, P = 104301, 104302, 104303  # книги: 3 младших -> 1 старшая
WIT = 104003  # «Опыт героя», 20 000 опыта


def make_gd() -> GameData:
    def book(name, rarity, tier):
        return {"name": name, "name_en": name, "rarity": rarity, "icon": f"UI_ItemIcon_{G + tier}", "group": "book",
                "sort": [G, tier], "week": 1}

    def exp(mid, name, tier):
        return {"name": name, "name_en": name, "rarity": 2 + tier, "icon": f"UI_ItemIcon_{mid}", "group": "mora_exp",
                "sort": [104001, tier]}

    def hero(key, name, gid):  # таланту 1 -> 2 нужно 12 «Философий»
        return {"key": key, "id": gid, "name": name, "name_en": key, "rarity": 5, "element": "Гидро",
                "element_en": "Hydro", "weapon": "Одноручное", "icon": f"UI_AvatarIcon_{key}", "ascension": [],
                "talents": [[[P, 12]]] + [[]] * 8, "talent_names": ["", "", ""], "talent_icons": ["", "", ""]}

    return GameData({
        "materials": {
            str(G): book("Учения", 2, 0), str(B): book("Указания", 3, 1), str(P): book("Философия", 4, 2),
            str(MORA): {"name": "Мора", "name_en": "Mora", "rarity": 3, "icon": "UI_ItemIcon_202", "group": "mora_exp",
                        "sort": [MORA, 0]},
            "104001": exp(104001, "Совет странника", 0), "104002": exp(104002, "Опыт искателя", 1),
            str(WIT): exp(WIT, "Опыт героя", 2),
        },
        "crafts": {str(B): {"from": G, "count": 3, "mora": 175}, str(P): {"from": B, "count": 3, "mora": 550}},
        "domains": {}, "bosses": {},
        "characters": [hero("Testia", "Тестия", 1), hero("Other", "Другой", 2)],
        "weapons": [{"key": "blade", "id": 11, "name": "Клинок", "name_en": "Blade", "rarity": 4, "weapon": "Одноручное",
                     "icon": "UI_EquipIcon_Sword_Blade", "ascension": [[[G, 5]]]}],
    }, None, "ru")


def hero_entry(key: str, **extra) -> PlanEntry:
    extra = {"tgt_level": 1, "talents": [[1, 2], [1, 1], [1, 1]], **extra}
    return PlanEntry(kind="character", key=key, uid=key, **extra)


def row(card: ShareCard, mid: int) -> CardRow:
    icon = f"UI_ItemIcon_{mid}"
    return next(r for r in card.rows if r.icon == icon)


class BuildTest(unittest.TestCase):
    def setUp(self):
        self.gd = make_gd()

    def card(self, state: UserState, entry: PlanEntry) -> ShareCard:
        return build(self.gd, entry, allocation_for(self.gd, state, entry), "цель")

    def test_rows_follow_allocation(self):
        # 10 «Философий» есть, ещё 2 докрафтятся из 18 «Учений» (через 6 «Указаний»)
        entry = hero_entry("Testia")
        state = UserState(inventory={P: 10, G: 18, MORA: 10_000_000}, plan=[entry])
        card = self.card(state, entry)
        p = row(card, P)
        self.assertEqual((p.have, p.need, p.crafted, p.missing, p.state), (12, 12, 2, 0, "craft"))
        mora = row(card, MORA)
        self.assertEqual((mora.have, mora.need, mora.state), (6 * 175 + 2 * 550, 6 * 175 + 2 * 550, "ok"))
        self.assertEqual([r.icon for r in card.rows], ["UI_ItemIcon_202", f"UI_ItemIcon_{P}"])  # мора первой
        self.assertEqual(card.coverage, 1.0)
        self.assertEqual((card.name, card.element, card.element_en, card.goal), ("Тестия", "Гидро", "Hydro", "цель"))
        self.assertEqual(card.art, "UI_Gacha_AvatarImg_Testia")

    def test_missing_row(self):
        entry = hero_entry("Testia")
        card = self.card(UserState(plan=[entry]), entry)
        p = row(card, P)
        self.assertEqual((p.have, p.need, p.crafted, p.missing, p.state), (0, 12, 0, 12, "missing"))
        self.assertLess(card.coverage, 1.0)

    def test_exp_row_first_in_largest_items(self):
        entry = hero_entry("Testia", tgt_level=20, talents=[[1, 1], [1, 1], [1, 1]])
        state = UserState(inventory={WIT: 1, MORA: 10_000_000}, plan=[entry])
        card = self.card(state, entry)
        exp = requirements_for(self.gd, entry).exp
        need, missing = math.ceil(exp / 20_000), math.ceil((exp - 20_000) / 20_000)
        first = card.rows[0]
        self.assertEqual((first.icon, first.name), (f"UI_ItemIcon_{WIT}", "Опыт героя"))
        self.assertEqual((first.need, first.missing, first.have, first.crafted), (need, missing, need - missing, 0))

    def test_priority(self):
        first, second = hero_entry("Testia"), hero_entry("Other")
        state = UserState(inventory={P: 12}, plan=[first, second])
        self.assertEqual(row(self.card(state, first), P).have, 12)
        self.assertEqual(row(self.card(state, second), P).have, 0)

    def test_disabled_entry_counts_as_enabled(self):
        first, second = hero_entry("Testia"), hero_entry("Other", enabled=False)
        state = UserState(inventory={P: 12}, plan=[first, second])
        self.assertEqual(row(self.card(state, second), P).missing, 12)  # выключенная - после тех, кто выше
        first.enabled, second.enabled = False, True
        self.assertEqual(row(self.card(state, second), P).have, 12)  # выключенная выше ничего не забирает

    def test_goal_reached(self):
        entry = hero_entry("Testia", talents=[[1, 1], [1, 1], [1, 1]])
        card = self.card(UserState(inventory={P: 5}, plan=[entry]), entry)
        self.assertEqual((card.rows, card.coverage), ([], 1.0))

    def test_weapon(self):
        entry = PlanEntry(kind="weapon", key="blade", uid="w", cur_level=20, tgt_level=20, tgt_ascended=True)
        card = self.card(UserState(inventory={G: 5}, plan=[entry]), entry)
        self.assertEqual((card.kind, card.name, card.element, card.element_en, card.weapon),
                         ("weapon", "Клинок", "", "", "Одноручное"))
        self.assertEqual(card.art, "UI_Gacha_EquipIcon_Sword_Blade")
        self.assertEqual(row(card, G).state, "ok")


class NamesTest(unittest.TestCase):
    def test_art_names(self):
        self.assertEqual(art_name("character", "UI_AvatarIcon_PlayerBoy"), "UI_Gacha_AvatarImg_PlayerBoy")
        self.assertEqual(art_name("weapon", "UI_EquipIcon_Sword_Regalis"), "UI_Gacha_EquipIcon_Sword_Regalis")
        self.assertEqual(art_name("character", "x"), "")
        self.assertEqual(art_name("weapon", ""), "")

    def test_image_names_unique(self):
        rows = [CardRow("r", 1, "a", 1, 1, 0, 0), CardRow("r", 1, "b", 1, 1, 0, 0), CardRow("", 1, "c", 1, 1, 0, 0)]
        card = ShareCard("character", "X", 5, "I", "A", "", "", "", False, "", 1.0, rows)
        self.assertEqual(image_names(card), ["A", "I", "r"])
        card.art = ""
        self.assertEqual(image_names(card), ["I", "r"])

    def test_file_name(self):
        self.assertEqual(file_name("Фурина"), "Vesper - Фурина.png")
        self.assertEqual(file_name('Re: "Zero"?'), "Vesper - Re Zero.png")
        self.assertEqual(file_name("a/b\\c|d*e<f>\x01"), "Vesper - abcdef.png")
        self.assertEqual(file_name("..."), "Vesper.png")


def sample_card(kind: str = "character", rows: int = 3, art: str = "UI_Gacha_AvatarImg_Testia") -> ShareCard:
    items = [CardRow(f"UI_ItemIcon_{i}", 1 + i % 5, f"Материал номер {i}", i, 10, i % 2, 10 - i if i < 10 else 0)
             for i in range(rows)]
    return ShareCard(kind, "Тестия", 5, "UI_AvatarIcon_Testia", art, "Гидро" if kind == "character" else "",
                     "Hydro" if kind == "character" else "", "Одноручное", False, "Ур. 1 → 90", 0.42, items)


@unittest.skipIf(QApplication is None, "нет PySide6")
class RenderTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.app = QApplication.instance() or QApplication([])

    def render(self, card, images=None) -> "QImage":
        from vesper.ui.share_card import render

        img = render(card, images or {})
        self.assertEqual((img.width(), img.height()), (1600, 900))
        return img

    def test_size_without_images(self):
        self.render(sample_card())

    def test_many_rows_and_long_names(self):
        card = sample_card(rows=20)
        card.name = "Путешественник (Анемо) с очень длинным именем для проверки"
        self.render(card)

    def test_goal_reached(self):
        card = sample_card(rows=0)
        card.coverage = 1.0
        self.render(card)

    def test_weapon_without_art(self):
        self.render(sample_card("weapon", art=""), {"UI_AvatarIcon_Testia": QPixmap(256, 256)})

    def test_art_fades_out_before_text(self):
        # белый арт виден слева и полностью растворяется в тёмный фон к началу текста (x = 640)
        art = QPixmap(2048, 1024)
        art.fill(QColor("white"))
        img = self.render(sample_card(rows=0), {"UI_Gacha_AvatarImg_Testia": art})
        self.assertGreater(QColor(img.pixel(150, 450)).lightness(), 200)
        self.assertLess(QColor(img.pixel(632, 600)).lightness(), 40)

    def test_icon_store_loads_from_disk_only(self):
        from vesper.ui.icons import IconStore

        tmp = Path(tempfile.mkdtemp())
        pm = QPixmap(8, 8)
        pm.fill(QColor("red"))
        pm.save(str(tmp / "a.png"))
        store = IconStore(tmp)
        self.assertFalse(store.load("a").isNull())
        self.assertIsNone(store.load("nope"))


if __name__ == "__main__":
    unittest.main()
