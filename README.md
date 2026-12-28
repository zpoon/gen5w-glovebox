# Gen5W Glovebox

One USB drive for your Hyundai, Kia or Genesis **Gen5W** head unit, with the packages you choose. Plug it in, answer Yes once, and they all install.

## **[Make your USB drive](https://zpoon.github.io/gen5w-glovebox/)**

| Package | What it does |
|---|---|
| [Evergreen](https://github.com/zpoon/gen5w-Evergreen) | Wireless CarPlay and Android Auto, with turn-by-turn on the cluster and HUD |
| [Kilowatch](https://github.com/zpoon/gen5w-kilowatch) | EV charging dashboard (Ioniq 5, Ioniq 6, EV6) |
| [Battery Watchdog](https://github.com/zpoon/gen5w-BatteryWatchdog) | Watches the 12V battery and warns before it runs low |

**From the community**, made by other people and included unchanged. They're off until you tick them.

| Package | What it does | By | Licence |
|---|---|---|---|
| [Bluetooth PAN](https://github.com/isaacwisdom/bluetooth-pan-nemesis) | Internet for the head unit through your phone's Bluetooth tethering | Isaac Wisdom | GPL-3.0-or-later |
| [EQ Engine](https://github.com/alexkozler/Gen5W-EQ-Engine) | Equalizer and better sound for CarPlay, Android Auto and Bluetooth | Alex Kozler | AGPL-3.0-or-later |

EQ Engine runs inside the car's audio system: make [its rescue drive](https://github.com/alexkozler/Gen5W-EQ-Engine#readme) first. It works together with Evergreen (used together on an Ioniq 5 for two weeks). Bluetooth PAN hasn't been tested with Evergreen yet.

## NEMESIS or HMG-API

The page makes the drive for either: pick which one your head unit has. **Kilowatch and Battery Watchdog** come for both, in the same version. The others are only made for NEMESIS.

For [HMG-API](https://github.com/Open-HMG/HMG-API) (1.1.0 or newer), extract the zip to the drive the same way, plug it in, open the HMG-API app and tap **Check USB updates**. Tap each mod to install it, then **Apply changes**. If you have the NEMESIS version of one, uninstall that first.

## How to use it (NEMESIS)

1. **Pick** what you want on the page and download the zip.
2. **Extract** it to the top level of a USB drive (FAT32 or exFAT), not into a folder.
3. **Plug it in** while parked, with the car on and the head unit fully started.
4. **Answer Yes** once. With Evergreen or EQ Engine on the drive, the head unit has to restart at the end. Take the drive out while it restarts.

You need [NEMESIS](https://github.com/xwtk/hmg_nemesis) on the head unit first.

A package that isn't made for your car is skipped, and so is one you already have in this version or a newer one. If something doesn't install, the drive has the reason in `glovebox-install.log`.

The page always has the newest full release of Evergreen, Kilowatch and Battery Watchdog. It checks daily. Community packages stay at a checked version until it's changed here.

**Evergreen's option files** (for example `EVERGREEN-NO-EV`) work here too: put the empty file at the top of the drive, next to `NEMESIS.data`.

## For maintainers

- `packages.json`: the packages, in install order, and which release file holds each one. Someone else's package has a fixed version (`tag`, `download`, `sha256`), its author and its licence. Before moving to a new version, read its changes, licence and install scripts.
- `hmgapi` in `packages.json`: the HMG-API mod in the same release. The build stops if it's missing, not signed, or another version than the release.
- `licenses/`: the licence texts. They go on the drive, in `LICENSES`, with a notice that says whose each package is and where its source is.
- `build.py`: downloads the newest releases, checks them (`SHA256SUMS` when the release has one, and the package id), and writes the page and the ready-made drive with Evergreen, Kilowatch and Battery Watchdog. With `--sources` it also keeps the source code of the community packages, which goes on each release here. Python standard library only.
- `site/`: the page. The zip is put together in the visitor's browser (`stick.js`). `?p=evergreen,kilowatch` ticks just those, for links from each project; `&for=hmgapi` picks HMG-API.
- `stick/NEMESIS.sh`: runs on the head unit when the drive has more than one package. On NEMESIS 1.17 and later it hands them all to NEMESIS's install queue, so a restart waits for the last one; before that it uses `nemesis install` for each. It never accepts a compatibility risk and never forces. With one package the drive uses NEMESIS's own install instead.
- `tests/test.py`: every choice of packages, and the script against a stand-in head unit.
- **Once:** Settings > Pages > Source: **GitHub Actions**.

Try it locally: `python3 -I build.py && python3 tests/test.py out && python3 -m http.server -d out/site`

## Licence

Glovebox is made by Nicholas Torkos ([zpoon](https://github.com/zpoon)). [AGPL-3.0](LICENSE). The packages keep their own licences: see each project, and `LICENSES` on the drive.
