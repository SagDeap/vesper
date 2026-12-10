# Живой склад: план реализации

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** склад, мора, уровни, таланты и оружие в Vesper меняются прямо во время игры, а плашка появляется только по делу.

**Architecture:** помощник держит модель (снимок входа плюс изменения от сервера, прошедшие правила), сбрасывает
пачки полным GOOD в `--out` с событием `live`, следит за обрывом (`live_lost`) и сверяет модель со свежим снимком
(`live_check`). Vesper применяет каждую пачку тем же `apply_good`, что и вход, и считает новости для плашки
чистой функцией по состояниям до и после.

**Tech Stack:** Rust 2024 (`capture/`, protobuf 3, serde_json), Python 3.10+ / PySide6, unittest.

**Spec:** [docs/superpowers/specs/2026-12-11-live-store-design.md](../specs/2026-12-11-live-store-design.md),
основа правил разбора - [docs/live-store-findings.md](../../live-store-findings.md). Читать оба.

## Global Constraints

- Только короткое тире `-`, никаких U+2014 и U+2013: в коде, интерфейсе, документах, коммитах.
- Комментарии, документы, интерфейс - по-русски, живым языком. Новый текст на экране - в `tr()`, в константах
  `N_()`, число со словом - `plural()`; английский - в `vesper/i18n_en.py` (CRLF).
- Концы строк: `vesper/i18n_en.py`, `CLAUDE.md`, `vesper/ui/import_dialog.py`, `.github/workflows/tests.yml` -
  CRLF, остальные затронутые файлы - LF. Перед каждым коммитом `git diff --stat`: файл не должен меняться целиком.
- Коммиты: Conventional Commits по-русски, автор `Yukich <78429973+SagDeap@users.noreply.github.com>`, последней
  строкой `Co-Authored-By: Claude Opus 5.5 <noreply@anthropic.com>`. Ничего не пушить.
- Не коммитить кадры, дампы, `user_data.json`, `cache/`, `capture/target/`.
- Захват пассивный: помощник ничего не отправляет и не лезет в память игры.
- Сообщения от игры (направление `Sent`) не применяются никогда.
- При сомнении изменение не применяется, а пишется в журнал помощника.
- Тесты: `cd capture && cargo test --release --locked -p vesper-capture -p auto-artifactarium` и
  `python -m unittest discover -s tests -t .` - зелёные после каждой задачи.

## Review Focus

1. Человек правит склад или смотрит «План», пока идут пачки: поле с фокусом не перебивается посреди ввода,
   «План» не пересобирается, если цели не менялись (тест `plan_signature` в задаче 6, пропуск поля с фокусом -
   в задаче 7).
2. Игра идёт часами: `status.jsonl` растёт, опрос раз в секунду не должен перечитывать все события (тест
   «по кускам = целиком» у `WatchTracker` в задаче 6).
3. Перезаход через меню Паймон посреди живой фазы: служебные пакеты рукопожатия не должны давать ложный
   `live_lost`, а новый вход - дать `live_check` (тест в задаче 2).
4. Игру закрыли посреди живой фазы и запустили снова: без кадров детектор молчит, модель доживает до сверки
   (тест в задаче 2).
5. `result.json` занят Vesper в момент переименования: помощник повторяет позже, событие уходит только после
   записи, без `error` (тест `Output` в задаче 3).

---

### Task 1: Модель живого склада и правила разбора (`live.rs`)

**Files:**
- Create: `capture/src/live.rs`
- Modify: `capture/src/main.rs` (строка `mod live;`)
- Test: тесты внизу `capture/src/live.rs`

