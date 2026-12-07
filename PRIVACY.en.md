<p align="center"><a href="PRIVACY.md">Русский</a> | <b>English</b></p>

# Privacy

Vesper doesn't collect data about you. There are no accounts, analytics, counters or identifiers, and errors
aren't reported anywhere on their own. Your plan, inventory and settings stay on your computer: in `user_data.json`
next to the app, or in `%APPDATA%\Vesper` if the app's folder isn't writable. The `cache` folder with icons and
downloaded data lives there too. Remove the app and that folder, and nothing of Vesper is left.

## Where Vesper connects

Only to fetch public data. Like any request on the internet, each one shows the server your IP address.
The requests contain nothing about you, your plan, your inventory or your game account.

| When | Where | Why |
|---|---|---|
| On launch (installed and portable versions) and via "Check for updates" | api.github.com, github.com | See whether a new version is out and download it if you agree |
| On launch, at most once a day | static.nanoka.cc, gi.yatta.moe | Beta data and Russian names for it |
| Via "Update database" | registry.npmjs.org, static.nanoka.cc, gi.yatta.moe | Character, weapon and material database |
| When an icon isn't in `cache` yet, or during install with "Download all icons now" checked | gi.yatta.moe, enka.network, static.nanoka.cc | Character, weapon and material icons |
| While the Events tab is open | sg-hk4e-api.hoyoverse.com, bbs-api-os.hoyolab.com, images from HoYoverse and HoYoLAB servers | Game announcements, HoYoLAB news, version calendar |
| Same, with "Leaks" on | static.nanoka.cc | Beta characters and weapons |

The announcements request carries the app language and the region of the server chosen in Vesper. Your account
number (UID) isn't sent: a placeholder that is the same for everyone goes in its place. Links to news, releases
and websites open in your browser only when you click them.

## Importing from the game

The import helper `vesper-capture.exe` sends nothing over the network. Through PktMon, which is built into Windows,
it gets a copy of the game's packets (filtered by its UDP ports 22101 and 22102), decrypts them on your computer
and hands the result to Vesper through files in a temporary folder. Other programs' packets never reach it.
It doesn't touch passwords, payment details or the game's memory. More in
["Importing from the game"](README.en.md#importing-from-the-game).

## Third-party services

The services Vesper talks to have their own privacy policies:
[GitHub](https://docs.github.com/en/site-policy/privacy-policies/github-general-privacy-statement),
[HoYoverse and HoYoLAB](https://genshin.hoyoverse.com/en/company/privacy),
[npm](https://docs.npmjs.com/policies/privacy). nanoka.cc, gi.yatta.moe and enka.network are fan sites
with game databases.

If anything on this list changes, this file will be updated. Questions go to
[issues](https://github.com/SagDeap/vesper-app/issues).
