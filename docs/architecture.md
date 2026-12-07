# QDisplay architecture (v0.2)

The monorepo is split so teams can work in parallel, and so display
functionality stays separate from any OS modification.

```
┌────────────── Headset (Android / Horizon OS) ──────────────┐
│ Home app  io.github.zombi3slayz.qdisplay  (apps/home)                   │
│  HomeActivity      launcher UI (apps, tiles, status)       │
│  SettingsActivity  all settings (SharedPreferences         │
│                    file "qdisplay")                        │
│  InputTestActivity raw input / controller test             │
│  MonitorActivity   ENTRY POINT for monitor mode  ◄── hook  │
│        │  intent action io.github.zombi3slayz.qdisplay.MONITOR          │
│        ▼                                                   │
│ Monitor module (apps/monitor): streaming client, wired     │
│ capture, virtual screen renderer. Reads monitor settings.  │
│                                                            │
│ Store (apps/store): catalog UI, control-compatibility      │
│ filters. Reads catalog/ metadata.                          │
└───────────────▲────────────────────────────────────────────┘
                │ ADB (USB now, Wi-Fi later) / stream network
┌───────────────┴─────────── PC ─────────────────────────────┐
│ Companion (companion/): Windows + Linux. Install / update  │
│ APKs, push settings and theme tokens, pull logs, start     │
│ Monitor mode, later run the stream server.                 │
└────────────────────────────────────────────────────────────┘
```

## Home app (`apps/home`)

Source is in `apps/home/app/src/io/github/zombi3slayz/qdisplay/`.

- `HomeActivity` — launcher
- `SettingsActivity` — settings
- `BaseActivity` — theme, brightness, key remapping, gamepad stick
  navigation, app-level actions
- `Prefs` — setting definitions, persistence, export / import
- `KeyMap` — key → action table
- `AppRepo` — app list and usage
- `Shortcuts` — resolving streaming, capture, and system targets
- `Ui` and `L` — styling and the log

It is structured as a launcher from day one: `singleTask`,
`stateNotNeeded`, Back suppressed when started as HOME, refresh on
package changes. The HOME filter is added only in the launcher build
variant (`<!--HOME_FILTER-->` in `AndroidManifest.xml`, filled by
`scripts/build.sh`).

**Design system:** every color, radius, and type size comes from
`apps/home/app/assets/theme_tokens.json`, with keys
`themes.{dark,light,midnight,contrast}`, `accents`, `wallpapers`,
`shape`, and `type`. To reskin a build, point
`QDISPLAY_THEME_TOKENS` at another file (or drop
`design/theme_tokens.json` in the repo root; that path is gitignored)
and rebuild. For a quick on-headset iteration, push the file to
`/sdcard/Android/data/io.github.zombi3slayz.qdisplay/files/theme_tokens.json`
and use Settings › Display › Reload.

## Monitor module contract (`apps/monitor`)

The receiver currently lives in a sibling tree (`/workspace/quest-monitor`,
package `io.github.zombi3slayz.qdisplay.monitor`). It is expected to move
into `apps/monitor` in M2. The protocol is documented in
[qdmp-protocol.md](qdmp-protocol.md) (a copy of the Monitor
`PROTOCOL.md`).

- **Entry:** when package `io.github.zombi3slayz.qdisplay.monitor` is
  installed, every Monitor launch site (home tile, menu, Settings ›
  Open Monitor mode, F2 / startup.mode, remapped MONITOR action) starts
  it **explicitly** (`setPackage` + `setClassName` of
  `.LaunchActivity`, action `io.github.zombi3slayz.qdisplay.MONITOR`)
  and passes the current screen settings as extras. Helper:
  `Shortcuts.monitorIntent(context)` / `Shortcuts.launchMonitor`.
  A `<queries>` entry names that package so this works on API 30+.
- **Fallback:** if the Monitor APK is not installed, Home starts its
  built-in placeholder `MonitorActivity` **by class**. The placeholder
  is not exported and no longer declares an implicit MONITOR
  filter, so `am start -a io.github.zombi3slayz.qdisplay.MONITOR` only
  reaches the Monitor APK (no chooser).
- **From adb / the companion**, prefer the explicit component:
  `adb shell am start -n io.github.zombi3slayz.qdisplay.monitor/.LaunchActivity`.
