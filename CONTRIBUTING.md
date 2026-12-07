# Contributing to QDisplay

Thanks for helping build a safer, more useful standalone display environment
for Meta Quest. Please read this guide and the [Code of Conduct](CODE_OF_CONDUCT.md)
before you open a pull request.

Questions or ideas? Chat with the community on the [QDisplay Discord server](https://discord.gg/S5PHkpyuFU).

## Safety rules

These are not optional:

1. **No firmware flashing.** Do not contribute bootloader unlockers, custom
   kernels, kexec helpers, system-image patches, or instructions that tell
   people to flash a headset. Research notes may discuss *why* those paths are
   risky; they must not include exploit steps or flash procedures.
2. **Keep a recovery path.** Headset changes must remain ordinary sideloaded
   apps that uninstall with `adb uninstall io.github.zombi3slayz.qdisplay`.
3. **Do not commit secrets.** No keystores, signing keys, API tokens, APKs, or
   personal device data (serials, accounts, IPs).
4. **Separate display work from OS work.** Monitor-mode and streaming code
   belongs in `apps/monitor` (and the home-app hook). It must not depend on a
   modified OS.

## Where to work

| Area | Path | Status |
|---|---|---|
| Home / launcher app | `apps/home` | Implemented (v0.2.0), needs on-device testing |
| Monitor mode | `apps/monitor` | Stub — see that README and `docs/architecture.md` |
| App / game store | `apps/store` + `catalog/` | Stub client; schema + example catalog entry are here |
| PC companion | `companion/` | Stub — Windows and Linux from the start |
| Docs | `docs/` | Living notes |
| Build | `scripts/build.sh` | Working for the home app |

Please open an issue (bug, feature, or device test report) before large
changes, so we can agree on the approach.

## Development setup

You need JDK 17, Python 3, and an Android SDK with `platforms;android-32` and
`build-tools;34.0.0`. This repo does not vendor a toolchain. Full steps are in
[scripts/README.md](scripts/README.md).

```bash
export JAVA_HOME=...          # JDK 17
export ANDROID_HOME=...       # Android SDK
export ANDROID_SDK_ROOT="$ANDROID_HOME"
./scripts/build.sh
```

APKs land in `artifacts/` (gitignored). Install the **standard** APK first:

```bash
adb install -r artifacts/qdisplay-0.2.0-debug.apk
```

The application id is `io.github.zombi3slayz.qdisplay`. Changing it is a breaking change
for existing installs; do not rename the package unless the maintainers agree.

The project is a small plain-Java Android app (Java 8 language level,
`--release 8`, no AndroidX or Gradle yet) so the APK stays tiny and easy to
build in CI. A Gradle port is welcome if it produces the same two APK
variants and does not require a new toolchain in the repo.

### On-device testing

- Developer Mode is required to sideload.
- Test with as many of these as you have, and none should be required: hand
  tracking, Touch controllers, Bluetooth keyboard and mouse, Xbox or PS5
  pads.
- File results with the **Device test report** issue template. Never paste
  serial numbers.
- Sideloading on a Quest 3 is fine. Flashing a Quest 3 (or any headset) is
  not.

## Pull requests

- Keep changes focused. Do not mix a home-app fix with an unrelated catalog
  redesign.
- Follow the PR template: summary, component, how you tested, safety checks.
- Match the existing Java style in `apps/home` (compact, no new framework
  unless there is a clear need).
- Update docs when you change behavior, settings keys, or the monitor-mode
  contract (`Intent` action `io.github.zombi3slayz.qdisplay.MONITOR`).
- Run `./scripts/build.sh` for home-app changes, or rely on the GitHub
  Actions workflow once the repo is published.

## License

By contributing, you agree that:

- Code, scripts, and project documentation are licensed under the
  Apache License 2.0.
- Catalog data you add under `catalog/` (JSON listings, schema
  changes, examples) is dedicated to the public domain under CC0 1.0.
