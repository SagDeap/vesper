# Vesper

Десктоп-планировщик прокачки для Genshin Impact под Windows на Python 3.10+ (в CI 3.13) и PySide6.
Пользователь выбирает персонажей и оружие, забирает склад из игры или вводит его руками, а программа делит
материалы по приоритету (первый в плане забирает всё нужное, остаток идёт дальше) и считает алхимию 3 → 1
цепочками. Репозиторий: https://github.com/SagDeap/vesper, лицензия MIT. Сайт https://vesper-app.ru
живёт в отдельном репозитории.

Как устроен вклад в проект (форк, ветка, пул-реквест, баг-репорты) - в [CONTRIBUTING.md](CONTRIBUTING.md),
планы - в [ROADMAP.md](ROADMAP.md).

## Как работать в этом репозитории

- Ничего не пушь, не открывай пул-реквесты, не создавай релизы и не публикуй без явной просьбы человека,
  с которым работаешь. Перед этим покажи, что поменялось.
- В любых текстах (код, интерфейс, README, коммиты) не используй длинные тире (U+2014 и U+2013), только `-`.
  `updater.write_json` сам заменяет их в скачанных данных.
- Интерфейс, документация и комментарии в коде - по-русски, живым языком, без канцелярита.
- Интерфейс двуязычный (русский и английский). Новый текст на экране пишется по-русски внутри `tr()`
  (строки в константах модулей - в `N_()`, число со словом - `plural()`), английский перевод добавляется
  в `vesper/i18n_en.py`. `tests/test_i18n.py` упадёт, если перевода нет, поля `{...}` не совпадают
  или русская строка обошла `tr()`.
- Пиши в стиле соседнего кода: плотность комментариев, имена, идиомы.
- Меняешь расчёты, распределение или импорт - добавь или поправь тест в `tests/`. Тесты должны проходить.
- Не коммить личные данные и сгенерированное: `user_data.json`, `cache/`, `vesper/data/beta.json`
  (данные беты из утечек), `vesper/data/beta_names_ru.json`, `build/`, `dist/`, `capture/target/`.

## Ловушки репозитория

- **Концы строк смешанные:** часть файлов в CRLF, часть в LF, `.gitattributes` нет. Сохраняй стиль файла,
  который правишь. На Windows `Path.write_text` пишет CRLF, а `sed -i` из Git Bash может записать LF, после
  чего в диффе меняется весь файл. Проверяй `git diff --stat` перед коммитом.
- **Обратные слэши в путях Windows.** Если правишь файлы скриптом из heredoc или строкой Python, `\t`, `\r`, `\v`
  в путях вроде `..\capture\target\release` легко превращаются в управляющие символы. Так однажды сломался
  `installer/Vesper.iss`. Сейчас это ловит `tests/test_installer.py`, но лучше правь такие места напрямую.
- `installer/Vesper.iss` хранится в UTF-8 с BOM, так его читает Inno Setup.

## Команды

```bash
python -m pip install -r requirements-dev.txt    # зависимости, включая PyInstaller
python main.py                                   # запуск из исходников
python -m unittest discover -s tests -t . -v     # тесты, Qt для них не нужен
python tools/build_data.py                       # обновить базу (released.json + beta.json), --force перекачает
python tools/build.py                            # помощник capture, dist/Vesper.exe, portable, установщик
python tools/build.py --no-installer             # без Inno Setup
python tools/build.py --capture-only             # только vesper-capture.exe
cd capture && cargo test --release --locked      # тесты помощника на Rust
```

