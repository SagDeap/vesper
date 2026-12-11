"""Английский перевод интерфейса: русский текст из tr() -> английский.

Поля в фигурных скобках должны совпадать с русскими. У plural() формы разделены «|»: в русском
три (1, 2, 5), в английском две (1, много). Игровые термины - как в английской версии игры:
Original Resin, Condensed Resin, Domain of Mastery, Blossom of Wealth и т.д.
Полноту перевода проверяет tests/test_i18n.py.
"""

EN_TEXTS: dict[str, str] = {
    # --- названия групп, дней и серверов (gamedata, farming)
    "Мора и опыт": "Mora & EXP",
    "Камни возвышения": "Ascension Gems",
    "Материалы боссов": "Boss Materials",
    "Диковинки регионов": "Local Specialties",
    "Материалы с обычных врагов": "Common Enemy Drops",
    "Книги талантов": "Talent Books",
    "Материалы еженедельных боссов": "Weekly Boss Materials",
    "Корона прозрения": "Crown of Insight",
    "Материалы возвышения оружия": "Weapon Ascension Materials",
    "Материалы с элитных врагов": "Elite Enemy Drops",
    "Прочее": "Other",
    "Пн · Чт · Вс": "Mon · Thu · Sun",
    "Вт · Пт · Вс": "Tue · Fri · Sun",
    "Ср · Сб · Вс": "Wed · Sat · Sun",
    "Европа": "Europe",
    "Азия": "Asia",
    "Америка": "America",
    "понедельник": "Monday",
    "вторник": "Tuesday",
    "среда": "Wednesday",
    "четверг": "Thursday",
    "пятница": "Friday",
    "суббота": "Saturday",
    "воскресенье": "Sunday",
    "Пн": "Mon",
    "Вт": "Tue",
    "Ср": "Wed",
    "Чт": "Thu",
    "Пт": "Fri",
    "Сб": "Sat",
    "Вс": "Sun",

    # --- обновление базы (updater)
    "{label} {done} / {total} МБ": "{label} {done} / {total} MB",
    "Проверяю версию genshin-db…": "Checking the genshin-db version…",
    "genshin-db {version} уже актуален": "genshin-db {version} is up to date",
    "Скачиваю genshin-db {version}…": "Downloading genshin-db {version}…",
    "Разбираю данные genshin-db…": "Reading genshin-db data…",
    "Релиз: {characters} персонажей, {weapons} оружий (игра {game})":
        "Released: {characters} characters, {weapons} weapons (game {game})",
    "Загружаю манифест беты (nanoka.cc)…": "Loading the beta manifest (nanoka.cc)…",
    "Бета-персонаж {name}…": "Beta character {name}…",
    "Бета-оружие {name}…": "Beta weapon {name}…",
    "Бета {version}: {characters} персонажей, {weapons} оружий, {materials} новых материалов":
        "Beta {version}: {characters} characters, {weapons} weapons, {materials} new materials",
    "Русские имена с gi.yatta.moe недоступны: {error}": "Russian names from gi.yatta.moe are unavailable: {error}",
    "Ищу русские имена (gi.yatta.moe)…": "Looking up Russian names (gi.yatta.moe)…",
    "Русские имена: {found} из {total}": "Russian names: {found} of {total}",
    "нет релизной базы": "the released database is missing",
    "Бета-данные недоступны: {error}": "Beta data is unavailable: {error}",

    # --- импорт из игры: объяснения кодов выхода помощника (capture)
    "Нужны права администратора": "Administrator rights are required",
    "Без них Windows не даёт слушать сеть. В окне контроля учётных записей нажмите «Да».":
        "Without them Windows won't let Vesper listen to the network. Click \"Yes\" in the User Account Control "
        "window.",
    "Не запустился захват": "Capture didn't start",
    "PktMon, встроенный в Windows перехватчик пакетов, не включился. Попробуйте ещё раз. "
    "Если не поможет, приложите к issue журнал из папки cache (capture.log).":
        "PktMon, the packet monitor built into Windows, didn't turn on. Try again. If that doesn't help, attach "
        "the log from the cache folder (capture.log) to an issue.",
    "Игру так и не запустили": "The game was never started",
    "Время ожидания вышло. Нажмите «Начать» ещё раз и зайдите в игру.":
        "The wait timed out. Click \"Start\" again and log in to the game.",
    "Захват не застал запуск игры": "The capture missed the game's launch",
    "Ключ шифрования игра получает только при первом входе в мир после запуска, а захват "
    "начался позже. Перезаход через меню Паймон тут не поможет: нажмите «Начать» ещё раз, "
    "закройте игру целиком и запустите её снова.":
        "The game only gets its encryption key on the first login after launch, and the capture started later. "
        "Logging out through the Paimon Menu won't help here: click \"Start\" again, close the game completely "
        "and launch it again.",
    "Трафика игры не видно": "No game traffic",
    "Игра запущена, но её пакеты до сетевой карты не доходят. Почти всегда это VPN или прокси: "
    "выключите его или уберите из него GenshinImpact.exe и попробуйте снова.":
        "The game is running, but its packets don't reach the network adapter. It's almost always a VPN or "
        "a proxy: turn it off or exclude GenshinImpact.exe from it and try again.",
    "Windows теряет пакеты": "Windows is dropping packets",
    "Сетевая карта склеивает пакеты (RSC), и часть данных пропала. Включите пункт "
    "«На время импорта отключить RSC» и попробуйте снова.":
        "The network adapter coalesces packets (RSC), and some data was lost. Turn on \"Turn off RSC on "
        "the network adapter during the import\" and try again.",
    " Ещё Windows теряла пакеты, это тоже могло помешать.": " Windows was also dropping packets, which may "
                                                            "have got in the way too.",
    "Данные не расшифровались": "Couldn't decrypt the data",
    "Вход в игру видно, а склад прочитать не вышло. Скорее всего, игра обновилась и помощнику "
    "нужно обновление: обычно оно выходит через несколько дней после патча. Пока можно "
    "импортировать файл GOOD вручную.":
        "The login is visible, but the inventory couldn't be read. Most likely the game has been updated and "
        "the helper needs an update too: it usually comes out a few days after a patch. Meanwhile you can "
        "import a GOOD file manually.",
    "Помощник завершился с ошибкой": "The helper exited with an error",
    "Код выхода {code}. Журнал лежит в cache/capture.log.": "Exit code {code}. The log is in cache/capture.log.",

    # --- обновление программы и импорт GOOD (app_update, good_import)
    "файл скачался не полностью ({size} из {total} байт)": "the file is incomplete ({size} of {total} bytes)",
    "контрольная сумма не совпала с той, что на GitHub": "the checksum doesn't match the one on GitHub",
    "Windows не дала запустить установщик с правами администратора":
        "Windows didn't allow the installer to run with administrator rights",
    "Это не похоже на экспорт GOOD: в данных нет поля \"format\": \"GOOD\".":
        "This doesn't look like a GOOD export: there is no \"format\": \"GOOD\" field in the data.",
    "неизвестно": "unknown",

    # --- главное окно (main_window)
    "План": "Plan",
    "Склад": "Inventory",
    "Распределение": "Allocation",
    "Сегодня": "Today",
    "планировщик прокачки": "level-up planner",
    "Алхимия 3 → 1": "Crafting 3 → 1",
    "Если старших материалов не хватает, крафтить их из младших":
        "If higher-tier materials run short, craft them from lower tiers",
    "Обновить базу": "Update database",
    "Добавлено в план:": "Added to plan:",
    "{name}. Цель в конце списка, поменять её можно на экране «План».":
        "{name}. It's at the end of the list, you can change it on the Plan tab.",
    "Ещё": "More",
    "Импорт склада из игры…": "Import inventory from the game…",
    "Экспорт плана и склада…": "Export plan and inventory…",
    "Импорт плана и склада…": "Import plan and inventory…",
    "Скачать все иконки…": "Download all icons…",
    "Открыть папку с данными": "Open data folder",
    "Язык": "Language",
    "Как пользоваться": "How to use",
    "Проверить обновления": "Check for updates",
    "О программе": "About",
    "Релиз {game} · genshin-db {db}": "Released {game} · genshin-db {db}",
    "<span style='color:{color}'>Бета {version} · новых: {count}</span>":
        "<span style='color:{color}'>Beta {version} · new: {count}</span>",
    "Бета не загружена": "Beta not loaded",
    "База": "Database",
    "Не удалось загрузить обновлённые данные:\n{error}": "Couldn't load the updated data:\n{error}",
    "Импорт": "Import",
    "Обновления": "Updates",
    "У вас последняя версия: Vesper {version}.": "You have the latest version: Vesper {version}.",
    "Не получилось проверить обновления:\n{error}": "Couldn't check for updates:\n{error}",
    "Обновление": "Update",
    "Не получилось запустить {name}:\n{error}": "Couldn't start {name}:\n{error}",
    "проверяю бету…": "checking the beta…",
    "Сохранение…": "Saving…",
    "Сохранено": "Saved",
    "Не удалось сохранить: {error}": "Couldn't save: {error}",
    "Экспорт": "Export",
    "Заменить текущий план и склад данными из файла?": "Replace the current plan and inventory with the file's data?",
    "Не удалось прочитать файл:\n{error}": "Couldn't read the file:\n{error}",
    "<b>Vesper {version}</b>, планировщик прокачки для Genshin Impact.":
        "<b>Vesper {version}</b>, a level-up planner for Genshin Impact.",
    "Данные игры {game}: <a href='https://github.com/theBowja/genshin-db'>genshin-db</a> {db}, обновлены {built}.":
        "Game data {game}: <a href='https://github.com/theBowja/genshin-db'>genshin-db</a> {db}, updated {built}.",
    "Бета {version}: nanoka.cc, обновлена {built}.": "Beta {version}: nanoka.cc, updated {built}.",
    "Иконки берутся с gi.yatta.moe, enka.network и nanoka.cc и хранятся в папке cache.":
        "Icons come from gi.yatta.moe, enka.network and nanoka.cc and are kept in the cache folder.",
    "Бета взята из утечек и к релизу может поменяться. Проект не связан с HoYoverse.":
        "Beta data comes from leaks and may change before release. This project is not affiliated with HoYoverse.",

    # --- общие подписи (common)
    "Ур. {cur} → {tgt}": "Lv. {cur} → {tgt}",
    "таланты {cur} → {tgt}": "talents {cur} → {tgt}",
    "для: {name}": "for: {name}",
    "Опыт персонажа": "Character EXP",
    "Опыт оружия": "Weapon EXP",
    "(бета)": "(beta)",
    "Подземелье: {days}": "Domain: {days}",
    "Где добыть:": "Where to get:",
    "С кого фармить:": "Farm from:",
    "элитный враг": "elite enemy",
    "Разновидности:": "Variants:",
    "Со склада: {items}": "From inventory: {items}",
    "Не хватает: {n} ({items})": "Missing: {n} ({items})",
    "Нужно: {n}": "Needed: {n}",
    "(в т.ч. на крафт: {n})": "(including {n} for crafting)",
    "Скрафтить: {n}": "Craft: {n}",
    "Не хватает: {n}": "Missing: {n}",
    "+{n} крафт": "+{n} craft",

    # --- «успеваете ли» к молитве (common, plan_tab, today_tab)
    "не хватит ~{n} дня|не хватит ~{n} дней|не хватит ~{n} дней": "~{n} day short|~{n} days short",
    "успеете к {date}": "ready by {date}",
    "успеете к ~{date}": "ready by ~{date}",
    "успеете до {date}": "ready before {date}",
    "Из беты: выйдет примерно {date}, с версией {version}.":
        "From the beta: expected around {date}, with version {version}.",
    "Из беты: выйдет примерно {date}, со следующей версией.":
        "From the beta: expected around {date}, with the next version.",
    "Дата примерная: версии выходят раз в 6 недель, а молитва может быть и во второй половине версии.":
        "The date is approximate: versions come out every 6 weeks, and the banner may be in the second half.",
    "{wish} уже идёт, до {date}.": "{wish} is running until {date}.",
    "{wish} - с {date}.": "{wish} - from {date}.",
    "На эту цель и всех, кто выше по приоритету, смола больше не нужна.":
        "No more resin needed for this goal and everyone above it in priority.",
    "Нафармить на эту цель и всех, кто выше по приоритету: ~{days}.":
        "Farming for this goal and everyone above it in priority: ~{days}.",
    "Без еженедельных боссов - ~{days}: их можно бить только раз в неделю.":
        "Without weekly bosses - ~{days}: they can only be fought once a week.",
    "Осталось только с еженедельных боссов, а их можно бить раз в неделю.":
        "Only weekly boss drops are left, and those bosses can be fought once a week.",
    "До конца молитвы: {days}.": "Until the banner ends: {days}.",
    "До молитвы: {days}.": "Until the banner: {days}.",
    "Чтобы успеть, поднимите цель выше в плане или тратьте больше смолы в день.":
        "To make it, move the goal up in the plan or spend more resin per day.",
    "Считается по смоле, как на экране «Сегодня»: враги и диковинки не в счёт.":
        "Counted by resin, like on the Today tab: enemy drops and local specialties aren't included.",
    "К молитвам": "For upcoming banners",

    # --- экран «План» (plan_tab)
    "Обычная атака": "Normal Attack",
    "Элементальный навык": "Elemental Skill",
    "Взрыв стихии": "Elemental Burst",
    "БЕТА": "BETA",
    "✓ всё есть": "✓ all set",
    "не участвует в расчёте": "not counted",
    "План пуст.\nНажмите «Персонаж» или «Оружие» сверху,\nчтобы добавить первую цель.":
        "The plan is empty.\nClick \"Character\" or \"Weapon\" above\nto add your first goal.",
    "возвышен": "ascended",
    "Возвышение на этом уровне уже сделано.\nНапример, 80 и «возвышен» значит, что можно качать до 90.":
        "The ascension at this level is already done.\nFor example, 80 and \"ascended\" means you can level up to 90.",
    "фаза возвышения {phase} из {total}": "ascension phase {phase} of {total}",
    "Здесь настраивается цель прокачки": "Set up a level-up goal here",
    "Добавьте персонажа или оружие кнопками сверху\nи выберите карточку слева.":
        "Add a character or a weapon with the buttons above\nand pick a card on the left.",
    "Убрать из плана": "Remove from plan",
    "Это бета: данные из утечек, к релизу материалы могут поменяться.":
        "This is beta: the data comes from leaks, and the materials may change before release.",
    "Уровень и возвышение": "Level and ascension",
    "Сейчас": "Current",
    "Цель": "Target",
    "Быстро:": "Quick:",
    "до {level}": "to {level}",
    "Таланты": "Talents",
    "Все до:": "All to:",
    "Для персонажа": "For character",
    "Что нужно": "What's needed",
    "✓ есть": "✓ have",
    "+N крафт": "+N craft",
    "−N не хватает": "−N missing",
    "(с учётом приоритета и склада)": "(based on priority and inventory)",
    "Оружие · {type}": "Weapon · {type}",
    "не выбран": "not selected",
    "(другой тип оружия)": "(different weapon type)",
    "Таланты до {top} требуют фазы возвышения {need}, а цель по уровню - фаза {phase} "
    "(максимум таланта {cap}). Материалы посчитаны, но в игре сначала нужно возвысить персонажа.":
        "Talents up to {top} need ascension phase {need}, but the level target is phase {phase} "
        "(talent cap {cap}). The materials are counted, but in the game you'll have to ascend the character first.",
    "цель выключена": "goal is off",
    "всё есть ✓": "all set ✓",
    "обеспечено {pct}%": "covered {pct}%",
    "Ничего не нужно, цель уже достигнута.": "Nothing needed, the goal is already reached.",
    "План прокачки": "Level-up plan",
    "Порядок карточек и есть приоритет: кто выше, тот первым забирает ресурсы.":
        "Card order is the priority: whoever is higher gets the resources first.",
    "Персонаж": "Character",
    "Оружие": "Weapon",
    "Выше по приоритету": "Higher priority",
    "Ниже по приоритету": "Lower priority",
    "Убрать из плана (Delete)": "Remove from plan (Delete)",
    "карточки можно перетаскивать": "cards can be dragged",
    "Убрать «{name}» из плана?": "Remove \"{name}\" from the plan?",

    # карточка цели картинкой (ui/share_card, share_dialog)
    "Собрано": "Collected",
    "Цель уже достигнута": "Goal already reached",
    "Поделиться": "Share",
    "Поделиться картинкой": "Share as image",
    "Картинку можно вставить в Discord или Telegram через Ctrl+V.":
        "Paste the image into Discord or Telegram with Ctrl+V.",
    "Готовлю картинку…": "Preparing the image…",
    "Скопировать": "Copy",
    "Скопировано": "Copied",
    "Сохранить PNG…": "Save PNG…",
    "Сохранить картинку": "Save image",
    "Картинка PNG (*.png)": "PNG image (*.png)",
    "Не удалось сохранить файл.": "Couldn't save the file.",

    # --- экран «Склад» (inventory_tab)
    "нужно {n}": "need {n}",
    "Сколько у вас сейчас материалов. Всё сохраняется само.": "How many materials you have now. Everything saves automatically.",
    "Обнулить": "Reset",
    "Импорт из игры": "Import from game",
    "Забрать склад, уровни персонажей и мору прямо из игры или из файла GOOD":
        "Get your inventory, character levels and Mora straight from the game or from a GOOD file",
    "Нужное для плана": "Needed for plan",
    "Все материалы": "All materials",
    "Поиск материала": "Search materials",
    "В плане пока пусто. Добавьте цели на вкладке «План» или включите «Все материалы».":
        "The plan is empty for now. Add goals on the Plan tab or switch to \"All materials\".",
    "Обнулить склад": "Reset inventory",
    "Обнулить все материалы на складе?": "Set all inventory materials to zero?",
    "{title}: нужно <b>{n}</b> ({items})": "{title}: need <b>{n}</b> ({items})",
    "Книги опыта и руда считаются по сумме опыта, а не поштучно.":
        "EXP books and enhancement ores are counted by total EXP, not one by one.",

    # --- экран «Распределение» (result_tab)
    "Как склад делится между целями: по приоритету и с учётом алхимии.":
        "How the inventory is split between goals: by priority and with crafting.",
    "целей в расчёте": "goals counted",
    "полностью обеспечены": "fully covered",
    "видов не хватает": "kinds missing",
    "крафтов": "crafts",
    "Крафт": "Craft",
    "Фарм": "Farm",
    "Останется": "Leftover",
    "Скопировать список фарма": "Copy the farming list",
    "Алхимия 3 → 1. Внутри цепочки идите по порядку: сначала младшие ступени.":
        "Crafting 3 → 1. Within a chain, go in order: lower tiers first.",
    "Чего не хватит на весь план, даже со складом и крафтом.":
        "What the whole plan will still be missing, even with your inventory and crafting.",
    "Что останется на складе после прокачки всех целей.": "What will be left in your inventory after all goals are done.",
    "крафтов · {n} моры": "crafts · {n} Mora",
    "(алхимия выключена)": "(crafting off)",
    "не хватает: {n}": "missing: {n}",
    "Свернуть / развернуть": "Collapse / expand",
    "Нет целей в расчёте": "No goals to count",
    "Добавьте персонажей или оружие на экране «План».": "Add characters or weapons on the Plan tab.",
    "{n} моры": "{n} Mora",
    "Крафт не нужен": "No crafting needed",
    "Алхимия выключена": "Crafting is off",
    "бета": "beta",
    "Всего хватает!": "You have everything!",
    "Склад будет пуст": "The inventory will be empty",

    # --- экран «Сегодня» (today_tab)
    "Материалы оружия": "Weapon Materials",
    "Боссы": "Bosses",
    "Еженедельные боссы": "Weekly Bosses",
    "Цветы богатства": "Blossoms of Wealth",
    "Цветы откровения": "Blossoms of Revelation",
    "{n} раз|{n} раза|{n} раз": "{n} time|{n} times",
    "{n} забег|{n} забега|{n} забегов": "{n} run|{n} runs",
    "{n} день|{n} дня|{n} дней": "{n} day|{n} days",
    "среду": "Wednesday",
    "пятницу": "Friday",
    "субботу": "Saturday",
    "{n} густая|{n} густых|{n} густых": "{n} condensed|{n} condensed",
    "заход за 40": "run for 40",
    "1 заход": "1 run",
    "заход": "run",
    "{n} награда|{n} награды|{n} наград": "{n} reward|{n} rewards",
    "{rewards} по 20 смолы: {passes}.": "{rewards} at 20 Resin each: {passes}.",
    "Густая смола берёт 3 награды за проход, заход за 40 - 2, обычный - 1.":
        "Condensed Resin claims 3 rewards per clear, a run for 40 Resin - 2, a regular run - 1.",
    "Смолы уходит столько же, проходов меньше.": "Same resin, fewer clears.",
    "сегодня": "today",
    "завтра": "tomorrow",
    "План на {when}": "Plan for {when}",
    "По плану смола к этому дню уже не понадобится": "By this day the plan won't need any more resin",
    "В этот день тратить смолу некуда": "Nothing to spend resin on this day",
    "Сделайте из неё густую про запас: нужные подземелья откроются в другие дни.":
        "Turn it into Condensed Resin for later: the domains you need open on other days.",
    "по 40 смолы": "40 Resin each",
    "1 раз": "once",
    "за {n} смолы": "for {n} Resin",
    "Каждый день - {rewards} в подземельях и цветах: {passes}.":
        "Every day - {rewards} in domains and blossoms: {passes}.",
    "{n} неделя|{n} недели|{n} недель": "{n} week|{n} weeks",
    "{n} смолы": "{n} Resin",
    "Что фармить сегодня": "What to farm today",
    "Сервер": "Server",
    "От сервера зависит, когда начинается новый день: в 04:00 по времени сервера":
        "The server decides when a new day starts: at 04:00 server time",
    "Смола на весь план": "Resin for the whole plan",
    "Смолы в день": "Resin per day",
    "Сколько смолы вы тратите за день: 180 восстанавливается само (1 за 8 минут),\n"
    "остальное - хрупкая смола и покупка за камни истока.\n"
    "Густую считать не нужно: в неё уходит всё, что тратится на подземелья и цветы,\n"
    "и то, что сегодня некуда потратить (до 5 штук).":
        "How much resin you spend per day: 180 regenerates on its own (1 every 8 minutes),\n"
        "the rest comes from Fragile Resin and Primogem refills.\n"
        "No need to count Condensed Resin: everything spent on domains and blossoms goes into it,\n"
        "and so does resin you have nothing to spend on today (up to 5).",
    "Запас сейчас": "In stock now",
    "Тратится на что угодно, сверх смолы в день": "Spent on anything, on top of the resin per day",
    "Оригинальной": "Original Resin",
    "Счётчик смолы в игре прямо сейчас: сама восстанавливается до 200, по 1 за 8 минут":
        "The in-game resin counter right now: regenerates on its own up to 200, 1 every 8 minutes",
    "Оригинальная - та смола, что восстанавливается сама: 1 за 8 минут, до 200.\n"
    "Сколько её сейчас, видно в игре на карте, вверху справа.":
        "Original Resin is the one that regenerates on its own: 1 every 8 minutes, up to 200.\n"
        "You can see how much you have right now on the in-game map, top right.",
    "Хрупкой, шт.": "Fragile Resin",
    "Хрупкая смола: восполняет 60 оригинальной и не сгорает.\n"
    "Импорт склада из игры подставляет её сам":
        "Fragile Resin: restores 60 Original Resin and never expires.\n"
        "The inventory import from the game fills it in",
    "Мимолётной, шт.": "Transient Resin",
    "Мимолётная смола: тоже восполняет 60, даётся за события и сгорает к сроку.\n"
    "Импорт склада из игры подставляет её сам":
        "Transient Resin: also restores 60, comes from events and expires on its date.\n"
        "The inventory import from the game fills it in",
    " (сегодня)": " (today)",
    "{day}{today} · сервер {server}: что открыто и чего не хватает по плану":
        "{day}{today} · {server} server: what's open and what the plan is missing",
    "не хватает": "missing",
    "Для: {names}": "For: {names}",
    "Подземелья": "Domains",
    "в воскресенье открыты все": "all are open on Sunday",
    "сегодня открыты все": "all are open today",
    "В этот день из подземелий ничего не нужно": "Nothing needed from domains on this day",
    "Книги и материалы оружия, которых не хватает, падают в другие дни - они ниже.":
        "The talent books and weapon materials you're missing drop on other days - see below.",
    "Книг и материалов оружия на план хватает.": "You have enough talent books and weapon materials for the plan.",
    "каждого - раз в неделю, три первых - за 30 смолы": "each once a week, the first three for 30 Resin",
    "Еженедельный босс из беты": "Weekly boss from the beta",
    "Какой босс - станет известно ближе к выходу": "Which boss it is will be known closer to release",
    "Выпадает случайный из трёх материалов, лишнее меняется Сном мечты":
        "Drops a random one of three materials, extras are traded with Dream Solvent",
    "Выпадает случайный из трёх материалов": "Drops a random one of three materials",
    "Материалов еженедельных боссов хватает": "You have enough weekly boss materials",
    "В другие дни": "On other days",
    "{name}: не хватает {n}": "{name}: missing {n}",
    "Смола не нужна": "No resin needed",
    "Всё, что добывается смолой, на план уже есть.": "You already have everything resin can get for this plan.",
    "{resin} смолы при {per_day} в день": "{resin} Resin at {per_day} a day",
    ", из них {n} из запаса": ", {n} of it from your stock",
    "Дольше, чем {days}: нужные подземелья открыты не каждый день.":
        "Longer than {days}: the domains you need aren't open every day.",
    "Еженедельные боссы займут не меньше: {weeks}. Каждого можно бить раз в неделю.":
        "Weekly bosses will take at least {weeks}. Each can be challenged once a week.",
    "Только еженедельные боссы: {resin} смолы, каждого - раз в неделю.":
        "Weekly bosses only: {resin} Resin, each once a week.",
    "Не хватает моры: {n}": "Mora missing: {n}",
    "На алхимию из того, что нафармите: {n}": "For crafting what you farm: {n}",
    "Выпадет в подземельях и с боссов: −{n}": "Drops from domains and bosses: −{n}",
    "{n} опыта персонажа": "{n} Character EXP",
    "{n} босс, раз в неделю|{n} босса, раз в неделю|{n} боссов, раз в неделю":
        "{n} boss, once a week|{n} bosses, once a week",
    "{n} босс|{n} босса|{n} боссов": "{n} boss|{n} bosses",
    "{n} подземелье|{n} подземелья|{n} подземелий": "{n} domain|{n} domains",
    "Смолой не добыть {materials}: враги, диковинки, камни возвышения. Список - в «Распределение» → «Фарм».":
        "Resin can't get {materials}: enemy drops, local specialties, ascension gems. "
        "See the list in Allocation → Farm.",
    "{n} материал|{n} материала|{n} материалов": "{n} material|{n} materials",
    "Опыт оружия (руда усиления) за смолу не падает.": "Weapon EXP (enhancement ore) doesn't drop for resin.",
    "Забег - одна награда за 20 смолы. Густой смолой за проход берётся 3 награды, за 40 смолы - 2: "
    "проходов меньше, а смолы столько же. Густую нельзя тратить на боссов, зато в неё можно "
    "отложить смолу до дня, когда откроется нужное подземелье.":
        "A run is one reward for 20 Resin. With Condensed Resin a clear claims 3 rewards, for 40 Resin - 2: "
        "fewer clears, same resin. Condensed Resin can't be spent on bosses, but you can store resin in it "
        "until the day the domain you need opens.",
    "Оценка по средним выпадениям на 8 уровне мира, подземелья IV ступени, с алхимией 3 → 1 и Сном мечты.":
        "Estimated from average drops at World Level 8, level IV domains, with Crafting 3 → 1 and Dream Solvent.",
    "Оценка по средним выпадениям на 8 уровне мира, подземелья IV ступени, без алхимии.":
        "Estimated from average drops at World Level 8, level IV domains, without crafting.",
    "Мора, которая выпадет попутно, вычтена.": "Mora that drops along the way is subtracted.",

    # --- экран «События» (timeline_tab)
    "События": "Events",
    "янв": "Jan", "фев": "Feb", "мар": "Mar", "апр": "Apr", "мая": "May", "июн": "Jun",
    "июл": "Jul", "авг": "Aug", "сен": "Sep", "окт": "Oct", "ноя": "Nov", "дек": "Dec",
    "{day} {month}": "{month} {day}",
    "Уведомления": "Notices",
    "Информация": "Info",
    "Сливы": "Leaks",
    "Уведомление": "Notice",
    "Событие": "Event",
    "Слив": "Leak",
    "Что происходит в игре": "What's on in the game",
    "Показывать будущих персонажей и оружие из беты и записи о новых сборках.\n"
    "Это утечки: до выхода всё может поменяться.":
        "Show upcoming characters and weapons from the beta and entries about new builds.\n"
        "These are leaks: anything can change before release.",
    "Версия {name} до {date}": "Version {name} until {date}",
    "{what}, ещё {left}": "{what}, {left} left",
    "сервер {server}": "{server} server",
    "Обновляю…": "Updating…",
    "Нет связи, данные от {time}": "Offline, data from {time}",
    "Обновлено {time}": "Updated {time}",
    "сегодня в {time}": "today at {time}",
    "{date} в {time}": "{date}, {time}",
    "Загружаю объявления игры и новости…": "Loading in-game announcements and news…",
    "Не получилось загрузить события": "Couldn't load the events",
    "Нужен интернет: события берутся из объявлений игры, новости - с HoYoLAB.":
        "An internet connection is needed: events come from the in-game announcements, news from HoYoLAB.",
    "Повторить": "Try again",
    "Молитвы и события": "Wishes and events",
    "время сервера, по клику - объявление целиком": "server time, click for the full announcement",
    "В объявлениях игры сейчас нет событий.": "There are no events in the in-game announcements right now.",
    "Молитвы": "Wishes",
    "версия {name}": "version {name}",
    "новая версия": "new version",
    "закончилось {date}": "ended {date}",
    "с {date}": "from {date}",
    "до {date}": "until {date}",
    "{until}, ещё {left}": "{until}, {left} left",
    "{dates}, время сервера {server}": "{dates}, {server} server time",
    "Начинается с выходом обновления.": "Starts with the update.",
    "Добавить в план": "Add to plan",
    "{name} - уже в плане": "{name} - already in your plan",
    "✓ В плане": "✓ In plan",
    "В план": "Add",
    "Уже есть в плане": "Already in your plan",
    "Добавить в конец плана с целями по умолчанию, поменять их можно на экране «План».":
        "Add to the end of your plan with default goals, you can change them on the Plan tab.",
    "Загружаю картинку…": "Loading the picture…",
    "Версия {version}: календарь со стрима": "Version {version}: calendar from the livestream",
    "Картинка из конца стрима с официального HoYoLAB, опубликована {date}. Точные даты событий и молитв "
    "появятся в объявлениях игры за пару дней до обновления, тогда они встанут на полоски выше.":
        "The picture from the end of the livestream, posted on the official HoYoLAB on {date}. Exact dates of events "
        "and wishes appear in the in-game announcements a couple of days before the update, and then they show up "
        "on the timeline above.",
    "Открыть крупно": "View full size",
    "На HoYoLAB": "On HoYoLAB",
    "В бете {version}": "In beta {version}",
    "слив": "leak",
    "Из утечек бета-версии (nanoka.cc), до релиза всё может поменяться.":
        "From beta leaks (nanoka.cc), anything can change before release.",
    "Когда выйдут, неизвестно.": "Release dates are unknown.",
    "Скорее всего, выйдут с версией {version}, примерно {date}.":
        "Most likely they'll come with version {version}, around {date}.",
    "Скорее всего, выйдут со следующей версией, примерно {date}.":
        "Most likely they'll come with the next version, around {date}.",
    "Бета ещё не загружена: Vesper скачивает её при запуске раз в сутки.":
        "The beta isn't loaded yet: Vesper downloads it at startup once a day.",
    "Новости": "News",
    "Пока пусто": "Nothing here yet",
    "{title}\n\nОткроется в браузере": "{title}\n\nOpens in the browser",
    "оружие: {names}": "weapons: {names}",
    "{n} набор артефактов|{n} набора артефактов|{n} наборов артефактов": "{n} artifact set|{n} artifact sets",
    "{n} новый враг|{n} новых врага|{n} новых врагов": "{n} new enemy|{n} new enemies",
    "Бета {build}: {names}": "Beta {build}: {names}",
    "Бета {build}: {what}": "Beta {build}: {what}",

    # --- запуск (app)
    "Сохранение повреждено": "Save file is damaged",
    "Не получилось прочитать {file}:\n{error}\n\nФайл переименован в {backup}, план начнётся с чистого листа.":
        "Couldn't read {file}:\n{error}\n\nThe file was renamed to {backup}, the plan will start from scratch.",

    # --- окно новой версии программы (app_update_dialog)
    "GitHub ответил что-то непонятное": "GitHub sent an unexpected response",
    "Обновление Vesper": "Vesper update",
    "Вышла Vesper {version}": "Vesper {version} is out",
    "У вас {version}. Что нового:": "You have {version}. What's new:",
    "Описания нет, подробности на странице релиза.": "No description, see the release page for details.",
    "Обновиться само не получится: папка с программой закрыта на запись. Скачайте новую версию "
    "со страницы релиза.":
        "Vesper can't update itself: its folder is read-only. Download the new version from the release page.",
    "Вы запустили Vesper из исходников: подтяните изменения из git.":
        "You're running Vesper from source: pull the changes from git.",
    "Скачайте новую версию со страницы релиза.": "Download the new version from the release page.",
    "Vesper скачает установщик, поставит его поверх и откроется снова. План и склад сохранятся.":
        "Vesper will download the installer, install it over this version and open again. "
        "Your plan and inventory will be kept.",
    "Vesper скачает {name} в ту же папку, откроет его, а старый файл удалит. План и склад сохранятся.":
        "Vesper will download {name} to the same folder, open it and delete the old file. "
        "Your plan and inventory will be kept.",
    "Пропустить эту версию": "Skip this version",
    "Позже": "Later",
    "Открыть страницу релиза": "Open release page",
    "Обновить": "Update",
    "Не получилось создать файл: {error}": "Couldn't create the file: {error}",
    "Отмена": "Cancel",
    "Скачиваю {name}…": "Downloading {name}…",
    "Скачиваю {name}: {done} из {total} МБ": "Downloading {name}: {done} of {total} MB",
    "Не получилось скачать: {error}": "Download failed: {error}",
    "Скачанный файл повреждён: {problem}. Попробуйте ещё раз.": "The downloaded file is damaged: {problem}. Try again.",
    "Не получилось сохранить файл: {error}": "Couldn't save the file: {error}",
    "Попробовать снова": "Try again",
    "Скачивание отменено.": "Download canceled.",

    # --- загрузка иконок (icon_download)
    "Загрузка иконок": "Downloading icons",
    "Скачаем иконки персонажей, оружия, материалов и врагов на диск, чтобы потом всё открывалось сразу и без интернета.":
        "Vesper will save character, weapon, material and enemy icons to disk, so everything opens instantly "
        "and works offline.",
    "Скачано {done} из {total}": "Downloaded {done} of {total}",
    " · не удалось: {n}": " · failed: {n}",
    "Готово: {done} из {total}. {failed} не скачались, программа догрузит их позже, когда понадобятся.":
        "Done: {done} of {total}. {failed} failed to download, Vesper will fetch them later when needed.",
    "Готово, все {total} иконок скачаны.": "Done, all {total} icons downloaded.",
    "Готово": "Done",

    # --- обновление базы (update_dialog)
    "Обновление базы": "Database update",
    "Сначала нужно скачать игровые данные, это около 40 МБ.": "First, the game data needs to be downloaded, about 40 MB.",
    "Вышедшие персонажи и оружие берутся из genshin-db, оттуда же русские названия и рецепты алхимии. "
    "Их качаем, только если вышла новая версия.":
        "Released characters and weapons come from genshin-db, along with their names and crafting recipes. "
        "It's downloaded only when a new version is out.",
    "Бета приходит с nanoka.cc: персонажи, оружие и материалы из утечек. Названия там пока на английском.":
        "The beta comes from nanoka.cc: characters, weapons and materials from leaks.",
    "Скачать genshin-db заново, даже если версия та же": "Download genshin-db again, even if the version is the same",
    "Закрыть": "Close",
    "Готово. Релиз: игра {game} (genshin-db {db}).": "Done. Released: game {game} (genshin-db {db}).",
    "нет новых": "nothing new",
    "Бета {version}: {names}.": "Beta {version}: {names}.",
    "Бету загрузить не удалось: {error}": "Couldn't load the beta: {error}",
    "Не получилось: {error}\nПроверьте интернет и попробуйте ещё раз.":
        "Failed: {error}\nCheck your internet connection and try again.",

    # --- выбор персонажа и оружия (pickers)
    "Поиск по названию (рус. или англ.)": "Search by name",
    "{title}: все": "{title}: all",
    "Все": "All",
    "Вышедшие": "Released",
    "Бета": "Beta",
    "Бета: данные из утечек, к релизу могут поменяться": "Beta: data from leaks, may change before release",
    "Уже в плане": "Already in the plan",
    "Добавить": "Add",
    "Найдено: {n} · двойной клик добавляет в план": "Found: {n} · double-click adds to the plan",
    "Выбор персонажа": "Choose a character",
    "Стихия": "Element",
    "Редкость": "Rarity",
    "Выбор оружия": "Choose a weapon",
    "Тип": "Type",

    # --- знакомство (onboarding)
    "Первый в плане": "First in the plan",
    "Второй": "Second",
    "Третий": "Third",
    "Знакомство с Vesper": "Welcome to Vesper",
    "Пропустить": "Skip",
    "Назад": "Back",
    "Дальше": "Next",
    "Привет! Это Vesper": "Hi! This is Vesper",
    "Он считает, сколько материалов нужно на прокачку персонажей и оружия, "
    "и делит ваш склад между ними. Всё в три шага:":
        "It counts how many materials you need to level up characters and weapons "
        "and splits your inventory between them. It takes three steps:",
    "1. План": "1. Plan",
    "Добавьте персонажей и оружие и выберите, до какого уровня и талантов их качать.":
        "Add characters and weapons and choose the levels and talents to aim for.",
    "2. Склад": "2. Inventory",
    "Заберите материалы из игры одной кнопкой или введите вручную.":
        "Get your materials from the game with one click or enter them by hand.",
    "3. Распределение": "3. Allocation",
    "Смотрите, кому всего хватает, что докрафтить и что ещё нафармить.":
        "See who has everything, what to craft and what's left to farm.",
    "Всё хранится у вас на компьютере. Входить в аккаунт не нужно.":
        "Everything stays on your computer. No account login needed.",
    "Порядок в плане важен": "Order in the plan matters",
    "Первый в списке забирает всё, что ему нужно, остаток достаётся следующему. "
    "Порядок легко поменять перетаскиванием или стрелками.":
        "The first in the list takes everything it needs, the rest goes to the next one. "
        "Change the order by dragging or with the arrows.",
    "Например, на складе {n} книг:": "For example, you have {n} books:",
    "{name}, нужно {n}": "{name}, needs {n}",
    "получит {got}": "gets {got}",
    "получит {got}, не хватит {short}": "gets {got}, {short} short",
    "Если старших материалов не хватает, Vesper посчитает крафт из младших. "
    "Переключатель потом есть слева внизу.":
        "If higher-tier materials run short, Vesper will count crafting them from lower tiers. "
        "You'll find this switch in the bottom left later.",
    "Персонажи и оружие из утечек появятся сами с такой пометкой. "
    "До выхода в игру их материалы могут поменяться.":
        "Characters and weapons from leaks show up on their own with this tag. "
        "Their materials may change before they come out.",
    "С чего начнём?": "Where do we start?",
    "Любой из этих шагов можно сделать и позже.": "You can do any of these later too.",
    "Нажмите «Начать», подтвердите права администратора и войдите в игру. Vesper сам заберёт "
    "материалы, персонажей, оружие и мору. Ставить ничего не нужно, всё уже встроено.":
        "Click \"Start\", confirm administrator rights and log in to the game. Vesper will pick up "
        "your materials, characters, weapons and Mora. Nothing to install, it's all built in.",
    "Забрать склад из игры": "Get inventory from the game",
    "Рекомендуется": "Recommended",
    "Добавить первого персонажа": "Add your first character",
    "Выберите, кого качаем, а склад заполните потом.": "Pick who to level up, and fill in the inventory later.",
    "Осмотреться самому": "Look around on my own",
    "Это окно можно открыть снова: «Ещё» → «Как пользоваться».": "You can open this window again: More → How to use.",

    # --- автоимпорт (auto_import, ui/auto_import, main_window, import_dialog)
    "Автоимпорт из игры": "Auto-import from game",
    "Пока Vesper открыт, склад, уровни и таланты сами обновляются при каждом входе в мир, "
    "как после ручного импорта. Помощнику захвата нужны права администратора: Windows спросит "
    "их при запуске Vesper.":
        "While Vesper is open, your inventory, levels and talents update on their own every time you enter "
        "the world, just like after a manual import. The capture helper needs administrator rights: Windows "
        "will ask for them when Vesper starts.",
    "Помощник захвата не найден. Он входит в сборку Vesper для Windows.":
        "The capture helper wasn't found. It comes with the Windows build of Vesper.",
    "запускаю захват…": "starting the capture…",
    "запрашиваю права…": "requesting admin rights…",
    "ждёт входа в мир": "waiting for login",
    "читаю данные…": "reading the data…",
    "обновлено в {time}": "updated at {time}",
    "склад живой": "inventory is live",
    "Пока вы играете, склад, мора, уровни и таланты обновляются сами. "
    "Правки склада руками заменит игра.":
        "While you play, your inventory, Mora, levels and talents update on their own. "
        "The game will overwrite manual inventory edits.",
    "склад мог отстать": "inventory may be behind",
    "Windows потеряла пакет игры, и изменения перестали доходить. Перезайдите через "
    "меню Паймон, и склад снова станет живым.":
        "Windows dropped a game packet, and changes stopped coming through. Log out through the Paimon Menu "
        "and back in, and the inventory will be live again.",
    "обновлён только что": "updated just now",
    "обновлён {n} с назад": "updated {n} s ago",
    "обновлён {n} мин назад": "updated {n} min ago",
    "обновлён в {time}": "updated at {time}",
    "Склад живой: правки руками заменит игра.": "The inventory is live: the game will overwrite manual edits.",
    "По плану:": "For your plan:",
    "запустить снова": "start again",
    "перезапустите игру": "restart the game",
    "Vesper не застал первый вход в мир после запуска игры, а ключ шифрования игра получает "
    "только при нём. Перезаход через меню Паймон не поможет: закройте игру целиком "
    "и запустите снова, данные подтянутся сами.":
        "Vesper missed the first login after the game was launched, and that's the only time the game gets its "
        "encryption key. Logging out through the Paimon Menu won't help: close the game completely and launch it "
        "again, the data will come in on its own.",
    "данные не прочитались": "couldn't read the data",
    "Вход в игру видно, а склад прочитать не вышло. Скорее всего, игра обновилась и помощнику "
    "нужно обновление. Vesper попробует снова при следующем входе.":
        "The login is visible, but the inventory couldn't be read. Most likely the game was updated and the "
        "helper needs an update too. Vesper will try again on your next login.",
    "трафика игры не видно": "no game traffic",
    "Игра запущена, но её пакеты до сетевой карты не доходят. Почти всегда это VPN или прокси: "
    "выключите его или уберите из него GenshinImpact.exe.":
        "The game is running, but its packets don't reach the network adapter. It's almost always a VPN "
        "or a proxy: turn it off or exclude GenshinImpact.exe from it.",
    "Обновлено из игры:": "Updated from the game:",
    "мора {delta}": "Mora {delta}",
    "хрупкая смола {old} → {new}": "Fragile Resin {old} → {new}",
    "мимолётная смола {old} → {new}": "Transient Resin {old} → {new}",
    "{name} {old} → {new}": "{name} {old} → {new}",
    "{name}: таланты {old} → {new}": "{name}: talents {old} → {new}",
    "и ещё {n}": "and {n} more",
    # плашка «По плану:» живого склада (plan_news.py)
    "атаку": "attack",
    "навык": "skill",
    "взрыв": "burst",
    "{name} - хватает на всю цель": "{name} - enough for the whole goal",
    "{name} - хватает на уровень {level}": "{name} - enough for level {level}",
    "{name} - хватает на {talent} до {level}": "{name} - enough for {talent} up to {level}",
    "{name} - остался {n} забег|{name} - осталось {n} забега|{name} - осталось {n} забегов":
        "{name} - {n} run left|{name} - {n} runs left",
    "{name} - хватает на весь план": "{name} - enough for the whole plan",
    "Автоимпорт уже слушает игру: просто войдите в мир, и склад с уровнями обновятся сами. "
    "Ниже можно загрузить файл GOOD.":
        "Auto-import is already listening to the game: just enter the world, and your inventory and levels "
        "will update on their own. You can load a GOOD file below.",

    # --- импорт из игры (import_dialog)
    "Vesper сам заберёт склад, уровни персонажей и мору, пока вы входите в игру.":
        "Vesper will pick up your inventory, character levels and Mora while you log in to the game.",
    "Проверить снова": "Check again",
    "Что изменится": "What will change",
    "Заменить склад целиком (чего нет в экспорте, станет 0)":
        "Replace the whole inventory (anything missing from the export becomes 0)",
    "Обновить текущие уровни и таланты у целей из плана": "Update current levels and talents of goals in the plan",
    "Импортировать": "Import",
    "Забрать данные из игры": "Get data from the game",
    "На время импорта отключить RSC на сетевой карте": "Turn off RSC on the network adapter during the import",
    "Многие сетевые карты склеивают входящие пакеты (RSC), и тогда Windows теряет часть данных игры. "
    "После импорта настройка вернётся сама, а если игра в этот момент запущена, то после перезагрузки ПК.":
        "Many network adapters coalesce incoming packets (RSC), and then Windows loses part of the game data. "
        "The setting is restored after the import, or after a PC restart if the game is running at that moment.",
    "Начать": "Start",
    "Остановить": "Stop",
    "Помощник захвата не найден. Он входит в сборку Vesper для Windows; если вы запускаете программу "
    "из исходников, соберите его командой <b>python tools/build.py --capture-only</b> "
    "(нужен Rust). А пока можно загрузить файл GOOD ниже.":
        "The capture helper wasn't found. It comes with the Windows build of Vesper; if you run the program "
        "from source, build it with <b>python tools/build.py --capture-only</b> (requires Rust). "
        "Meanwhile you can load a GOOD file below.",
    "Нажмите «Начать» и разрешите доступ в окне Windows: слушать сеть можно только с правами "
    "администратора. Потом запустите игру и войдите в мир, остальное Vesper сделает сам.":
        "Click \"Start\" and allow access in the Windows prompt: listening to the network requires "
        "administrator rights. Then launch the game and enter the world, Vesper will do the rest.",
    "Захват пассивный: Vesper читает копию сетевых пакетов игры и ничего не отправляет ни игре, "
    "ни серверу. После патчей игры импорт иногда перестаёт работать на несколько дней, пока "
    "помощник не обновят. Тогда выручит файл GOOD ниже.":
        "The capture is passive: Vesper reads a copy of the game's network packets and sends nothing to the game "
        "or the server. After game patches the import sometimes stops working for a few days until the helper "
        "is updated. A GOOD file below will help in the meantime.",
    "Запрашиваю права администратора…": "Requesting administrator rights…",
    "Подтвердите запуск помощника в окне контроля учётных записей.":
        "Confirm launching the helper in the User Account Control window.",
    "Помощник не запустился": "The helper didn't start",
    "Жду Genshin…": "Waiting for Genshin…",
    "Останавливаю…": "Stopping…",
    "Vesper не смог прочитать файлы помощника во временной папке: не хватило прав.":
        "Vesper couldn't read the helper's files in the temporary folder: not enough permissions.",
    "Попробуйте ещё раз.": "Try again.",
    "Помощник не оставил результат": "The helper left no result",
    "(RSC выключен на «{adapter}»)": "(RSC is off on \"{adapter}\")",
    "Захват запущен": "Capture started",
    "Игра запущена": "Game is running",
    "Вход в мир": "Entered the world",
    "Склад: {n} предметов": "Inventory: {n} items",
    "Персонажи: {n}": "Characters: {n}",
    "Персонажи": "Characters",
    "Мора: {n}": "Mora: {n}",
    "Мора": "Mora",
    "Запускаю захват…": "Starting the capture…",
    "Запустите игру и войдите в мир. Vesper ждёт до 15 минут.":
        "Launch the game and enter the world. Vesper waits up to 15 minutes.",
    "Вход замечен, читаю данные. Обычно это занимает несколько секунд.":
        "Login detected, reading the data. It usually takes a few seconds.",
    "Нужно перезапустить игру.": "The game needs a restart.",
    "Захват не застал первый вход в мир после запуска игры, а ключ шифрования игра "
    "получает только при нём. Закройте игру целиком и запустите снова, Vesper подождёт.":
        "The capture missed the first login after the game was launched, and that's the only time the game gets "
        "its encryption key. Close the game completely and launch it again, Vesper will wait.",
    "Игра уже запущена.": "The game is already running.",
    "Если вы ещё не вошли в мир, просто войдите. Если уже в мире, закройте игру целиком "
    "и запустите снова: захват должен застать первый вход после запуска игры.":
        "If you haven't entered the world yet, just log in. If you're already in the world, close the game "
        "completely and launch it again: the capture has to catch the first login after the game starts.",
    "Windows теряет пакеты.": "Windows is dropping packets.",
    "Если данные так и не появятся, повторите с включённым пунктом про RSC.":
        "If the data doesn't show up, try again with the RSC option turned on.",
    "Данные получены": "Data received",
    "Проверьте ниже, что изменится, и нажмите «Импортировать». Игру можно не закрывать.":
        "Check what will change below and click \"Import\". You don't have to close the game.",
    "Забрать заново": "Get again",
    "Похоже, включён VPN.": "Looks like a VPN is on.",
    "Игра ходит в сеть через «{adapter}» ({description}), и захват может её не увидеть. "
    "Выключите VPN или уберите из него GenshinImpact.exe.":
        "The game goes online through \"{adapter}\" ({description}), and the capture may not see it. "
        "Turn off the VPN or exclude GenshinImpact.exe from it.",
    "Если вы ещё не в мире, нажмите «Начать» и войдите. Если уже в мире, нажмите "
    "«Начать», закройте игру целиком и запустите снова.":
        "If you're not in the world yet, click \"Start\" and log in. If you are, click \"Start\", then close "
        "the game completely and launch it again.",
    "Игра ходит в сеть через «{adapter}» ({description}), и Irminsul её не увидит. "
    "Выключите VPN или уберите из него GenshinImpact.exe.":
        "The game goes online through \"{adapter}\" ({description}), and Irminsul won't see it. "
        "Turn off the VPN or exclude GenshinImpact.exe from it.",
    "Irminsul должен начать захват <b>до</b> входа в мир. Закройте игру, нажмите ▶ в Irminsul и зайдите заново.":
        "Irminsul has to start capturing <b>before</b> you enter the world. Close the game, press ▶ in Irminsul "
        "and log in again.",
    "Или загрузить файл GOOD": "Or load a GOOD file",
    "Если встроенный импорт не сработал (например, сразу после патча игры), подойдёт файл GOOD. "
    "Его умеет делать <a style='color:{accent}' href='{irminsul}'>Irminsul</a>: запустите его, "
    "нажмите ▶ в «Packet Capture», войдите в игру и, когда загорятся галочки, скопируйте экспорт в буфер. "
    "Или файл из <a style='color:{accent}' href='{kamera}'>Inventory Kamera</a> (она сканирует экран), "
    "Genshin Optimizer и т.п. Файл можно просто перетащить в это окно. Это сторонние программы, "
    "пользоваться ими или нет, решать вам.":
        "If the built-in import didn't work (for example, right after a game patch), a GOOD file will do. "
        "<a style='color:{accent}' href='{irminsul}'>Irminsul</a> can make one: launch it, press ▶ in "
        "\"Packet Capture\", log in to the game and, when the checkmarks light up, copy the export to the clipboard. "
        "Or use a file from <a style='color:{accent}' href='{kamera}'>Inventory Kamera</a> (it scans the screen), "
        "Genshin Optimizer and the like. You can simply drop the file into this window. These are third-party "
        "programs, it's up to you whether to use them.",
    "Вставить из буфера": "Paste from clipboard",
    "Открыть файл…": "Open file…",
    "Свернуть": "Collapse",
    "Показать": "Show",
    "В буфере обмена пусто. Скопируйте экспорт GOOD и попробуйте ещё раз.":
        "The clipboard is empty. Copy a GOOD export and try again.",
    "буфера обмена": "the clipboard",
    "Экспорт GOOD": "GOOD export",
    "Все файлы (*)": "All files (*)",
    "перетащенного текста": "the dropped text",
    "Не получилось открыть файл: {error}": "Couldn't open the file: {error}",
    "Не получилось прочитать данные из {origin}: это не JSON. Нужен экспорт в формате GOOD.":
        "Couldn't read the data from {origin}: it's not JSON. A GOOD export is needed.",
    "Загружено из {origin}.": "Loaded from {origin}.",
    "игра, напрямую": "the game, directly",
    "Источник: <b>{source}</b>": "Source: <b>{source}</b>",
    "Материалов для прокачки: <b>{n}</b>": "Level-up materials: <b>{n}</b>",
    "(ещё {n} к прокачке не относятся, их пропустим)": "({n} more aren't level-up materials and will be skipped)",
    "Персонажей в экспорте: <b>{characters}</b>, оружия: <b>{weapons}</b>":
        "Characters in the export: <b>{characters}</b>, weapons: <b>{weapons}</b>",
    "Мора: <b>{n}</b>": "Mora: <b>{n}</b>",
    "Моры в экспорте нет, останется прежняя.": "No Mora in the export, the current amount stays.",
    "хрупкая: <b>{n}</b>": "Fragile: <b>{n}</b>",
    "мимолётная: <b>{n}</b>": "Transient: <b>{n}</b>",
    "Смола в запас на «Сегодня» - {parts}": "Resin for your stock on the Today tab - {parts}",
    "<b>{name}</b>: ур. {old} → <span style='color:{color}'>{new}</span>":
        "<b>{name}</b>: lv. {old} → <span style='color:{color}'>{new}</span>",
    ", таланты {old} → <span style='color:{color}'>{new}</span>": ", talents {old} → <span style='color:{color}'>{new}</span>",
    "В экспорте нет никого из вашего плана.": "Nobody from your plan is in the export.",
    "Загружено материалов: {n}.": "Materials loaded: {n}.",
    "Обнулено (их нет в экспорте): {n}.": "Set to zero (missing from the export): {n}.",
    "Обновлено целей в плане: {n}.": "Goals updated in the plan: {n}.",
    "Моры в экспорте не было, поэтому осталась прежняя.": "There was no Mora in the export, so the current amount stays.",
    "Хрупкая и мимолётная смола записаны в запас на «Сегодня».":
        "Fragile and Transient Resin were saved to your stock on the Today tab.",
}
