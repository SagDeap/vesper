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

What it does:

- counts materials for levels, ascensions and talents, including Mora and EXP books;
- splits your inventory by priority: the first target in the list takes everything it needs, the rest goes to the next ones;
- fills shortages with alchemy along 2★ → 3★ → 4★ chains and counts the Mora it costs;
- tells you what to farm today: which domains are open and which talent books and weapon materials you lack,
  plus weekly bosses;
- turns what is missing into resin: how many domain, boss and Ley Line runs and how many days that takes;
- shows the current version's wishes and events on a timeline, the next version's calendar from the livestream
  and the official news;
- includes beta characters and weapons (from leaks), and keeps the beta data up to date by itself;
- pulls your inventory, character levels and Mora straight from the game, no third-party tools needed; GOOD files work too.

What comes next is in [ROADMAP.md](ROADMAP.md) (in Russian).

## Installation

Download the installer from [vesper-app.ru](https://vesper-app.ru) (in Russian) or `VesperSetup-<version>.exe`
from [Releases](https://github.com/SagDeap/vesper-app/releases).
The installer asks for a folder, can add a desktop shortcut and download all icons right away (about 20 MB).
If you skip the icons, they are loaded as you go.

If you don't want to install anything, get `Vesper-<version>-portable.exe`: it keeps everything next to itself.

Windows may warn you that the app is unknown, because the .exe is not signed yet
(how signing will work is in [Code signing policy](#code-signing-policy)).
Click "More info", then "Run anyway".

You don't need to update by hand: on startup Vesper checks for a new version and offers to install it,
keeping your plan and inventory. To check manually, use More → Check for updates.

The interface language is English or Russian. On first launch Vesper picks your system language (the installer
passes on the language it ran in), and you can change it any time in More → Language or with the switch in
the welcome window. No restart needed, your plan and inventory stay as they are.

![Welcome window on first launch: three steps to get started and the language switch](docs/screenshots/onboarding.en.png)

Running from source (Python 3.10+):

```bash
python -m pip install -r requirements.txt
```

```bash
python main.py
```

## How to use it

![A tour of Vesper 2.0: plan, inventory, auto-import from the game, allocation, Today, Events and switching the language](docs/screenshots/demo.en.gif)

On the Plan tab, add characters and weapons. The card order is the priority, and you can change it
by dragging. On the right, set the current and target level and how far to level the talents.
The "ascended" switch means the ascension at this level (20, 40 … 80) is already done.

![Character picker: search in English or Russian, filters by element, weapon and rarity](docs/screenshots/picker.en.png)

On the Inventory tab, type in how many materials you have or press "Import from game".
It shows how much of each material the whole plan needs and what you already have enough of.

![Inventory: material counts and how many the plan needs](docs/screenshots/inventory.en.png)

Allocation shows what each target has (✓), what you need to craft (+N) and what is missing (-N).
It also has the crafting steps in order, a farming list with domain days and what will be left in your inventory.

![Allocation screen: Mavuika has everything she needs, some materials are crafted, the crafting list is on the right](docs/screenshots/allocation.en.png)

Today starts with a plan for the selected day: where to go and how many runs, for example
"3 condensed + 1 run" for 200 resin. Below it shows which domains are open on the selected day
(in your server's time, the day changes at 04:00)
and how many talent books and weapon materials from them you still need, with weekly bosses below. On the right
is the resin for the whole plan: domain, boss and Ley Line runs, counting alchemy and the Mora that drops along
the way. Set how much resin you spend per day (200 by default) and what you have stored: condensed, fragile and
transient resin. Condensed resin claims 3 rewards per run, so you need fewer runs for the same resin.
Drops are averages, so this is an estimate.

![Today: clicking through the days of the week, the daily plan changes: where to go and how much condensed resin to use](docs/screenshots/today.en.gif)

Events shows what's on in the game: the current version's wishes and events as bars a month ahead, in your
server's time, with a "today" marker. A wish bar shows who is on the banner, and its tooltip tells you whether
they are in your plan. Click a bar to read the whole announcement, as in the game. Once HoYoverse posts the next
version's calendar after the livestream, it appears below as a picture. Under it is the HoYoLAB news feed, which
opens in your browser. The "Leaks" switch (off by default) adds beta characters and weapons and entries about new
beta builds. Without internet the tab shows what it downloaded last time and says how old that data is.

![Events: the current version's wishes and events as bars by date, with the "today" and next version markers](docs/screenshots/timeline.en.png)

Everything is saved automatically. `Ctrl+1` … `Ctrl+5` switch screens, `Delete` removes the selected target.

## Importing from the game

On the Inventory screen press "Import from game", then "Start", and log into the game. Vesper picks up
your inventory, character levels and talents, weapons and Mora by itself.

1. Press "Start". Windows will ask whether `vesper-capture.exe` may run with administrator rights: listening
   to the network isn't allowed without them.
2. Start the game and enter the world. If the game is already running, log out to the title screen through
   the Paimon menu and log in again: the game only receives its encryption keys when you log in.
3. A few seconds after you log in, checkmarks appear, followed by a preview: how many materials will be loaded
   and whose levels and talents in the plan will be updated. Then press "Import".

![Import window: the data from the game is in, and below you see how many materials will load and whose levels and talents will change](docs/screenshots/import.en.png)

How it works: a small helper uses PktMon, which is built into Windows, to get a copy of the game's network
packets and decrypts them the same way [Irminsul](https://github.com/konkers/irminsul) does; it is built on
Irminsul's code. The capture is passive: the helper sends nothing to the game or the server and doesn't touch
the game's memory. It exits on its own as soon as it has the data (unless auto-import is on). It is still
a third-party tool that reads the game's traffic, so it's up to you whether to use it.

### Auto-import

To skip the import window every time, turn on "Auto-import from game" in the sidebar. While Vesper is open,
the helper listens to the game in the background, and every time you enter the world your inventory and the
levels, ascensions and talents of goals in the plan update on their own, just like after a manual import.
A notice at the bottom of the window shows what changed, and the line under the toggle shows what the helper
is doing right now.

![Auto-import: turn on the toggle, the helper waits for you to log in, then the inventory updates and a notice shows what changed](docs/screenshots/auto-import.en.gif)

- Windows asks for administrator rights once per Vesper launch, so open Vesper before you log into the game.
  If the game is already in the world, the line under the toggle will ask you to log in again.
- The game only sends this data when you enter the world. While you play, Vesper changes nothing, and what
  you farmed comes in on your next login.
- Entering the world replaces the whole inventory, like a manual import, so manual edits between logins
  are lost.
- Close Vesper or turn off the toggle, and the helper exits too and restores RSC.

If it doesn't work:

- **VPN.** The game's traffic may be invisible through a tunnel. Turn off your VPN or exclude GenshinImpact.exe
  from it. The import window warns you when it notices a VPN.
- **RSC.** Many network cards (often Realtek) coalesce incoming packets, and Windows loses part of the data.
  The "Turn off RSC on the network adapter during the import" option is on by default: Vesper turns RSC off while capturing and restores it
  afterwards.
- **Game patches.** After a game update the import may stop working for a few days until a new Vesper version
  is out.

As a fallback you can use a GOOD file: an export from Irminsul,
[Inventory Kamera](https://github.com/Andrewthe13th/Inventory_Kamera) (it scans the screen) or another tool.
In the import window open "Or load a GOOD file" or just drop the file into the window.
These are third-party tools, it's up to you whether to use them.

## Where the data comes from

Released characters, weapons and materials come from [genshin-db](https://github.com/theBowja/genshin-db),
along with the English and Russian names and crafting recipes. The beta comes from nanoka.cc (formerly hakush.in).
It is not stored in the repository: the app downloads the beta on startup, once a day. The "Update database"
button updates everything at once.

When a beta character is released, their target in your plan switches to the release data by itself.

Wishes and events on the Events tab come from the in-game announcements, the same board you see in the game.
The news and the next version's calendar come from the official HoYoLAB feed. No account login is needed, and
everything is requested in the app's language. Nothing official about the next version is published before
the livestream, so its calendar only shows up after the stream, and exact dates a couple of days before the update.
Leaks, if you turn them on, are downloaded from nanoka.cc while the app runs and are kept only in the `cache` folder.

## Contributing

Found a bug or have an idea? Open an [issue](https://github.com/SagDeap/vesper-app/issues), English is fine.
[CONTRIBUTING.md](CONTRIBUTING.md) explains how to run the project and the tests and send a pull request.
Future plans are in [ROADMAP.md](ROADMAP.md), feel free to pick a task from there.

## Known limitations

- The beta comes from leaks and may change before release. In the Russian interface, beta weapon and new material
  names stay in English until gi.yatta.moe knows the Russian ones.
- The Traveler's three talents are all counted with the same cost table.
- EXP already earned within the current level is ignored, and same-tier material exchanges (Dust of Azoth etc.) aren't supported.
- The next version's calendar from the livestream is a picture; it turns into bars once the events reach
  the in-game announcements. If HoYoverse changes the announcement format, the Events tab keeps showing
  the last downloaded data until a Vesper update.

## Code signing policy

Free code signing provided by [SignPath.io](https://about.signpath.io/), certificate by [SignPath Foundation](https://signpath.org/).

The application to SignPath Foundation is under review, so the files aren't signed yet. Signing will cover
`Vesper.exe` (and the portable version), the `vesper-capture.exe` helper and the installer. GitHub Actions builds
them straight from this repository ([release.yml](.github/workflows/release.yml)), and the maintainer approves
every signing request by hand. The signature will name SignPath Foundation as the publisher.

- Committers and reviewers: [SagDeap](https://github.com/SagDeap). Pull requests from other people are reviewed
  before merging.
- Approvers: [SagDeap](https://github.com/SagDeap).

Privacy policy: Vesper doesn't collect data about you. Where it connects and why is in [PRIVACY.en.md](PRIVACY.en.md).

## License

[MIT](LICENSE). This project is not affiliated with HoYoverse. Genshin Impact and all related content belong to HoYoverse.