- **Intent extras** (all optional; the receiver also accepts a pushed
  `monitor-settings.json`):

  | Extra | Example | Notes |
  |---|---|---|
  | `display.screen_size` | `Large` | Small / Medium / Large / Huge / Cinema |
  | `display.distance` | `1.5 m` | As stored in Home settings |
  | `display.curvature` | `Flat` | Flat / Slight / Medium / Strong |
  | `display.theme` | `Dark` | Home theme name |
  | `monitor.source` | `PC wired (USB)` | Home label |
  | `source` | `usb` | Normalised: `auto` / `wireless` / `usb` / `hdmi` / `ask` |
  | `width_m`, `distance_m`, `curvature` | `1.8` | Numeric layout (receiver-side) |
  | `host`, `port`, `theme` | | Optional connection / look overrides |

- **Wired** means the QDMP USB stream via `adb reverse` (works on
  Quest 2). HDMI Link is a **separate optional hand-off** (the HDMI
  Link tile, or `source=hdmi`), not the meaning of Wired. The older
  settings value `Wired HDMI` is treated as USB.
- **Monitor settings** (codec, bitrate, host) have no second Unknown
  Sources icon. Home Settings › Monitor connection settings starts
  `io.github.zombi3slayz.qdisplay.MONITOR_SETTINGS` when the APK is
  installed; the immersive app also opens that panel from inside
  itself. Default stream: 1080p60 H.264 at 20 Mbit/s, adjustable.
- **Settings still stored in this app:** SharedPreferences file
  `qdisplay`: `monitor.source` (`PC wireless` / `PC wired (USB)` /
  `Ask each time`), `display.screen_size`, `display.distance`,
  `display.curvature`, `conn.display_pref`, `conn.stream`,
  `conn.capture`.
- **Platform constraints:** third-party apps cannot read UVC capture
  devices on current Horizon OS, so a capture card still needs Meta
  HDMI Link. Wireless and USB both use the Monitor app's QDMP client
  (ALVR / Virtual Desktop / Air Link remain optional hand-offs).
- **Last mode:** Home writes the `last_mode` key (`home` / `monitor`),
  which `startup.mode = Last used` uses.

## Store and catalog (`apps/store`, `catalog/`)

The store is a planned in-headset UI over a community catalog
(hybrid listings plus deep links; upstream APK downloads only; no
ROM links). Entries declare input support with a source and
confidence. See [default-apps-and-store.md](default-apps-and-store.md)
and `catalog/store-catalog.schema.json`. Catalog data is CC0.
Binaries are not stored in this repository.

## Companion (`companion/`)

Linux, Windows and macOS, Python (standard library only), talking to the headset over ADB:

- `companion/qdisplay_core/`: the shared core and command line. Finds adb (override, SideQuest, PATH, SDK), detects
  a Quest 2 (a Quest 3 / 3S is protected), installs / updates / rolls back our three APKs against a
  `qdisplay-releases-v1` manifest (SHA-256 + versionCode), backs up and stages settings through the app's
  `EXPORT_SETTINGS` / `IMPORT_SETTINGS` bridge (secrets never leave the app, the headset asks for confirmation on import),
  pulls logs, and offers a conservative recovery (it never runs `set-home-activity`: no guessed home component). Every adb command passes one allow-list (`guard.py`).
- `companion/app/`: the local web dashboard on top of that core, plus Team link session logs.
- `companion/teamlink/`: Team link sharing.
- `adb shell am start -n io.github.zombi3slayz.qdisplay.monitor/.LaunchActivity` (falls back to the in-app placeholder only when started from Home and the Monitor APK is missing), and `adb reverse tcp:47800 tcp:47800` for the wired
  Monitor stream (protocol: [`qdmp-protocol.md`](qdmp-protocol.md); the repo's copy, synced from the Monitor tree until Monitor moves to `apps/monitor` in M2).

Settings import already works in-app (Developer › Import); the companion also uses the settings bridge above.

See [../companion/README.md](../companion/README.md) and [../companion/qdisplay_core/README.md](../companion/qdisplay_core/README.md).

## Build and release

- `scripts/build.sh` uses `aapt2`, `javac` (`--release 8`) and `d8`,
  then `zipalign` and `apksigner`, and writes two APKs plus `.sha256`
  files to `artifacts/`.
- Contributors and CI provide JDK 17, Android SDK platform 32, and
  build-tools 34.x. There is no vendored toolchain or keystore in the
  repo. Debug builds use `~/.android/debug.keystore` (public Android
  debug credentials). See [../scripts/README.md](../scripts/README.md).
- Version comes from `BuildInfo.VERSION` and `versionName` in the
  manifest.
- GitHub Actions (`.github/workflows/build-home.yml`) runs the same
  script and uploads the APKs as artifacts.
