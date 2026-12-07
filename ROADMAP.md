# QDisplay roadmap

This is a working plan, not a promise. It summarizes the project goals
(a custom, controller-optional Quest display environment with a safe
recovery path) and the decisions already settled for v1 development.

A fully independent OS is a later research track only. It is **not** a
requirement for 1.0, and this repository will not ship flashing tools.

## Decisions already made

| Question | Decision |
|---|---|
| How independent should the launcher be? | Replace as much of the Quest interface as is **safely** possible. Today that still means a sideloaded app you open; deeper Home replacement is later and only if it stays reversible. |
| Display connections | **Both** wireless PC streaming and wired HDMI, as far as the platform allows. |
| Controls | Hand tracking, Touch controllers, Bluetooth keyboard / mouse, and Xbox / PS5 pads, with **none required**. Headset volume keys where the OS allows; power and Meta buttons stay with the system. |
| Companion platforms | **Windows and Linux from the start.** |
| OS changes | Stay on Horizon OS for the product. **Eventually research** a fully independent OS, with a separate risk review and a proven recovery path. No flashing in the near term. |

Guiding rules: preserve original hardware features, avoid irreversible
mods, keep a known-good recovery path, keep display functionality
separate from any OS experiment, and never flash a Quest 3.

## Now (v0.2.x) — perfect the home screen

The home app already includes:

- Clock, status, app grid, favorites, hide / uninstall
- Quick tiles for Monitor mode, PC streaming, and HDMI Link
- Dark, light, midnight, and high-contrast themes, plus accent and scale
- Settings with remapping, a live controller tester, export / import
- Input support for the devices listed above

Still to do on home:

- On-device test pass (Quest 2 first; Quest 3 APK testing is welcome)
- Polish focus, layout, and empty states from real headset use
- Optional, off-by-default “open on boot” using a normal
  `BOOT_COMPLETED` receiver (no system app swap)
- Confirm what the launcher-variant APK actually does on current
  Horizon OS (expected: nothing; Meta Home stays in charge)

## Next — monitor mode (`apps/monitor`)

Monitor mode is the main product goal: the headset as a virtual monitor.

1. Wireless PC desktop (reuse or wrap [ALVR](https://alvr.app/) or a
   similar open stack before inventing a new protocol).
2. Apply saved screen size, distance, and curvature to a real surface.
3. Wired path: Meta’s HDMI Link is the practical capture option today,
   because Horizon OS blocks third-party UVC access. Keep checking for
   a safe supported path into our own app.
4. Optional passthrough background, aspect ratio, reconnect, and basic
   latency / drop stats.

## Next — companion (`companion/`)

A desktop app for Windows and Linux that talks to the headset over ADB
(USB first, Wi-Fi later):

- Detect the device, show battery / version / connection (no serials in
  published logs)
- Install and update the APK (same signing key)
- Pull logs, export / push settings and theme tokens
- Backup and a documented, one-click path back to “just uninstall QDisplay”
- Later: start monitor mode and host or launch the stream server

## Next — default apps and the store (`apps/store`, `catalog/`)

The headset environment should come with a small, useful default set
and a way to discover more software by **what it needs**, not only by
genre. See [docs/default-apps-and-store.md](docs/default-apps-and-store.md).

Settled store decisions:

- **Hybrid** open catalog plus deep links (SideQuest, Meta Store, or
  the author’s site). We do not preload SideQuest.
- **Upstream release downloads only** — no mirroring or rehosting of
  APKs. Verify SHA-256 and the signing certificate.
- **Emulators are optional.** The catalog never links to ROMs, BIOS
  files, or other game data.
- Catalog data is **CC0**; the store client is Apache-2.0.
- The store is planned as a separate APK opened from a Home tile.

Also planned:

- Input-compatibility filters (hand tracking, Touch controllers,
  Bluetooth gamepads, keyboard / mouse) with provenance and confidence
- A companion “setup bundle” (Core / Recommended / Optional tiers)
- Community catalog pull requests against `catalog/apps/`

## Later

- Richer virtual display layouts (dual / triple / cinema) once a single
  screen is solid
- Xbox as an HDMI source (HDCP will block some content)
- Startup mode selection: Home, Monitor, or last-used
- Quest 3 as a first-class supported **app** target after the Quest 2
  path is stable (still no firmware work)
- Independent-OS research only: bootloader state, vendor drivers,
  recovery images. Any experiment would need an explicit go-ahead and
  must not land as a default install path in this project.

## Version sketch

| Version | Focus |
|---|---|
| 0.1.0 | First on-headset test APK |
| 0.2.0 | Home, input, themes, settings (current source) |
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
