# QDisplay roadmap

QDisplay gives unused VR headsets a second life as monitors and small
computers, so capable hardware does not end up as waste.

This is a simple public checklist of what is done, what we are building
now, and what comes next. It is a plan, not a promise, and the order may
change. Everything we ship is meant to be reversible: we build on the
stock system, we do not flash firmware, and uninstalling QDisplay should
always return the headset to the way you found it. We will not risk your
device.

## Done

- [x] Project setup and the open-source repository
- [x] Home app v0.1 and v0.2
  - Home screen with apps, favorites, and quick tiles
  - Settings, including dark and light themes
  - Gamepad support (Quest, Xbox, and PlayStation controllers), plus keyboard and mouse
  - Controller and input test
- [x] Open store catalog format, so listings can be filtered by compatible controls

## In progress

These are being built and tested now:

- [ ] Home app v0.3 first-run tutorial, so new people can learn the app
- [ ] Desktop companion app for Linux, Windows, and macOS
- [ ] Session sharing for debugging, so a connected computer can show logs and what is happening on the headset

## Next

- [ ] Monitor mode: use the headset as a virtual display, both wireless and wired
- [ ] Display settings that actually apply: screen size, distance, and curve
- [ ] Hand tracking and controller polish
- [ ] In-headset app store client
- [ ] A default apps bundle you can install in one step

## Later

- [ ] Deeper launcher integration, only if it stays safe and easy to undo
- [ ] Long-term research into a fully independent OS. This is exploratory only. It is not required for version 1.0, and this project will never put a device at risk.

## How to help

| Version | Focus |
|---|---|
| 0.1.0 | First on-headset test APK |
| 0.2.0 | Home, input, themes, settings |
| 0.3.0 | First-run tutorial, Team link hooks (current source) |
| 0.3.x | Wireless monitor mode |
| 0.4.x | Companion v1 (install / logs / backup) |
| 0.5.x | Store + catalog filters; default-app set |
| 0.6.x | Wired capture path, as far as the OS allows |
| 0.7.x | Xbox / gamepad display polish |
| 0.9.x | Release candidate, recovery drills |
| 1.0.0 | Stable sideloaded environment on stock Horizon OS |

Numbers may shift as modules land. Hardware inventory, ADB access, and
a documented uninstall path stay ahead of every feature that could
change how the headset starts.
