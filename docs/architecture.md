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

- **Entry:** `Intent("io.github.zombi3slayz.qdisplay.MONITOR")`. Today it resolves
  to `MonitorActivity`, which is exported. From adb:
  `adb shell am start -a io.github.zombi3slayz.qdisplay.MONITOR`.
  - Option A: ship code inside this package and replace
    `MonitorActivity`’s body.
  - Option B: ship a separate APK that declares the same action, and
    point the home tile at it (`setPackage` in one place:
    `BaseActivity` / `HomeActivity` use `MonitorActivity.ACTION`).
- **Optional extras (proposed):** `source` = `wireless` | `wired`,
  `stream_pkg`.
- **Settings to read:** SharedPreferences file `qdisplay`, string
  values:
  - `monitor.source` (`PC wireless` / `Wired HDMI` / `Ask each time`)
  - `display.screen_size`, `display.distance`, `display.curvature`
  - `conn.display_pref`, `conn.stream`, `conn.capture`
  - In a separate APK, these come from an exported settings JSON or a
    ContentProvider, still to be added.
- **Platform constraints:**
  - Third-party apps cannot read UVC capture devices on current
    Horizon OS; wired input means Meta HDMI Link for now.
  - Wireless input can use ALVR (open source) or a custom stream
    client.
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

Windows and Linux, talking to the headset over ADB:

- `adb install -r <apk>` for updates (same debug or release key)
- `adb push` / `adb pull` of
  `/sdcard/Android/data/io.github.zombi3slayz.qdisplay/files/{qdisplay-settings.json,theme_tokens.json,logs/qdisplay.log}`
- `adb shell am start -a io.github.zombi3slayz.qdisplay.MONITOR`

Settings import already works in-app (Developer › Import). A broadcast
based remote import can be added later.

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
