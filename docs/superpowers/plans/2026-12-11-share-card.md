# Карточка прогресса картинкой: план реализации

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** У каждой цели «Плана» - кнопка «Поделиться», которая рисует карточку 1600×900 (арт слева, материалы
списком справа, скромная подпись vesper-app.ru) и даёт скопировать её в буфер или сохранить PNG.

**Architecture:** Что попадает на карточку, считает модуль без Qt (`vesper/share_card.py`), рисует его
по готовым картинкам `QPainter` (`vesper/ui/share_card.py`), окно с превью (`vesper/ui/share_dialog.py`)
сначала докачивает арт и иконки через `IconStore.prefetch`, потом рисует. Вход - кнопка в шапке цели
и правый клик по карточке в списке.

**Tech Stack:** Python 3.10+, PySide6 (QPainter, QImage, QClipboard, QFileDialog), unittest.

**Spec:** `docs/superpowers/specs/2026-12-11-share-card-design.md`

## Global Constraints

- Нигде нет длинных тире (U+2014, U+2013), только `-`.
- Текст на экране и на карточке - через `tr()`/`plural()`, английский в `vesper/i18n_en.py`; `tests/test_i18n.py` зелёный.
- Символы только те, что уже есть в программе: ★, →, ·. Никаких ✗, ⚗.
- Размер карточки ровно 1600×900, не зависит от масштаба экрана.
- На карточке нет даты склада, смолы, дней и «успеете к молитве».
- Числа те же, что в «Плане» (приоритет); выключенная цель - как будто включена на своём месте.
- Концы строк: сохранять стиль файла (CRLF у `plan_tab.py`, `icons.py`, `common.py`, `i18n_en.py`), проверять `git diff --stat`.
- Qt-ловушки из CLAUDE.md: не называть атрибуты диалога `done`/`accept`/`exec`/`result`; прозрачность в
  `paintEvent` - через `QColor.setAlphaF`, не `theme.rgba()`.
- Коммиты: `feat:`/`test:`/`docs:` по-русски, автор Yukich, строка `Co-Authored-By: Claude Opus 5.5 <noreply@anthropic.com>`.

## Review Focus

1. Нет сети и нет арта в кеше: окно не висит бесконечно, карточка рисуется с крупной иконкой вместо арта.
2. Длинное имя («Путешественник (Анемо)», английские названия оружия) и длинные названия материалов не вылезают
   за край: имя ужимается, названия обрезаются многоточием.
3. Много строк (бета с необычной стоимостью, 17-20 материалов): список ужимается по высоте и не налезает на подпись.
4. Окно закрыли, пока качается арт: поздний ответ сети не роняет программу.
5. Имя с символами, запрещёнными в имени файла (`:` , `?`, кавычки): «Сохранить» предлагает рабочее имя.

---

### Task 1: что попадает на карточку (без Qt)

**Files:**
- Create: `vesper/share_card.py`
- Modify: `vesper/allocate.py` (перенести сюда `coverage`), `vesper/ui/common.py` (убрать `coverage`,
  импортировать из `..allocate`), `vesper/ui/plan_tab.py`, `vesper/ui/result_tab.py` (импорт `coverage`)
- Test: `tests/test_share_card.py`

**Interfaces:**
- Produces:
  - `allocate.coverage(alloc: EntryAllocation | None) -> float` - тело то же, что сейчас в `ui/common.py`.
  - `share_card.CardRow` (frozen dataclass): `icon: str, rarity: int, name: str, have: int, need: int,
    crafted: int, missing: int`; свойство `state -> str`: `"missing"` если `missing`, иначе `"craft"` если
    `crafted`, иначе `"ok"`.
  - `share_card.ShareCard` (dataclass): `kind: str, name: str, rarity: int, icon: str, art: str, element: str,
    element_en: str, weapon: str, beta: bool, goal: str, coverage: float, rows: list[CardRow]`.
    У оружия `element == element_en == ""`.
  - `share_card.allocation_for(gd, state, entry) -> EntryAllocation` - распределение по включённым целям выше
    плюс эта (даже если выключена).
  - `share_card.build(gd, entry, alloc, goal: str) -> ShareCard` - `goal` передаёт вызывающий
    (`ui.common.entry_summary`, он с Qt).
  - `share_card.art_name(kind: str, icon: str) -> str`: `UI_AvatarIcon_X` -> `UI_Gacha_AvatarImg_X`,
    `UI_EquipIcon_X` -> `UI_Gacha_EquipIcon_X`, иначе `""`.
  - `share_card.image_names(card) -> list[str]`: арт, иконка, иконки строк; без пустых и повторов, в этом порядке.
  - `share_card.file_name(name: str) -> str`: `"Vesper - <имя>.png"`, из имени убраны `<>:"/\|?*` и
    управляющие символы, обрезаны пробелы и точки по краям; пустое -> `"Vesper.png"`.

