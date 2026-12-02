<p align="center">
  <img src="docs/banner.en.png" alt="Vesper: upgrade planner for Genshin Impact">
</p>

<p align="center">
  <a href="https://github.com/SagDeap/vesper/actions/workflows/tests.yml"><img src="https://github.com/SagDeap/vesper/actions/workflows/tests.yml/badge.svg" alt="Tests"></a>
  <a href="https://github.com/SagDeap/vesper/releases/latest"><img src="https://img.shields.io/github/v/release/SagDeap/vesper" alt="Release"></a>
  <a href="LICENSE"><img src="https://img.shields.io/badge/license-MIT-blue" alt="License: MIT"></a>
  <img src="https://img.shields.io/badge/platform-Windows-0078D6" alt="Platform: Windows">
</p>

<p align="center"><a href="https://vesper-app.ru"><b>Download at vesper-app.ru</b></a> (the site is in Russian)</p>

<p align="center"><a href="README.md">Русский</a> | <b>English</b></p>

An upgrade planner for Genshin Impact. Pick the characters and weapons you want to build, enter or import
your inventory, and Vesper shows who has enough of everything, what you can craft and what you still need to farm.

> **The interface is in Russian only for now.** An English UI is on the [roadmap](ROADMAP.md).
> The screenshots below are from the Russian version.

![Plan screen: the Tsaritsa and Danica from the beta, then Citlali and Bennett; the card order sets the priority](docs/screenshots/plan.png)

What it does:

- counts materials for levels, ascensions and talents, including Mora and EXP books;
- splits your inventory by priority: the first target in the list takes everything it needs, the rest goes to the next ones;
- fills shortages with alchemy along 2★ → 3★ → 4★ chains and counts the Mora it costs;
- includes beta characters and weapons (from leaks), and keeps the beta data up to date by itself;
- imports your inventory and character levels from the game through Irminsul or any GOOD file.

What comes next is in [ROADMAP.md](ROADMAP.md) (in Russian).

## Installation

Download the installer from [vesper-app.ru](https://vesper-app.ru) (in Russian) or `VesperSetup-<version>.exe`
from [Releases](https://github.com/SagDeap/vesper/releases).
The installer asks for a folder, can add a desktop shortcut and download all icons right away (about 20 MB).
If you skip the icons, they are loaded as you go.

If you don't want to install anything, get `Vesper-<version>-portable.exe`: it keeps everything next to itself.

Windows may warn you that the app is unknown, because the .exe is not signed yet.
Click "More info", then "Run anyway".

Running from source (Python 3.10+):

```bash
python -m pip install -r requirements.txt
```

```bash
python main.py
```

## How to use it

![Adding Danica, moving her up the priority list and checking the allocation](docs/screenshots/demo.gif)

On the "План" (Plan) tab, add characters and weapons. The card order is the priority, and you can change it
by dragging. On the right, set the current and target level and how far to level the talents.
The "возвышен" (ascended) switch means the ascension at this level (20, 40 … 80) is already done.

![Character picker: search, filters by element, weapon and rarity, beta characters are marked](docs/screenshots/picker.png)

On the "Склад" (Inventory) tab, type in how many materials you have or press "Импорт из игры" (Import from game).
It shows how much of each material the whole plan needs and what you already have enough of.

![Inventory: material counts and how many the plan needs](docs/screenshots/inventory.png)

"Распределение" (Allocation) shows what each target has (✓), what you need to craft (+N) and what is missing (-N).
It also has the crafting steps in order, a farming list with domain days and what will be left in your inventory.

![Allocation screen: the Tsaritsa from the beta has everything she needs, some materials are crafted, the crafting list is on the right](docs/screenshots/allocation.png)

Everything is saved automatically. `Ctrl+1/2/3` switch screens, `Delete` removes the selected target.

## Importing from the game

The easiest way is [Irminsul](https://github.com/konkers/irminsul/releases/latest): it reads the game's network
traffic and exports your inventory and characters.

1. Turn off your VPN (Irminsul can't see anything through the tunnel) and close the game.
2. Run Irminsul, it will ask for administrator rights. Press ▶ in the "Packet Capture" section.
3. Start the game and enter the world.
4. When Irminsul shows green checkmarks, copy the export to the clipboard.
5. In Vesper, open "Склад" → "Импорт из игры" → "Вставить из буфера" (Paste from clipboard).

Before importing, Vesper shows what will change: how many materials will be loaded and whose levels
and talents in the plan will be updated.

![Import window: Irminsul instructions, VPN check and a preview of the changes](docs/screenshots/import.png)

A file from [Inventory Kamera](https://github.com/Andrewthe13th/Inventory_Kamera) or any other tool that saves
in the GOOD format works too: open it with the button or just drop it into the import window.
Irminsul and Inventory Kamera are third-party tools, it's up to you whether to use them.

## Where the data comes from

Released characters, weapons and materials come from [genshin-db](https://github.com/theBowja/genshin-db),
along with the Russian names and alchemy recipes. The beta comes from nanoka.cc (formerly hakush.in). It is not
stored in the repository: the app downloads the beta on startup, once a day. The "Обновить базу" (Update data)
button updates everything at once.

When a beta character is released, their target in your plan switches to the release data by itself.

## Contributing

Found a bug or have an idea? Open an [issue](https://github.com/SagDeap/vesper/issues), English is fine.
[CONTRIBUTING.md](CONTRIBUTING.md) explains how to run the project and the tests and send a pull request.
Future plans are in [ROADMAP.md](ROADMAP.md), feel free to pick a task from there.

## Known limitations

- The interface is in Russian only.
- The beta comes from leaks and may change before release. Beta weapon and new material names are in English.
- The Traveler's three talents are all counted with the same cost table.
- EXP already earned within the current level is ignored, and same-tier material exchanges (Dust of Azoth etc.) aren't supported.

## License

[MIT](LICENSE). This project is not affiliated with HoYoverse. Genshin Impact and all related content belong to HoYoverse.