**Interfaces:**
- Consumes: `matchers::{fields, Wire, read_varint, parse_item, find_player_props, PROP_MORA, PROP_LEVEL}`.
- Produces:
  - `pub struct Model` (внутри `items: BTreeMap<u64, Item>`, `avatars: BTreeMap<u64, AvatarInfo>`, `mora: Option<i64>`,
    `uid: u64` - самые частые старшие 32 бита guid предметов снимка);
  - `pub fn Model::new(items: &[Item], avatars: &[AvatarInfo], mora: Option<i64>) -> Model`;
  - `pub fn Model::apply(&mut self, body: &[u8]) -> Applied` - тело команды от сервера без заголовка;
  - `pub fn Model::items(&self) -> Vec<Item>`, `avatars(&self) -> Vec<AvatarInfo>`, `mora(&self) -> Option<i64>`;
  - `#[derive(Debug, PartialEq)] pub enum Applied { Changed, Same, NotChange, Doubt(&'static str) }`
    (`Same` - правило сработало, но значения те же; текст `Doubt` постоянный, без id: журнал схлопывает повторы);
  - `pub fn mismatches(old: &Model, new: &Model) -> Vec<String>` - только поля GOOD: материалы по id, мора,
    оружие по guid (уровень, возвышение, пробуждение), персонажи по guid (4001, 1002, таланты).
  - `pub(crate) const PROP_EXP: u32 = 1001; pub(crate) const PROP_ASCENSION: u32 = 1002;`

Правила - таблица «Что применяется» в дизайне и раздел «Шум и как его отсечь» в findings. Порядок проверки:
изменение склада, удаление, свойства игрока, свойства персонажа, талант. Подробности, которые там не сказаны:

- изменение склада: в корне только varint и bytes; varint ровно один и равен `1`; все bytes - в одном номере поля;
  каждый элемент - `parse_item` с `guid >> 32 == uid`. Если форма склада, но какой-то guid не игрока - `Doubt`.
  Новый guid материала, чей id уже лежит в модели под другим guid, вытесняет старую ячейку (так в GOOD попадёт
  последнее изменённое), и это пишется в журнал (`tracing::info!`): так быть не должно;
- удаление: varint `1` и одно bytes-поле, упакованный список; все guid есть в модели - удалить; иначе `Doubt`;
- свойства персонажа: ровно один varint, и он - guid персонажа модели; все bytes в одном номере поля, каждый -
  запись `{1: varint ключ, 2: varint значение}` (значение может отсутствовать = 0, любой другой тип - не запись);
  применяются ключи 4001, 1002, 1001 в `prop_map` (`PropValue { type_: ключ, val: значение }`);
- талант: bytes-полей нет; ровно один varint - guid персонажа модели; ровно один varint - id навыка из его
  `skill_level_map`; «малые» - varint в `1..=15`. Если малых два и одно равно известному уровню - новый уровень
  `max` (уровни только растут). Если малых два и ни одно не равно известному - `Doubt`. Иначе `NotChange`.

- [ ] **Step 1: Написать тесты в `live.rs`**

Тестовый снимок строится из `Item`/`AvatarInfo` с guid `UID << 32 | n`, `const UID: u64 = 700_000_001`. Байты
сообщений собирать хелперами из `crate::session::fixtures` (их добавить туда в этом же шаге, `pub`):
`varint(v, out)`, `field_varint(n, v, out)`, `field_bytes(n, bytes, out)`, `material_item(id, guid, count) -> Vec<u8>`,
`weapon_item(id, guid, level, promote) -> Vec<u8>`, `player_prop(key, value) -> Vec<u8>` (запись карты как
у `find_player_props`).

