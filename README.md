# Gen5W Glovebox

One USB drive for your Hyundai, Kia or Genesis **Gen5W** head unit, with the packages you choose. Plug it in, answer Yes once, and they all install.

## **[Make your USB drive](https://zpoon.github.io/gen5w-glovebox/)**

| Package | What it does |
|---|---|
| [Evergreen](https://github.com/zpoon/gen5w-Evergreen) | Wireless CarPlay and Android Auto, with turn-by-turn on the cluster and HUD |
| [Kilowatch](https://github.com/zpoon/gen5w-kilowatch) | EV charging dashboard (Ioniq 5, Ioniq 6, EV6) |
| [Battery Watchdog](https://github.com/zpoon/gen5w-BatteryWatchdog) | Watches the 12V battery and warns before it runs low |

## How to use it

1. **Pick** one, two or all three on the page and download the zip.
2. **Extract** it to the top level of a USB drive (FAT32 or exFAT), not into a folder.
3. **Plug it in** while parked, with the car on and the head unit fully started.
4. **Answer Yes** once. If Evergreen is on the drive it installs last, and the head unit restarts when it's done: take the drive out while it restarts.

You need [NEMESIS](https://github.com/xwtk/hmg_nemesis) on the head unit first.

A package that isn't made for your car is skipped, and so is one you already have in this version or a newer one. If something doesn't install, the drive has the reason in `glovebox-install.log`.

The page always has each project's newest full release. It checks daily.

**Evergreen's option files** (for example `EVERGREEN-NO-EV`) work here too: put the empty file at the top of the drive, next to `NEMESIS.data`.

## For maintainers

- `packages.json`: the packages, in install order, and which release file holds each one.
- `build.py`: downloads the newest releases, checks them (`SHA256SUMS` when the release has one, and the package id), and writes the page and the ready-made drive with all of them. Python standard library only.
- `site/`: the page. The zip is put together in the visitor's browser (`stick.js`). `?p=evergreen,kilowatch` ticks just those, for links from each project.
- `stick/NEMESIS.sh`: runs on the head unit when the drive has more than one package. It uses `nemesis install`, never accepts a compatibility risk and never forces. With one package the drive uses NEMESIS's own install instead.
- `tests/test.py`: every choice of packages, and the script against a stand-in head unit.
- **Once:** Settings > Pages > Source: **GitHub Actions**.

Try it locally: `python3 -I build.py && python3 tests/test.py out && python3 -m http.server -d out/site`

## Licence

[AGPL-3.0](LICENSE). The three packages keep their own licences: see each project.
