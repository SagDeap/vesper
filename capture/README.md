# vesper-capture

Маленький помощник для кнопки «Импорт из игры». Он слушает сетевой трафик Genshin Impact, ждёт входа
в мир и пишет склад, персонажей, оружие и мору в формате GOOD. Vesper запускает его через UAC и читает
результат из файлов, отдельно ставить Irminsul не нужно.

Захват пассивный: помощник через встроенный в Windows PktMon получает копию UDP-пакетов на портах
22101 и 22102 и ничего не отправляет ни игре, ни серверу. Права администратора нужны только потому,
что без них Windows не даёт слушать сеть.

Основа - [Irminsul](https://github.com/konkers/irminsul) и
[auto-artifactarium](https://github.com/konkers/auto-artifactarium), всё под MIT, тексты лицензий в
[THIRD_PARTY_LICENSES.txt](THIRD_PARTY_LICENSES.txt).

## Сборка

Нужны Rust (stable, https://rustup.rs) и MSVC Build Tools с C++ и Windows SDK.

```bash
cargo build --release --locked
```

Или из корня репозитория `python tools/build.py --capture-only`. Обычный `python tools/build.py` сам
соберёт помощника, если найдёт cargo, и положит его внутрь Vesper.exe и в установщик.

При сборке `build.rs` скачивает таблицы игры (id -> английские имена, типы талантов) из
anime-game-data и вшивает их в exe. Без сети можно подложить готовый файл:
`VESPER_GAME_DATA=путь\к\game_data.gz`.

## Как Vesper с ним общается

```
vesper-capture.exe --out result.json --status status.jsonl --log helper.log
                   --stop-file stop --parent-pid 1234 --timeout 900 [--disable-rsc]
```

Без `--out` результат печатается в stdout, без `--status` события идут в stderr, так что помощника
можно запускать и руками из консоли администратора.

`status.jsonl` - события по одному JSON на строку, у каждого есть `event` и `t` (секунды с запуска):

| event | когда |
| --- | --- |
| `started` | запуск, `version` |
| `rsc_disabled` | выключили RSC на карте `adapter` |
| `capturing` | PktMon слушает; `game_running` - была ли игра уже запущена |
| `game_started`, `game_closed` | игру запустили или закрыли |
| `traffic` | первый пакет игры |
| `login` | новый вход: рукопожатие с сервером |
| `decrypted` | первая расшифрованная команда |
| `need_relogin` | пакеты идут, а входа не было: игра зашла в мир раньше захвата |
| `packet_loss` | PktMon теряет пакеты (обычно из-за RSC) |
| `items`, `characters`, `mora` | нашлись склад, персонажи, мора; `count`, `command` - id команды |
| `done` | результат записан |
| `error` | `code` и `message` |
| `cancelled` | появился stop-файл или закрылся Vesper |
| `exit` | последнее событие: `code` и `reason` |

Коды выхода (те же числа в `vesper/capture.py`):

| код | что значит |
| --- | --- |
| 0 | готово, результат в `--out` |
| 1 | внутренняя ошибка |
| 2 | неправильные аргументы |
| 10 | нет прав администратора |
| 11 | PktMon не запустился |
| 20 | время вышло, игру так и не запустили |
| 21 | игра зашла в мир раньше захвата, нужно перезайти |
| 22 | вход видно, а данные не расшифровались (скорее всего, патч игры) |
| 23 | отменено |
| 24 | игра запущена, а её трафика не видно (VPN, прокси) |
| 25 | данных нет, и при этом PktMon терял пакеты (RSC) |

Результат - обычный GOOD v3 (`characters`, `weapons`, `materials`) плюс `materialIds`: те же материалы
по игровым id, мора под id 202. Артефакты не выгружаются, Vesper они не нужны.

## Что делать после патча игры

Нужные пакеты помощник находит по содержимому (`src/matchers.rs`), а не по id команд, которые игра
перемешивает каждую версию. Поэтому обычный патч его не ломает. Если всё же сломал (код 22):

1. Запустите помощника руками с `--log helper.log` и посмотрите в журнал: есть ли `login`, `decrypted`,
   какие ошибки пишет auto-artifactarium.
2. Сравните `vendor/auto-artifactarium` с upstream: обычно там новые ключи, поля в `protos.proto`
   или исправления расшифровки. Перенесите их, см. [vendor/README.md](vendor/README.md).
3. Новые ключи XOR появляются в `keys/gi.json` у Irminsul.