- [ ] **Step 1: Написать тесты.** Фикстура как в `tests/test_readiness.py` (`GameData({...}, None, "ru")`):
  цепочка книг G/B/P с крафтом 3 -> 1, мора, книги опыта 104001-104003, персонаж `Testia` (иконка
  `UI_AvatarIcon_Testia`, Гидро) и оружие `blade` (иконка `UI_EquipIcon_Sword_Blade`, возвышение 1 -> 2 из 5
  материалов G). Тесты:
  - `test_rows_follow_allocation`: на складе 10 P и 6 G, цели нужно 12 P -> строка P: `have=12, need=12,
    crafted=2, missing=0, state="craft"`; строка моры: `need` включает мору на крафт.
  - `test_missing_row`: склад пуст -> строка P `have=0, missing=12, state="missing"`, `coverage < 1`.
  - `test_exp_row_first_in_largest_items`: цели нужно 40 000 опыта, на складе 1 «Опыт героя» (20 000) ->
    первая строка - 104003, `need=2, have=1, missing=1`.
  - `test_priority`: две цели по 12 P, на складе 12 P -> у второй `have=0` (`allocation_for` для второй).
  - `test_disabled_entry_counts_as_enabled`: вторая цель выключена -> `allocation_for` всё равно считает её
    после первой (тот же `have=0`), а первая выключенная выше не мешает второй.
  - `test_goal_reached`: текущий уровень равен цели, таланты равны -> `rows == []`, `coverage == 1.0`.
  - `test_art_names`: `UI_AvatarIcon_PlayerBoy` -> `UI_Gacha_AvatarImg_PlayerBoy`,
    `UI_EquipIcon_Sword_Regalis` -> `UI_Gacha_EquipIcon_Sword_Regalis`, `"x"` -> `""`; у карточки оружия
    `element == ""`, `weapon` - тип оружия.
  - `test_image_names_unique`: две строки с одной иконкой и пустая иконка -> в списке один раз, без `""`,
    первым идёт арт.
  - `test_file_name`: `"Фурина"` -> `"Vesper - Фурина.png"`, `'Re: "Zero"?'` -> `"Vesper - Re Zero.png"`,
    `"..."` -> `"Vesper.png"`.

- [ ] **Step 2: Запустить, убедиться, что падают.**
  Run: `python -m unittest tests.test_share_card -v` - Expected: ошибка импорта `vesper.share_card`.

- [ ] **Step 3: Перенести `coverage` в `allocate.py`, поправить импорты, написать `vesper/share_card.py`.**
  Опыт: `mid, value` - первый элемент `CHARACTER_EXP_ITEMS`/`WEAPON_EXP_ITEMS` по `alloc.exp.kind`;
  `need = ceil(exp.need / value)`, `missing = ceil(exp.missing / value)`, `have = need - missing`, `crafted = 0`.
  Остальные строки - `alloc.lines` в их порядке: `have = from_stock + crafted`.

- [ ] **Step 4: Запустить все тесты.** Run: `python -m unittest discover -s tests -t .` - Expected: OK.

- [ ] **Step 5: Коммит** `feat: карточка прогресса - что на неё попадает` (тесты в том же коммите).

### Task 2: отрисовка карточки

**Files:**
- Create: `vesper/ui/share_card.py`
- Modify: `vesper/ui/icons.py` (метод `IconStore.load`, значок `share` в `_SVG`)
- Test: `tests/test_share_card.py` (класс `RenderTest`, пропускается без PySide6, как `tests/test_main_window.py`)

**Interfaces:**
- Consumes: `ShareCard`, `CardRow` из Task 1.
- Produces:
  - `IconStore.load(name: str) -> QPixmap | None` - из памяти или с диска (`.png`, `.webp`), без сети и без
    сохранения в память.
  - `_SVG["share"]` = `'<path d="M4 12v8a2 2 0 0 0 2 2h12a2 2 0 0 0 2-2v-8"/><path d="m16 6-4-4-4 4"/><path d="M12 2v13"/>'`.
  - `ui.share_card.SIZE = QSize(1600, 900)`; `ui.share_card.render(card: ShareCard, images: dict[str, QPixmap]) -> QImage`.