Для помощника захвата нужны Rust (https://rustup.rs) и MSVC Build Tools с C++ и Windows SDK. Без cargo Vesper
соберётся, но импорт из игры будет только через файл GOOD. Для установщика нужен Inno Setup 6 или 7.

Проверка интерфейса без окна: `QT_QPA_PLATFORM=offscreen` и `QT_QPA_FONTDIR=C:/Windows/Fonts` (без этого
нет шрифтов). Символов вроде ✗ и ⚗ в шрифтах нет, не используй их в интерфейсе. Английскую версию включает
`vesper.ui.language.apply_language("en")` до создания окон.

Импорт из игры целиком проверить можно только с запущенной игрой и правами администратора. В тестах
помощника заменяет `tests/fake_capture.py`.

## Устройство

- `vesper/gamedata.py` - модель данных (Material, Character, Weapon), `GameData.load()` сливает
  `released.json` и `beta.json` (релиз важнее по id). Константы опыта: `CHARACTER_EXP_ITEMS`, `WEAPON_EXP_ITEMS`, мора = id 202.
- `vesper/calc.py` - сколько нужно на уровни, возвышения, таланты. `LEVEL_CAPS`, `TALENT_CAPS`.
- `vesper/allocate.py` - распределение склада: сначала прямой запас, потом рекурсивный крафт с младших ступеней,
  книги опыта как пул опыта, мора последней (включая мору на крафт).
- `vesper/storage.py` - `UserState`, `PlanEntry`, сохранение (атомарно через .tmp). `resolve_entry` чинит ключ,
  когда бета-персонаж вышел в релиз (поиск по `gid`).
- `vesper/updater.py` - сборка базы: genshin-db (tarball прямо с registry.npmjs.org) и бета с static.nanoka.cc.
  Русские имена для беты `localize_beta` берёт по id с gi.yatta.moe (там только вышедшее, зато раньше genshin-db)
  и копит в `data/beta_names_ru.json` рядом с beta.json. Ручной `BETA_NAMES_RU` (по английскому имени) главнее.
- `vesper/good_import.py` - импорт GOOD. Ключи сравниваются через `good_slug` (совместим с `to_good_key` в Irminsul).
  Мора сохраняется, если её нет в экспорте.
- `vesper/capture.py` + `capture/` - встроенный импорт из игры. Помощник на Rust (основа Irminsul и
  auto-artifactarium, `capture/vendor/`) запускается через UAC и общается файлами: `status.jsonl`, `result.json`,
  `helper.log`, `stop`. Протокол, коды выхода и что делать после патча игры - в `capture/README.md`.
- `vesper/auto_import.py` + `vesper/ui/auto_import.py` - автоимпорт: тумблер в боковой панели
  (`UserState.auto_import`). Пока Vesper открыт, помощник работает с `--watch` (UAC при запуске Vesper), каждый
  `done` с новым `n` применяется как ручной импорт (`apply_good`), что изменилось - в плашке `Toast`. Данные
  помощник берёт только в окне после входа в мир (`capture/src/watch.rs`): список наград посреди игры не должен
  обнулить склад. Упавший помощник сам не перезапускается, чтобы UAC не выскакивал раз за разом.
- `vesper/farming.py` - вкладка «Сегодня» и смола: дни подземелий по серверу (сброс в 04:00), задачи фарма
  из результата распределения, забеги с алхимией и Сном мечты, раскладка по дням с густой смолой.
  Средние выпадения (8 уровень мира) взяты из Snap Hutao, источники - в комментарии у констант.
  Подземелья и боссы берутся из `released.json` (`domains`, `bosses`, у материалов - `week` и `domain`).
- `vesper/timeline.py` + `vesper/ui/timeline_tab.py` - вкладка «События». Источники: объявления игры
  (`getAnnList`/`getAnnContent` на sg-hk4e-api.hoyoverse.com, как у Snap Hutao, регион - по серверу), новости
  HoYoLAB (`getNewsList`, язык в заголовке `x-rpc-language`), сливы - манифест nanoka (только с включённым
  `UserState.show_leaks`). Даты берутся из текста объявления: `t_lc` - время сервера, `t_gl` - UTC+8. Время
  в списке зависит от языка запроса, у молитв это публикация, ему не верим. Календарь следующей версии - картинка
  из поста «Version X.Y Event Calendar», ищется по английскому заголовку. Кэш в `cache/timeline`:
  `feed_<язык>_<сервер>.json`, история сборок беты `beta.json`, картинки уменьшенными в `img/` (`ui/images.py`).
  Поменял поля - подними `timeline.SCHEMA`. Сеть идёт в `FetchWorker` (QThread), при выходе `stop_workers()`.
  Тесты - на фикстурах `tests/fixtures/timeline`.
- `vesper/netcheck.py` - проверка, не идёт ли трафик игры через VPN (TUN-адаптеры ломают захват).
- `vesper/app_update.py` + `vesper/ui/app_update_dialog.py` - обновление программы: при запуске (только в exe)
  спрашивает GitHub о последнем релизе. Установленная версия качает установщик и запускает его с
  `/SILENT /RELAUNCH=1` (в `Vesper.iss` это `IsRelaunch`), переносная качает новый exe рядом и запускает его
  с `--cleanup-old <старый exe>`. Перед запуском чистим переменные `_PYI_*`, иначе новый onefile-exe
  возьмёт временную папку старого. `VESPER_UPDATE_URL` подменяет адрес API, чтобы проверить на своём сервере.
- `vesper/i18n.py` + `vesper/i18n_en.py` - перевод. `tr("русский текст", поле=...)`, ключ - сам русский текст,
  английский лежит в словаре `EN_TEXTS`. `plural(n, "{n} день|{n} дня|{n} дней")` знает правила обоих языков
  (в переводе две формы), `fmt_int`/`fmt_short` пишут 12 345 и 420 тыс. или 12,345 и 420k. Язык хранится
  в `UserState.language`: пусто - взять из системы или из `--language=` установщика, сохранения до 2.0 - русский.
  Переключается на лету: `MainWindow.set_language` перечитывает базу и строит окно заново, `ui/language.py`
  ставит локаль Qt и перевод его стандартных кнопок. Игровые названия не переводятся словарём: `GameData`
  при загрузке берёт `name`/`name_en`, таланты, источники, тип оружия на языке интерфейса.
- `vesper/paths.py` - пути. В exe данные лежат рядом с ним (portable), если папка не пишется - `%APPDATA%\Vesper`.
  `data_file()` берёт обновлённый файл, иначе вшитый.
- `vesper/ui/` - интерфейс: `theme.py` (токены цветов, QSS, тёмный заголовок окна), `widgets.py` (общие виджеты),
  `main_window.py`, вкладки `plan_tab.py`, `inventory_tab.py`, `result_tab.py`, `today_tab.py`, диалоги.
  `onboarding.py` - знакомство при первом запуске (показывается, пока `UserState.onboarded` ложно
  и план со складом пусты; снова - «Ещё» → «Как пользоваться»).
- `installer/Vesper.iss` - Inno Setup, `Vesper.spec` - PyInstaller onefile.
- `.github/workflows/tests.yml` - тесты Python и Rust на каждый push и PR; `release.yml` - сборка и прикрепление
  exe к релизу (можно перезапустить вручную с `tag`).

## Подводные камни Qt

- Виджет без родителя при `setVisible(True)`/`show()` становится отдельным окном и мелькает белым.
  Сначала добавляй в layout, потом меняй видимость.
- Не убирай виджеты через `setParent(None)`: после `addWidget` в очереди остаётся показ, и всплывает окно.
  Используй `widgets.discard_widget` (`hide()` + `deleteLater()`) или `clear_layout`.
- Не называй атрибуты диалогов `done`, `accept`, `exec` и т.п.: они затирают методы `QDialog`.
- Поле `{text}` в строке `tr()` нельзя: это имя её параметра, будет `TypeError`.
- `theme.rgba()` возвращает строку для QSS. `QColor` её не понимает и рисует непрозрачный чёрный, поэтому
  в `paintEvent` прозрачность задавай через `QColor.setAlphaF`.
- Фоновые `QThread` держи в атрибуте, пока они работают, иначе их соберёт сборщик мусора.
- Модальный `exec()` крутит свой цикл событий. Сценарий проверки, который ждёт диалог линейным кодом, зависнет:
  двигай шаги таймером.
- `processEvents()` в сценарии проверки не выполняет `deleteLater` (зови `sendPostedEvents(None, DeferredDelete)`)
  и может не дойти до отложенного показа виджета, добавленного в уже видимое окно. В коде такой виджет
  показывай явно сразу после `addWidget`.

## Данные и расчёты

- Опыт: персонажу 1 → 90 нужно 8 362 650, оружию 5★ 1 → 90 - 9 064 450 (таблицы из AnimeGameData).
  Мора за опыт: персонаж exp/5, оружие exp/10.
- Иконки качаются лениво в `cache/icons` (gi.yatta.moe, потом enka.network, потом nanoka.cc), всего около 1200 штук и 25 МБ.
- Бета обновляется сама раз в сутки после запуска (`MainWindow._auto_update_beta`).
- В `released.json` оба языка: `name`/`name_en`, `talent_names`/`talent_names_en`, `sources`/`sources_en`,
  `weapon`/`weapon_en`. Формат - `RELEASED_SCHEMA` в `gamedata.py`: добавил поле - подними его, тогда «Обновить
  базу» перекачает старую базу, а `GameData.load` предпочтёт вшитую, если обновлённая старого формата.

## Релиз (для мейнтейнеров)

1. Поднять `__version__` в `vesper/__init__.py`: CI проверяет, что версия совпадает с тегом.
2. Отметить сделанное в ROADMAP.md, закоммитить, запушить.
3. По желанию запустить `gh workflow run release.yml --ref main` без тега: сборка без релиза, файлы будут
   в артефактах. Так кнопки скачивания на сайте не останутся без файлов, если сборка упадёт.
4. `gh release create vX.Y.Z --title "Vesper X.Y.Z" --notes-file ...`. GitHub Actions соберёт
   `VesperSetup-X.Y.Z.exe` и `Vesper-X.Y.Z-portable.exe` и прикрепит к релизу. Текст релиза пишется для людей:
   его показывает окно обновления в самой программе (Markdown). Сначала по-русски, потом строка `<!-- en -->`
   (на GitHub её не видно) и английский текст: его покажет английская версия.
5. Теги не перемещать. Если сборка упала - починить в main и перезапустить
   `gh workflow run release.yml --ref main -f tag=vX.Y.Z`.