```rust
#[test] fn store_change_sets_count_and_adds_new_guid()
// {7: 1, 3: material(104003, g(1), 443), 3: material(104500, g(99), 1)} -> Changed;
// материал g(1) = 443, g(99) появился; то же сообщение ещё раз -> Same
#[test] fn store_snapshot_and_other_store_types_are_not_changes()
// два varint (как PlayerStoreNotify) -> NotChange; тип склада 2 -> NotChange
#[test] fn foreign_or_zero_guid_is_a_doubt()
// guid 5 << 32 | 1 -> Doubt, модель не изменилась
#[test] fn reward_list_and_ground_drop_are_ignored()
// без varint-поля, Item с guid из снимка и count=4 -> NotChange; Item вложен в поле 13 -> NotChange
#[test] fn delete_removes_known_guids_and_doubts_unknown()
// {1: 1, 2: packed [g(1), g(2)]} -> Changed, оба удалены; [g(3), g(777)] -> Doubt, g(3) на месте
#[test] fn mora_from_player_props()
// {5: player_prop(10016, 123456)} -> Changed, mora() == Some(123456)
#[test] fn avatar_level_and_ascension()
// {3: guid персонажа, 7: {1: 4001, 2: 51}, 7: {1: 1002, 2: 3}} -> Changed; без guid -> NotChange;
// с guid, но значение fixed32 (как у боевых свойств) -> NotChange
#[test] fn talent_takes_bigger_level_in_either_order()
// навык 10024 на уровне 2: {guid, 10024, 2, 3, entity 16777222} -> 3; следом {guid, 10024, 3, 2} -> Same
#[test] fn talent_without_known_level_is_a_doubt()
// уровень 2, сообщение с 5 и 6 -> Doubt
#[test] fn same_material_under_new_guid_replaces_old_cell()
// материал 104003 у g(1) = 5, приходит 104003 у g(50) = 7 -> в items() один 104003 с количеством 7
#[test] fn weapon_upgrade_replaces_whole_item()
// weapon_item(11501, g(5), 81, 5) вместо 80/4 -> Changed, уровень 81
#[test] fn mismatches_only_in_good_fields()
// разные количества материала -> 1 строка; другой артефакт (Equip без Weapon) -> 0; другой талант -> 1
```

- [ ] **Step 2: Запустить, убедиться, что падает:** `cargo test --release --locked -p vesper-capture live::` - не
  компилируется (нет `Model`).
- [ ] **Step 3: Написать `live.rs`** по интерфейсу выше. Голова файла - комментарий по-русски, что это и почему
  признаки не зависят от id команд (ссылкой на findings).
- [ ] **Step 4: Тесты зелёные:** та же команда, все `live::` проходят, остальные тесты тоже.
- [ ] **Step 5: Коммит** `feat: помощник - модель живого склада и правила разбора изменений`.

### Task 2: Живая фаза в режиме наблюдения (`watch.rs`)

**Files:**
- Modify: `capture/src/watch.rs`
- Test: тесты внизу `capture/src/watch.rs`

**Interfaces:**
- Consumes: `live::{Model, Applied, mismatches}` (задача 1).
- Produces:
  - `pub const BATCH_QUIET: Duration = 1 с; pub const BATCH_MAX: Duration = 5 с;`
    `pub const LOST_WAIT: Duration = 10 с; pub const LOST_FRAMES: u32 = 20;`
  - `pub fn Watch::feed(&mut self, packet: GamePacket, direction: Option<PacketDirection>, now: Instant) -> Vec<Value>` -
    `direction` - откуда кадр, из которого получен пакет (`live_dump::direction`);
  - `pub struct Done { pub session: Session, pub check: Option<Value> }`,
    `pub fn Watch::take_complete(&mut self, now: Instant) -> Option<Done>` - в `session` уже состояние модели
    (снимок плюс изменения окна чтения); `check` - `{"event": "live_check", "mismatch": N, "examples": [до 10 строк]}`;
  - `pub struct LiveState { pub items: Vec<Item>, pub avatars: Vec<AvatarInfo>, pub mora: Option<i64> }`,
    `pub fn Watch::take_live(&mut self, now: Instant) -> Option<LiveState>` - пачка готова к сбросу;
  - `Watch::tick` дополнительно отдаёт `{"event": "live_lost"}`.

Поведение:

- окно чтения: после первого списка снимка (склад или персонажи) тела команд от сервера копятся в буфер;
  в `take_complete` модель строится из снимка и буфер применяется по порядку;
- живая фаза: команды от сервера идут в `Model::apply`; `Changed` открывает или продлевает пачку; `Doubt` -
  `tracing::info!` с причиной;
- пачка готова, когда с последнего `Changed` прошло `BATCH_QUIET` или с первого - `BATCH_MAX`;
- детектор: считаются только кадры от сервера, давшие `Connection(SegmentData)` или `Commands` (служебные пакеты
  рукопожатия и разрыва не считаются); `Commands` хотя бы с одной командой обнуляют счётчик. Если в живой фазе
  с последней команды сервера прошло `LOST_WAIT` и кадров набралось `LOST_FRAMES`, один раз `live_lost`,
  дальше живых изменений и пачек до следующего входа нет;
