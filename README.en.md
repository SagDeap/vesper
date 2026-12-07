<p align="center">
  <img src="docs/banner.en.png" alt="Vesper: upgrade planner for Genshin Impact">
</p>

<p align="center">
  <a href="https://github.com/SagDeap/vesper-app/actions/workflows/tests.yml"><img src="https://github.com/SagDeap/vesper-app/actions/workflows/tests.yml/badge.svg" alt="Tests"></a>
  <a href="https://github.com/SagDeap/vesper-app/releases/latest"><img src="https://img.shields.io/github/v/release/SagDeap/vesper-app" alt="Release"></a>
  <a href="LICENSE"><img src="https://img.shields.io/badge/license-MIT-blue" alt="License: MIT"></a>
  <img src="https://img.shields.io/badge/platform-Windows-0078D6" alt="Platform: Windows">
</p>

<p align="center"><a href="https://vesper-app.ru"><b>Download at vesper-app.ru</b></a> (the site is in Russian)</p>

<p align="center"><a href="README.md">Русский</a> | <b>English</b></p>

An upgrade planner for Genshin Impact. Pick the characters and weapons you want to build, enter or import
your inventory, and Vesper shows who has enough of everything, what you can craft and what you still need to farm.

![Vesper 2.0, the Plan screen: Mavuika with her weapon, Columbina, Citlali and Bennett; the card order sets the priority](docs/screenshots/plan.en.png)

- Counts materials for levels, ascensions and talents, including Mora and EXP books.
- Splits your inventory by priority and crafts what's missing along alchemy chains.
- Tells you what to farm today, which enemies drop it and how much resin the whole plan takes.
- Shows the version's wishes and events by date and tells you whether you'll farm a character in time for their banner.
- Pulls your inventory, levels and talents straight from the game, and with auto-import on every login.

## Installation