- [ ] **Step 1: Тесты** `RenderTest`: `test_size` - `render(card, {})` даёт `QImage` 1600×900 (нет ни арта, ни иконок);
  `test_many_rows` - карточка с 20 строками и длинными названиями рисуется без исключений;
  `test_goal_reached` - `rows=[]` рисуется; `test_weapon` - карточка оружия без арта рисуется;
  `test_load_from_disk` - `IconStore(tmp).load("a")` после записи `a.png` возвращает картинку, для неизвестного
  имени - `None`.

- [ ] **Step 2: Запустить** `python -m unittest tests.test_share_card -v` - Expected: падают `RenderTest`.

- [ ] **Step 3: Написать `render`** по согласованному наброску D (скрипт наброска - в заметках сессии):
  - фон `BG`, отсвет цвета стихии (`ELEMENT_COLORS`, у оружия - `ACCENT`) радиальным градиентом из правого
    верхнего угла **поверх** арта, чтобы не было шва;
  - арт персонажа: прямоугольник `(-150, 0, 760, 900)`, масштаб «cover» по центру, растворение в `BG`
    по последним 42% ширины - текст начинается с `x = 640` и на арт не налезает;
  - арт оружия: вписать по высоте в колонку `0..600` по центру;
  - нет арта (персонаж или оружие): иконка 420×420 по центру колонки `0..600` на радиальном свечении цвета
    редкости (`RARITY_BG[rarity][1]`, альфа ~0,35);
  - шапка с `x = 640`, ширина 916: имя `Segoe UI Variable Display`, жирное, 56 px, если не влезает -
    уменьшать до 40 px, дальше многоточие; строка «★» × редкость (`GOLD`), плашки стихии (её цвет),
    типа оружия (`MUTED`) и «БЕТА» (`ACCENT`) - фон цвета с альфой 0,15; цель (`MUTED`, 26 px);
  - прогресс: `tr("Собрано")` и процент 44 px жирным, полоса 14 px - градиент `ACCENT`→`ACCENT_2`,
    при 100% `GREEN`;
  - строки: две колонки (первая - `ceil(n/2)`), иконка 50 px на плашке редкости (как `compose_tile`, с
    картинкой из `images`, если она есть), название с многоточием, «есть / нужно» через `fmt_short`
    цветом состояния (`ok` - `GREEN`, `craft` - `BLUE`, `missing` - `RED`), полоска того же цвета;
    высота строки `min(62, место / строк в колонке)`; блок шапка+прогресс+список по центру по высоте
    между 40 и 820;
  - `rows == []` - вместо списка `tr("Цель уже достигнута")`;
  - подпись: `logo_pixmap(23)` и `"vesper-app.ru"` 20 px `MUTED`, прозрачность 0,55, правый нижний угол
    с отступом 36.

- [ ] **Step 4: Запустить все тесты** - Expected: OK. Отрисовать карточку на реальном плане (скрипт в scratchpad)
  и посмотреть глазами.

- [ ] **Step 5: Коммит** `feat: карточка прогресса - отрисовка`.

### Task 3: окно «Поделиться» и вход из «Плана»

**Files:**
- Create: `vesper/ui/share_dialog.py`
- Modify: `vesper/ui/plan_tab.py` (кнопка в `EntryEditor`, правый клик в `PlanList`, `PlanTab.share`),
  `vesper/i18n_en.py`
- Test: `tests/test_share_card.py` (класс `DialogTest`)

**Interfaces:**
- Consumes: `share_card.build`, `allocation_for`, `image_names`, `file_name` (Task 1), `render`, `IconStore.load` (Task 2).
- Produces:
  - `ShareDialog(parent: QWidget | None, icons: IconStore, card: ShareCard)`; атрибут `image: QImage | None`
    (готовая карточка), сигнал `ready = Signal()` - картинка нарисована.
  - `EntryEditor.share_requested = Signal()`; `PlanList.menu_requested = Signal(str, QPoint)` (uid, глобальная точка);
    `PlanTab.share(uid: str | None = None)` - открыть окно для цели (по умолчанию выбранной).