- новое рукопожатие: живая модель без `live_lost` сохраняется как «прошлая», при следующем `take_complete`
  сверяется со свежей (`check`), иначе `check: None`.

- [ ] **Step 1: Поправить старые тесты** под новый `feed(packet, direction, now)` и `take_complete -> Done`.
- [ ] **Step 2: Написать новые тесты**

```rust
#[test] fn changes_between_snapshot_and_done_are_kept()
// снимок, затем изменение склада до done -> в done.session количество новое
#[test] fn live_batch_waits_for_quiet_then_flushes_once()
// изменение в t; take_live(t + 0.5 с) -> None; take_live(t + BATCH_QUIET) -> Some; повторно -> None
#[test] fn continuous_changes_flush_after_batch_max()
// изменения каждые 0.5 с -> take_live(t0 + BATCH_MAX) -> Some
#[test] fn client_messages_are_not_applied()
// то же изменение с Some(Sent) -> take_live никогда не Some
#[test] fn live_lost_when_server_frames_flow_without_commands()
// 25 SegmentData от сервера за LOST_WAIT без команд -> tick даёт ["live_lost"] ровно один раз; изменения после - не применяются
#[test] fn handshake_packets_and_silence_do_not_count_as_lost()
// игра закрыта: 60 с тиков без кадров -> пусто; 10 пакетов рукопожатия/разрыва -> пусто
#[test] fn relogin_checks_previous_live_model()
// живая фаза с изменением, рукопожатие, снимок как модель -> check mismatch 0; снимок с другим числом -> 1
#[test] fn no_check_after_live_lost()
```

- [ ] **Step 3: Запустить, убедиться, что падают:** `cargo test --release --locked -p vesper-capture watch::`.
- [ ] **Step 4: Реализовать** в `watch.rs`. Комментарий к константам - почему такие числа (пауза между командами
  сервера в записи разведки - не больше 2,4 с; при перезаходе через меню Паймон - 7 служебных кадров за 10 с).
- [ ] **Step 5: Тесты зелёные:** та же команда и весь `cargo test` (оба пакета).
- [ ] **Step 6: Коммит** `feat: помощник - живая фаза: пачки, обрыв потока и сверка при входе`.

### Task 3: Помощник целиком: события `live`, общий `n`, запись без гонок

**Files:**
- Modify: `capture/src/main.rs`, `capture/src/export.rs`
- Test: тесты в `capture/src/main.rs` и `capture/src/export.rs`

**Interfaces:**
- Consumes: `Watch::{feed, take_complete, take_live, tick}`, `Done`, `LiveState` (задача 2).
- Produces:
  - `export.rs`: `#[derive(Clone, PartialEq)]` у `Good`, `Character`, `Weapon`, `TalentLevel`;
    `pub fn changes(old: Option<&Good>, new: &Good) -> Value` -
    `{"materials": {"<id>": count, ...}, "characters": [ключи], "weapons": [ключи]}` (пропавший материал - `0`);
  - `main.rs`: `struct Output { path: Option<PathBuf>, pending: Option<(Vec<u8>, Value)> }` с
    `fn submit(&mut self, json: Vec<u8>, event: Value) -> Option<Value>` и `fn retry(&mut self) -> Option<Value>`:
    пишет `.tmp` и переименовывает; не вышло - держит в `pending` (новое `submit` заменяет старое), событие
    возвращает только после успешной записи;
  - протокол: `n` - общий счётчик записей `--out` для `done` и `live`;
    `{"event": "live", "n": N, "changed": changes(...)}`; `live_check` - перед своим `done`.

- [ ] **Step 1: Тесты**

```rust
// export.rs
#[test] fn changes_lists_only_what_differs()
// материал 104003: 447 -> 443, 104002 пропал -> {"104003": 443, "104002": 0}; персонаж с другим уровнем -> в characters
// main.rs
#[test] fn output_retries_until_rename_succeeds()
// путь - существующая папка: submit -> None; папку удалить; retry -> Some(event); в файле json
```

