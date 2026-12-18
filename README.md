# Gen5W starter USB

One USB drive with the community NEMESIS packages for Hyundai, Kia and Genesis **Gen5W** head units. Plug it in and pick what to install.

| Package | What it does |
|---|---|
| [Evergreen](https://github.com/zpoon/gen5w-Evergreen) | Wireless CarPlay and Android Auto, with turn-by-turn on the cluster and HUD |
| [Kilowatch](https://github.com/zpoon/gen5w-kilowatch) | EV charging dashboard (Ioniq 5, Ioniq 6, EV6) |
| [Battery Watchdog](https://github.com/zpoon/gen5w-BatteryWatchdog) | Watches the 12V battery and warns before it runs low |

**[Download the starter USB](https://github.com/zpoon/gen5w-starter/releases/latest/download/gen5w-starter-usb.zip)**

## How to use it

1. **Extract** the zip to the top level of a USB drive (FAT32 or exFAT), so `NEMESIS.data` and the `packages` folder are at the drive's root.
2. **Plug it in** with the car on and the head unit fully started.
3. **Pick what to install.** NEMESIS Manager opens its Package Store on the drive's list. Each package shows whether it fits your car. Tick what you want, then install.

Needs NEMESIS 1.16 or newer on the head unit.

## What's on it

Each project's newest full release, or its newest beta while it has none (marked *beta* on the drive). The stick is rebuilt daily when any project has a new release; [Releases](https://github.com/zpoon/gen5w-starter/releases) lists what each stick holds.

**Install options that use a file on the install drive** (for example Evergreen's `EVERGREEN-TRACE`) are read from a drive with only that project's package. Use the project's own USB download for those.

## For maintainers

- `packages.json`: the packages on the stick, in order, and which release file holds each one's NEMESIS package. A USB bundle (`type=install`) is unwrapped.
- `build.py`: picks the releases, downloads them through GitHub's REST API, checks each against its release's `SHA256SUMS` (when it has one) and its NEMESIS id, and writes the stick. Python standard library only: `python3 -I build.py`.
- `.github/workflows/build.yml`: runs it daily, by hand (*Run workflow*, with *force* to publish anyway), and on pushes to `main`; it publishes a new release only when the set of versions changed.

To add a package, add its entry to `packages.json`.
