# QDisplay

[![Discord](https://img.shields.io/badge/Discord-join%20the%20community-5865F2?logo=discord&logoColor=white)](https://discord.gg/S5PHkpyuFU)

A custom home screen and standalone display environment for [Meta Quest](https://www.meta.com/quest/) headsets. The goal is to make a Quest 2 feel like a wearable, controller-optional computer monitor — while leaving stock VR apps and a clean uninstall path in place.

**Suggested GitHub repository name:** `qdisplay` (this repo is intended to be **public**).

This is an open-source monorepo. Community help is welcome on the home app, monitor mode, a control-aware app store, and the Windows / Linux companion. Please read the safety notes below before you sideload anything or open a pull request.

## Story & mission

VR headsets are capable computers that often spend their later years in a drawer. When a new generation ships, the last one is treated as “old” long before it stops working — and that is a waste of hardware, energy, and materials.

QDisplay exists to **repurpose that tech**. The project gives older or unused headsets a second life as monitors and small computers, instead of letting them become e-waste. We start with the Quest 2: a custom home screen, a virtual display for your PC, and an open store of software filtered by the controls you actually have.

A second life only counts if the headset stays recoverable. We build on the stock system, we do not flash firmware, and uninstalling QDisplay should always put the device back the way you found it.

The longer story is in [docs/MISSION.md](docs/MISSION.md).

## What it is

QDisplay is a sideloaded Android app (package `io.github.zombi3slayz.qdisplay`) plus planned PC software:

- **Home** — a launcher-style home screen with an app grid, favorites, dark and light themes (plus midnight and high contrast), settings, and input remapping.
- **Monitor mode** — a virtual screen for your PC desktop (wireless first, wired HDMI when we can do it safely). Today this is a hook and preview screen; the real streaming client is a separate module.
- **Store** (planned) — a hybrid open catalog plus deep links. We only download APKs from **upstream releases** (no mirroring). The store can filter titles by the controls they need (hand tracking, Touch controllers, Bluetooth Xbox / PS5 pads, keyboard and mouse). Emulators may appear as optional listings; the catalog will never include ROMs, BIOS files, or other game data.
- **Companion** (first draft) — a local web dashboard plus a command line, for Windows and Linux (and macOS), for install, update, rollback, settings backup, logs, and conservative recovery over ADB. A setup bundle of default apps comes later.

It runs on top of Horizon OS as a normal app you open from Library → Unknown Sources. Replacing Meta Home, booting straight into QDisplay, or shipping a custom OS are later research topics, not something this repository will flash onto a headset.

## Current status

| Piece | Status |
|---|---|
| Home app v0.3.0 | Source is here and builds. Adds a first-run tutorial and opt-in Team link hooks. Needs on-device testing. |
| Monitor mode | Preview / entry-point only. Settings for size, distance, and curve are saved but not applied yet. |
| App store and catalog | Planning, JSON Schema, and one example entry. |
| PC companion | First draft: shared core, CLI and local web dashboard (`companion/`). Tested with a fake adb, not yet on a real headset. |
| Custom firmware / independent OS | **Not in this repo.** Research only, and not recommended on a headset you care about. |

## Developer options

Team link, logs, and other developer tools are hidden from the everyday
Settings list. To show them, open Settings › **Device details** and select
**Build number** seven times quickly (or press and hold it for about three
seconds). Full details are in [docs/DEVELOPER_OPTIONS.md](docs/DEVELOPER_OPTIONS.md).

## Safety notes

**This project does not flash firmware.** Sideloading QDisplay adds an ordinary app. It does not change the bootloader, system partitions, or Meta Home. It should not be able to brick a headset.

- **Uninstall** (complete removal, either APK variant): `adb uninstall io.github.zombi3slayz.qdisplay`, or delete **QDisplay** in SideQuest → installed apps. Then you can reboot.
- Use the **standard** APK first. The launcher-variant APK only adds a `HOME` intent filter; Horizon OS typically ignores it. Do not use it until the standard build behaves.
- Leave auto-launch off until you have tested the app.
- **Never** follow bootloader-unlock, kexec, or custom-firmware guides against a QDisplay install. Community exploits that exist for old Quest 2 firmware can wipe the device and brick it with no supported recovery. They are out of scope here.
- **Quest 3:** testing this APK is fine. Flashing, custom firmware, or any system-image change on a Quest 3 is out of scope and strongly discouraged.
- Do not post serial numbers, Meta account identifiers, or IP addresses in issues or pull requests.

A Meta developer account and Developer Mode are required to sideload. **QDisplay is not affiliated with, endorsed by, or sponsored by Meta Platforms, Inc.** Meta’s developer materials say Developer Mode is intended for development tasks, and that other uses may result in account limitations, suspension, or termination. Please read Meta’s current terms and use Developer Mode at your own risk.

## Supported inputs

None of these is required. The home app is meant to be usable with whichever you have:

- Hand tracking (pinch on 2D panels)
- Meta Touch controllers (ray + trigger)
- Bluetooth Xbox and PS5 / DualSense gamepads
- Bluetooth keyboard and mouse
- Headset **volume** buttons (the power and Meta / Oculus buttons stay with the system)

Focus should stay visible for keyboard, D-pad, stick, and pointer navigation. Keys are remappable in Settings.

## Repository layout

```
apps/home        Home / launcher app (this is the current APK)
apps/monitor     Monitor-mode streaming / capture module (stub)
apps/store       In-headset app / game store (stub)
companion        Windows / Linux / macOS companion: core library, CLI, web dashboard
catalog          Store catalog schema, examples, and future listings (CC0)
docs             Mission, feasibility, architecture, store plan, test notes
scripts          Build the home APK (you provide the Android SDK)
```

## Building the home app

You need **JDK 17**, **Python 3**, and an Android SDK with platform **API 32** and **build-tools 34.x**. The repo does not ship a toolchain, SDK, or keystore. See [scripts/README.md](scripts/README.md) for install details.

```bash
export JAVA_HOME=/path/to/jdk-17
export ANDROID_HOME=/path/to/Android/Sdk
export ANDROID_SDK_ROOT="$ANDROID_HOME"
./scripts/build.sh
```

Outputs (gitignored):

- `artifacts/qdisplay-0.3.0-debug.apk` — install this one
- `artifacts/qdisplay-0.3.0-launcher-debug.apk` — optional HOME-filter variant

Debug builds are signed with the public Android debug keystore (`~/.android/debug.keystore`). That is not a release key. GitHub Actions runs the same script and uploads the APKs as workflow artifacts.

### Install

On a headset with Developer Mode (SideQuest or `adb`):

```bash
adb install -r artifacts/qdisplay-0.3.0-debug.apk
```

Open **QDisplay** from Library → Unknown Sources. A test checklist is in [docs/home-app-v0.2.md](docs/home-app-v0.2.md). Please file results with the **Device test report** issue template.

## Documentation

- [Story & mission](docs/MISSION.md)
- [Roadmap](ROADMAP.md)
- [Default apps and store plan](docs/default-apps-and-store.md)
- [Architecture](docs/architecture.md)
- [Feasibility](docs/feasibility.md) — what a retail Quest 2 can and cannot do
- [First-run checklist](docs/checklist-milestones-1-2.md)
- [Contributing](CONTRIBUTING.md) · [Security](SECURITY.md) · [Code of Conduct](CODE_OF_CONDUCT.md)

## License

- **Code** (apps, companion, scripts, and project documentation unless noted otherwise): [Apache License 2.0](LICENSE).
- **Catalog data** (schema, examples, and listings under `catalog/`): [CC0 1.0 Universal](catalog/LICENSE).

## Community

Join the [QDisplay Discord server](https://discord.gg/S5PHkpyuFU) to ask questions, share setups, report bugs, and follow development.

## Affiliation and project channels

QDisplay is an independent community project. It is not affiliated with Meta, Microsoft, Sony, or SideQuest.

Official QDisplay social accounts and the Discord server are **managed by AI assistants (bots)**. Treat them as project channels, not as a personal account. Human maintainers remain responsible for this repository and for releases.