- [ ] **Step 2: Убедиться, что падают:** `cargo test --release --locked -p vesper-capture`.
- [ ] **Step 3: Реализовать** в `main.rs`:
  - `direction` считать для каждого кадра всегда и передавать в `watch.feed`;
  - `done`: из `Done.session` собрать GOOD, `n += 1`, сначала `check` (если `mismatch > 0` - каждую строку
    `examples` в журнал через `logger.info`), потом `output.submit(json, done-событие)`; запомнить `last_good`;
  - каждый проход цикла: `take_live(now)` -> GOOD; если `!= last_good` - `n += 1`, `submit` с `live`-событием;
    `output.retry()`;
  - `--replay`: тот же разбор, `watch.tick(now, true, 0)` раз в секунду времени кадров, `take_live` после каждого
    кадра; события `done`/`live`/`live_check`/`live_lost` пишутся в статус, файлы результата не пишутся.
  - разовый режим без `--watch` - как был.
- [ ] **Step 4: Тесты зелёные** (оба пакета) и `cargo build --release --locked` без новых предупреждений.
- [ ] **Step 5: Коммит** `feat: помощник - живые пачки в result.json и события live, live_lost, live_check`.

### Task 4: Проверка на записях разведки (офлайн, без коммита)

Кадры лежат вне репозитория: `%TEMP%\vesper-live-20261210-2301\frames.bin`. Скрипт выкидывания пакета -
`drop.py` в общей папке заметок (`side-session-notes\...\live-store-tools\drop.py`), запуск `python -I`.

- [ ] **Step 1: Прогон без потерь**

Run: `capture\target\release\vesper-capture.exe --replay %TEMP%\vesper-live-20261210-2301\frames.bin --dump-live <scratch>\r1`
Expected: `done` с `n: 1`, дальше десятки `live` (шаги 1-9 разведки), `{"event":"live_check","mismatch":0,...}`
и сразу `done` второго входа; `live_lost` нет.

- [ ] **Step 2: Прогон с потерей**

Run: `python -I drop.py frames.bin <scratch>\dropped.bin 0.5`, затем `--replay <scratch>\dropped.bin --dump-live <scratch>\r2`
Expected: `live_lost` примерно через 10 с после выкинутого пакета, `live` после него нет, `live_check` при втором
входе нет.

- [ ] **Step 3: Если ожидание не сошлось** - найти причину (`superpowers:systematic-debugging`), поправить правило
  или порог в задачах 1-3, добавить тест на найденный случай, закоммитить исправление отдельно
  (`fix: помощник - ...`). Записать в отчёт числа: сколько `live`, `mismatch`, через сколько `live_lost`.

### Task 5: Новости для плашки «по делу» (`plan_news.py`)

**Files:**
- Create: `vesper/plan_news.py`, `tests/test_plan_news.py`
- Modify: `vesper/auto_import.py` (вынести формат прокачки), `vesper/i18n_en.py`

**Interfaces:**
- Consumes: `allocate`, `requirements_for`, `farming.farm_tasks`, `calc.{LEVEL_CAPS, TALENT_CAPS, ascension_phase}`.
- Produces:
  - в `auto_import.py`: `def progress_change(gd: GameData, entry: PlanEntry, old: Progress) -> str | None` - ровно
    те тексты, что сейчас внутри `summarize` («{name} {old} → {new}», «{name}: таланты {old} → {new}»);
    `summarize` ею пользуется, его тесты не меняются;
  - в `plan_news.py`: `def plan_news(gd: GameData, before: UserState, after: UserState) -> list[str]` -
    новости по порядку (1 цель, 2 шаг, 3 забеги, 4 материал, 5 прокачка; внутри - по приоритету целей);
    `def news_text(news: list[str]) -> str` - две первые через запятую и `tr("и ещё {n}")`, пусто - `""`.

Правила и тексты - таблица «Плашка по делу» в дизайне. Уточнения:

- только включённые цели; распределение по всем включённым, как `MainWindow.recalc`;
- шаги уровня: пороги `LEVEL_CAPS[:max_phase + 1]` строго между текущим и целевым положением (`(level, ascended)`)
  как `(cap, False)`, плюс сама цель; шаги таланта `i`: от текущего + 1 до `min(цель, TALENT_CAPS[фаза возвышения
  сейчас])` - выше игра не даст поднять, пока персонаж не возвышен;