- [ ] **Step 1: Тесты `DialogTest`** (offscreen, `IconStore` на временной папке, где заранее лежат `.png` всех
  `image_names(card)`, так что сети нет): `test_renders_from_cache` - после создания окна и обработки событий
  `dialog.image` 1600×900, сигнал `ready` пришёл; `test_copy` - нажатие «Скопировать» кладёт в буфер
  картинку 1600×900; `test_plan_tab_share_builds_card` - `PlanTab` с одной целью: `tab.share_card_for(uid)`
  возвращает `ShareCard` с именем персонажа (окно не открываем: `exec()` модальный).
  Для этого в `PlanTab` есть `share_card_for(uid: str) -> ShareCard`, а `share()` - его плюс `ShareDialog(...).exec()`.

- [ ] **Step 2: Запустить** - Expected: падают на импорте `share_dialog`.

- [ ] **Step 3: Написать окно и вход.**
  - Окно: заголовок `tr("Поделиться")`, подсказка `tr("Картинку можно вставить в Discord или Telegram через Ctrl+V.")`
    (`muted`), превью 800×450 (`QLabel`, пока нет картинки - текст `tr("Готовлю картинку…")` на `SURFACE`
    со скруглением), кнопки `tr("Скопировать")` (`primary`, иконка `copy`) и `tr("Сохранить PNG…")`;
    обе выключены, пока картинки нет. `style_window(self)` в `showEvent`.
  - Загрузка: счётчик ожидающих = `len(image_names)`, на каждое `icons.prefetch(name, cb)`; `prefetch` может
    ответить сразу - рисовать через `QTimer.singleShot(0, ...)`, когда счётчик дошёл до нуля (и сразу, если
    имён нет). Рисуем по `icons.load(name)` для всех имён, у которых он не `None`. Превью - `QPixmap.fromImage`
    уменьшенной с учётом `devicePixelRatioF()`.
  - «Скопировать»: `QGuiApplication.clipboard().setImage(self.image)`, текст кнопки `tr("Скопировано")`
    на 2 секунды.
  - «Сохранить PNG…»: `QFileDialog.getSaveFileName(self, tr("Сохранить картинку"), <Изображения>/file_name(card.name),
    tr("Картинка PNG (*.png)"))`, папка - `QStandardPaths.writableLocation(PicturesLocation)`;
    `image.save(path, "PNG")` вернул `False` -> `QMessageBox.warning(self, tr("Поделиться"), tr("Не удалось сохранить файл."))`.
  - `EntryEditor`: кнопка `button(tr("Поделиться"), "", svg_icon("share", TEXT))` слева от корзины, `clicked` -> `share_requested`.
  - `PlanList.contextMenuEvent`: карточка под курсором -> `menu_requested(uid, event.globalPos())`.
    `PlanTab`: `QMenu` с одним пунктом `tr("Поделиться картинкой")` -> `share(uid)`, `menu.deleteLater()` после `exec`.
  - Английский перевод всех новых строк в `i18n_en.py` (включая `"Собрано"` и `"Цель уже достигнута"` из Task 2).

- [ ] **Step 4: Запустить все тесты** - Expected: OK. Проверить вход вручную offscreen-скриптом: окно открывается,
  превью есть, на английском тоже.

- [ ] **Step 5: Коммит** `feat: «Поделиться» - карточка цели картинкой из «Плана»`.

### Task 4: документация и показ владельцу

**Files:**
- Modify: `ROADMAP.md`, `README.md`

- [ ] **Step 1: ROADMAP.** В 2.3 добавить и отметить `- [x] Карточка цели картинкой: кнопка «Поделиться» в «Плане»
  рисует персонажа или оружие с артом и материалами, её можно скопировать в Discord или сохранить PNG.`
  В «Дальше» пункт экспорта заменить на `- [ ] Экспорт всего плана текстом для Discord, выгрузка в CSV.`
- [ ] **Step 2: README.** К абзацу «**План.**» добавить предложение: у каждой цели есть кнопка «Поделиться» -
  карточка прогресса картинкой для Discord, Reddit и Telegram.
- [ ] **Step 3:** Отрисовать карточки на плане и складе владельца (`%APPDATA%\Vesper\user_data.json`, только чтение),
  персонаж и оружие, русский и английский; положить в заметки сессии, показать владельцу.
- [ ] **Step 4:** `python -m unittest discover -s tests -t .` - OK; `git diff --stat` - нет файлов, переписанных целиком.
- [ ] **Step 5: Коммит** `docs: карточка прогресса в README и ROADMAP` (вместе со спекой и планом, если они ещё не в истории).