Get the installer from [vesper-app.ru](https://vesper-app.ru) or `VesperSetup-<version>.exe` from
[Releases](https://github.com/SagDeap/vesper-app/releases). If you don't want to install anything, take
`Vesper-<version>-portable.exe`: it keeps everything next to itself. Vesper finds new versions and offers
to install them, keeping your plan and inventory. The interface is in English or Russian, switch it in More → Language.

Windows may warn you that the app is unknown, because the .exe is not signed yet (see
[Code signing policy](#code-signing-policy)). Click "More info", then "Run anyway".

![Welcome window on first launch: three steps to get started and the language switch](docs/screenshots/onboarding.en.png)

<details>
<summary>Running from source</summary>

You need Python 3.10+.

```bash
python -m pip install -r requirements.txt
```

```bash
python main.py
```

</details>

## How to use it

![A tour of Vesper 2.0: plan, inventory, auto-import from the game, allocation, Today, Events and switching the language](docs/screenshots/demo.en.gif)

**Plan.** Add characters and weapons and set how far to level them and their talents. The card order is
the priority, drag cards to change it.

![Character picker: search in English or Russian, filters by element, weapon and rarity](docs/screenshots/picker.en.png)

**Inventory.** Type in your materials or import them from the game. Next to each one you see how many the whole plan needs.

![Inventory: material counts and how many the plan needs](docs/screenshots/inventory.en.png)

**Allocation.** What each target has (✓), what you need to craft (+N) and what is missing (-N), plus the crafting
steps in order and a farming list that shows which enemies drop each material.

![Allocation screen: Mavuika has everything she needs, some materials are crafted, the crafting list is on the right](docs/screenshots/allocation.en.png)

**Today.** Which domains are open on your server, where to go and how many runs, how much resin and how many days
the whole plan takes. Drops are averages, so this is an estimate. The "For upcoming banners" list shows whether
you'll be ready for the banner of a character in your plan, and so does their card on the Plan tab.

![Today: clicking through the days of the week, the daily plan changes: where to go and how much condensed resin to use](docs/screenshots/today.en.gif)

**Events.** The current version's wishes and events as bars by date, full announcements as in the game, the next
version's calendar after the livestream and HoYoLAB news. The "Leaks" switch adds the beta.
You can add banner and beta characters to your plan right there.

![Events: the current version's wishes and events as bars by date, with the "today" and next version markers](docs/screenshots/timeline.en.png)

Everything is saved automatically, `Ctrl+1` … `Ctrl+5` switch screens.

## Importing from the game

On the Inventory screen press "Import from game" → "Start", let the helper run with administrator rights and
enter the world. If the game is already running, log out through the Paimon menu and back in: the game only gets
its encryption keys when you log in. A few seconds later you'll see a preview, then press "Import".

![Import window: the data from the game is in, and below you see how many materials will load and whose levels and talents will change](docs/screenshots/import.en.png)

The helper gets a copy of the game's packets through PktMon, which is built into Windows, and decrypts them the
same way [Irminsul](https://github.com/konkers/irminsul) does; it is built on Irminsul's code. The capture is
passive: the helper sends nothing and doesn't touch the game's memory. Still, it is a third-party tool,
so it's up to you whether to use it.

### Auto-import

Turn on "Auto-import from game" in the sidebar, and while Vesper is open your inventory, levels and talents update
on their own every time you enter the world. Open Vesper before the game: it asks for administrator rights once
per launch. Entering the world replaces the whole inventory, so manual edits between logins are lost.

![Auto-import: turn on the toggle, the helper waits for you to log in, then the inventory updates and a notice shows what changed](docs/screenshots/auto-import.en.gif)

<details>
<summary>If the import doesn't work</summary>

- **VPN.** The game's traffic may be invisible through a tunnel. Turn off your VPN or exclude GenshinImpact.exe from it.
- **RSC.** Many network cards (often Realtek) coalesce packets, and part of the data gets lost. The "Turn off RSC
  on the network adapter during the import" option is on by default, and Vesper restores the setting afterwards.
- **Game patches.** After a game update the import may stop working for a few days until a new Vesper version is out.
- **Fallback:** a GOOD file from Irminsul, [Inventory Kamera](https://github.com/Andrewthe13th/Inventory_Kamera)
  or another tool. Drop it into the import window.

</details>

## Where the data comes from

Characters, weapons, materials and recipes come from [genshin-db](https://github.com/theBowja/genshin-db), the beta
from nanoka.cc (it updates itself once a day), events and news from the in-game announcements and the HoYoLAB feed.
Where Vesper connects and why is in [PRIVACY.en.md](PRIVACY.en.md).

## Contributing

Bugs and ideas go to [issues](https://github.com/SagDeap/vesper-app/issues) (English is fine), how to send a change
is in [CONTRIBUTING.md](CONTRIBUTING.md), plans are in [ROADMAP.md](ROADMAP.md) (both in Russian).

## Known limitations

- The beta comes from leaks and may change before release.
- The Traveler's three talents are all counted with the same cost table.
- EXP already earned within the current level and same-tier material exchanges (Dust of Azoth etc.) are ignored.

## Code signing policy

Free code signing provided by [SignPath.io](https://about.signpath.io/), certificate by [SignPath Foundation](https://signpath.org/).

The application to SignPath Foundation is under review, so the files aren't signed yet. Signing will cover
`Vesper.exe` (and the portable version), the `vesper-capture.exe` helper and the installer. GitHub Actions builds
them straight from this repository ([release.yml](.github/workflows/release.yml)), and the maintainer approves
every signing request by hand. The signature will name SignPath Foundation as the publisher.

- Committers and reviewers: [SagDeap](https://github.com/SagDeap).
- Approvers: [SagDeap](https://github.com/SagDeap).

Privacy policy: Vesper doesn't collect data about you, see [PRIVACY.en.md](PRIVACY.en.md).

## License

[MIT](LICENSE). This project is not affiliated with HoYoverse. Genshin Impact and all related content belong to HoYoverse.