- урезанная цель - копия `PlanEntry` (`dataclasses.replace`, таланты новым списком): цель дорожки = шаг, остальные
  дорожки = текущие значения; доступность - `allocate(цели выше целиком + урезанная).entry(uid).complete`;
- дальность дорожки - последний доступный шаг подряд от текущего, нет такого - текущее положение; новость 2,
  если «после» дальше «до» и дальше текущего «после»;
- задачи фарма сравниваются по `(kind, family)` у подземелий и `(kind, key)` у боссов, только
  `TALENT, WEAPON, BOSS, WEEKLY`; имя: подземелье `gd.domains[key].name`, иначе имя старшего материала цепочки;
  босс `gd.bosses[key].name`, иначе имя материала;
- тексты (все в `i18n_en.py`): `"{name} - хватает на всю цель"`, `"{name} - хватает на уровень {level}"`
  (`level` как в `summarize`: `80+` у возвышенного), `"{name} - хватает на {talent} до {level}"` с
  `TRACKS = (N_("атаку"), N_("навык"), N_("взрыв")) -> attack, skill, burst`,
  `plural(n, "{name} - остался {n} забег|{name} - осталось {n} забега|{name} - осталось {n} забегов", name=...)`,
  `"{name} - хватает на весь план"`, имена опыта `N_("Опыт персонажей")`, `N_("Опыт оружия")`.

- [ ] **Step 1: Тесты** в `tests/test_plan_news.py` (`GD = GameData.load()`, состояние «до» - `copy.deepcopy`).
  Склад «впритык» для шага собирать из `requirements_for` урезанной цели (материалы плюс опыт книгами наибольшего
  достоинства и мора), «без одной» - минус одна единица одного материала.

```python
def test_quiet_when_nothing_for_plan_changed(self)       # +100 материала не из плана -> []
def test_step_talent(self)                               # было без одной книги на навык 9 -> [f"{name} - хватает на навык до 9"]
def test_step_level(self)                                # -> [f"{name} - хватает на уровень 70"]
def test_whole_goal_replaces_steps(self)                 # стало хватать на всю цель -> только "... - хватает на всю цель"
def test_priority_first(self)                            # цель выше забирает книги -> у нижней шага нет
def test_talent_steps_capped_by_ascension(self)          # уровень 70 (фаза 4, кап 6): склад на 9 -> "навык до 6"
def test_runs_countdown_domain_not_ley_lines(self)       # меньше забегов в подземелье -> "осталось N забега"; +мора -> нет
def test_material_closed(self)                           # книги закрыты -> "{book} - хватает на весь план", без "осталось 0"
def test_progress_like_summary(self)                     # талант 8 -> 9 у цели -> f"{name}: таланты 8/... → 9/...", без "хватает на навык"
def test_disabled_entries_ignored(self)
def test_news_text_two_and_more(self)                    # ["a","b","c"] -> "a, b и ещё 1"; [] -> ""
```

- [ ] **Step 2: Убедиться, что падают:** `python -m unittest tests.test_plan_news -v` - нет модуля.
- [ ] **Step 3: Реализовать** `plan_news.py` (голова - комментарий, что это и что «по делу» значит) и
  `progress_change` в `auto_import.py`; переводы в `i18n_en.py`.
- [ ] **Step 4: Тесты зелёные:** `python -m unittest discover -s tests -t .` (вместе с `test_i18n`).
- [ ] **Step 5: Коммит** `feat: новости живого склада для плашки по делу`.

### Task 6: Автоимпорт без Qt: живой статус, пачки, «обновлён N с назад»

**Files:**
- Modify: `vesper/auto_import.py`, `tests/fake_capture.py`, `tests/test_auto_import.py`, `vesper/i18n_en.py`

**Interfaces:**
- Consumes: события помощника из задачи 3.
- Produces:
  - `LIVE, LOST = "live", "lost"` рядом с остальными видами статуса;
  - `class WatchTracker`: `update(self, events: list[dict]) -> None`, `status(self) -> WatchStatus`,
    `last_n: int`, `last_login_n: int` (номер последнего `done`); `watch_status(events)` = новый трекер по всем
    событиям (для тестов и простоты);
  - `@dataclass class Update: data: dict; live: bool`;
    `AutoImport.poll(hwnd=0) -> Update | None` - `live=True`, если с прошлого отданного `n` не было `done`;
    события подаются в трекер только новые (то, что вернул `run.poll()`);
  - `def updated_ago(updated_at: datetime, now: datetime) -> str`;
  - `def plan_signature(state: UserState) -> tuple` - текущие и целевые уровни, возвышения, таланты всех целей:
    «План» пересобирается, только если она поменялась.

Статусы: после `done` и `live` - `LIVE` (`tr("склад живой")`), `live_lost` - `LOST` (`tr("склад мог отстать")`),
`game_closed` из `LIVE`/`LOST` - `WAITING`, `login`/`decrypted` - `READING`, проблемы - как сейчас. Подсказки -
из таблицы «Строка в боковой панели» дизайна. `updated_ago`: до 10 с `tr("обновлён только что")`, до минуты
`tr("обновлён {n} с назад")`, до часа `tr("обновлён {n} мин назад")`, дальше `tr("обновлён в {time}")`;
по-английски «updated just now», «updated {n} s ago», «updated {n} min ago», «updated at {time}».

- [ ] **Step 1: `fake_capture.py`** - сценарий `watch_live`: вход `GOOD` (`n=1`), через 0.2 с `GOOD_LIVE`
  (`HerosWit` 150) с `live n=2`, затем `live_lost`, дальше ждать stop. Описать его в docstring.
- [ ] **Step 2: Тесты**

```python
def test_live_after_done_and_lost(self)            # ("capturing","login","done") -> LIVE; + live_lost -> LOST; + login -> READING
def test_game_closed_ends_live(self)               # LIVE + game_closed -> WAITING
def test_tracker_in_chunks_equals_all_at_once(self)
def test_updated_ago(self)                         # 3 с, 12 с, 5 мин, 2 ч -> четыре формы
def test_plan_signature_ignores_inventory(self)    # склад поменялся -> подпись та же; талант -> другая
def test_live_update_is_marked_live(self)          # AutoImport с watch_live: Update(live=False) потом Update(live=True), статус LIVE, потом LOST
```

- [ ] **Step 3: Убедиться, что падают:** `python -m unittest tests.test_auto_import -v`.
- [ ] **Step 4: Реализовать**, поправить существующие тесты под `Update` (`r[-1].data[...]`).
- [ ] **Step 5: Тесты зелёные** (весь `discover`).
- [ ] **Step 6: Коммит** `feat: автоимпорт понимает живые пачки и показывает, что склад живой`.

### Task 7: Окно: панель, применение пачек, плашка, строка на «Складе»

**Files:**
- Modify: `vesper/ui/auto_import.py`, `vesper/ui/main_window.py`, `vesper/ui/inventory_tab.py`, `vesper/i18n_en.py`

**Interfaces:**
- Consumes: `Update`, `LIVE`, `LOST`, `updated_ago`, `plan_signature` (задача 6), `plan_news`, `news_text` (задача 5).
- Produces:
  - `AutoImportPanel.show_status(status, updated_at, now: datetime | None = None)`: `LIVE` - зелёная точка,
    «склад живой», ниже `updated_ago`; `LOST` - оранжевая точка, «склад мог отстать», ниже `updated_ago`;
  - `InventoryTab.set_live(on: bool)` - строка `tr("Склад живой: правки руками заменит игра.")` под заголовком;
    `reload_values` не трогает поле, у которого фокус;
  - `MainWindow`: отложенные под диалогом результаты сливаются в один `Update(data последнего,
    live = все были live)`; `_apply_auto_import(update)` - копия состояния до (`copy.deepcopy`), `apply_good`;
    если ничего не поменялось (склад, смола, `plan_signature`) - выход; «План» `rebuild()` только при другой
    `plan_signature`; `today.reload_resin()` только при другой смоле; `_on_changed()`; плашка: вход -
    `tr("Обновлено из игры:")` + `summarize`, живая пачка - `tr("По плану:")` + `news_text(plan_news(...))`, пусто -
    без плашки; `_render_auto_import` зовёт `inventory.set_live(status.kind == LIVE)`.

- [ ] **Step 1: Реализовать** по интерфейсу.
- [ ] **Step 2: Проверка без окна:** `QT_QPA_PLATFORM=offscreen`, `QT_QPA_FONTDIR=C:/Windows/Fonts`, скрипт в scratchpad
  рисует `AutoImportPanel` в `LIVE` и `LOST` (ru и en через `apply_language("en")`) и `Toast` с двумя новостями в PNG.
  Expected: текст не обрезан, точки нужного цвета, плашка не шире 560. Снимки положить в общую папку заметок.
  Тем же скриптом: фокус в поле склада, `reload_values` с другим значением в `state.inventory` - поле не изменилось,
  соседнее изменилось.
- [ ] **Step 3: Тесты зелёные** (весь `discover`, особенно `test_i18n`).
- [ ] **Step 4: Коммит** `feat: живой склад в окне: статус, тихие пачки и плашка по делу`.

### Task 8: Документация

**Files:**
- Modify: `capture/README.md`, `CLAUDE.md` (CRLF), `README.md`, `README.en.md`, `ROADMAP.md`

- [ ] **Step 1:** `capture/README.md` - строки `live`, `live_lost`, `live_check` в таблице событий, `n` у `done` -
  общий счётчик; в «Режиме наблюдения» - живая фаза, пачки (1 с тишины, не дольше 5 с), детектор, сверка,
  повтор записи занятого `result.json`.
- [ ] **Step 2:** `CLAUDE.md`, «Устройство», пункт автоимпорта: после входа помощник держит модель (`live.rs`),
  шлёт пачки `live` с общим `n`, Vesper применяет их тем же `apply_good`, плашка - `plan_news.py`.
- [ ] **Step 3:** `README.md` и `README.en.md`, «Автоимпорт»: склад, мора, уровни и таланты меняются прямо
  во время игры; ручные правки склада заменит игра; «склад мог отстать» - перезайти через меню Паймон.
  Убрать фразу «Вход в мир заменяет склад целиком, так что правки руками между входами пропадут» (и английскую).
- [ ] **Step 4:** `ROADMAP.md`, раздел 2.2: `- [x] Живой склад: ...` одной-двумя строками в стиле соседних.
- [ ] **Step 5:** Нет длинных тире, `git diff --stat` без целиком изменённых файлов. Коммит
  `docs: живой склад в README, справке помощника и CLAUDE.md`.

### Task 9: Проверка вживую с владельцем

Не код, а сценарий. Всё по-русски, по шагам, владелец делает действия в игре.

- [ ] **Step 1: Подготовка.** Собрать помощника (`python tools/build.py --capture-only` или `cargo build --release
  --locked`), закрыть установленный Vesper (`%LOCALAPPDATA%\Programs\Vesper`, с автоимпортом) и его помощника,
  запустить `python main.py` с включённым автоимпортом **до** игры. У владельца Happ с исключением
  GenshinImpact.exe, RSC выключен, сервер Европа.
- [ ] **Step 2: Шаги разведки:** цветок, сундук, алхимия, подземелье, покупка, книги опыта, талант, руда в оружие,
  съеденный предмет. На каждом: склад в Vesper поменялся, статус «склад живой, обновлён …», плашка только там,
  где по правилам должна.
- [ ] **Step 3: Непроверенное разведкой:** возвышение персонажа (ключ 1002), созвездие (если есть что открыть),
  хрупкая и мимолётная смола. Если что-то не пришло - записать дамп (`--dump-live`) и решить с владельцем.
- [ ] **Step 4: Перезаход через меню Паймон:** в `cache/capture.log` или журнале помощника `live_check` с
  `mismatch: 0`.
- [ ] **Step 5:** Исправления по итогам - отдельными коммитами с тестами. Отчёт: что сделано, что проверено
  вживую, что осталось.
