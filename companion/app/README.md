# QDisplay desktop companion (first draft)

> The device logic (adb lookup, install policy, settings, recovery, guard) lives in the shared core,
> [`../qdisplay_core/`](../qdisplay_core/), which also powers the command line
> (`python3 companion/app/qdisplay_cli.py --help`).

A local web dashboard for a Quest running QDisplay. It runs on **Linux
(primary), macOS and Windows**, uses only the Python standard library (3.9
or newer), and opens in your normal browser. It shows devices, logs and live
app state, installs and launches QDisplay, and writes everything to a plain
folder on your PC so you (or a helper with shell access) can read it without
the window.

It is a first draft: tested against a built-in fake headset (`--mock`), not
yet against real hardware.

## Run it

You need Python 3.9+, `adb`, and a headset with Developer Mode on. Install
Python and adb the usual way for your system; `adb` can also come from
SideQuest. scrcpy and the GitHub CLI (`gh`) are optional.

```bash
# Linux
python3 companion/app/qdisplay_companion.py

# macOS (python3 from Xcode Command Line Tools or Homebrew)
python3 companion/app/qdisplay_companion.py

# try it with no headset
python3 companion/app/qdisplay_companion.py --mock
```

```bat
:: Windows (PowerShell or cmd)
python companion\app\qdisplay_companion.py
```

It prints a `http://127.0.0.1:<port>/` address and opens it in your default
browser (`open` on macOS). Press **Ctrl+C** in the terminal to stop; stopping
turns Team link off on the headset and finishes the session log. `SIGTERM`
and `SIGHUP` do the same.

macOS setup, if you need it: `xcode-select --install` (or
`brew install python`), `brew install --cask android-platform-tools`,
`brew install scrcpy gh`. If Python came from python.org, run its
*Install Certificates.command* once.

### Options

| Option | Meaning |
|---|---|
| `--adb PATH` | adb binary or folder. Lookup order: `--adb`, then `$QDISPLAY_ADB`, then SideQuest's bundled adb, then `PATH`, then the Android SDK / Homebrew, then `~/QDisplay/platform-tools` |
| `--allow-protected` | Allow changes (install, update, rollback, uninstall, recovery, launch, settings restore) on a **Quest 3 / 3S**. Refused by default: this project targets the Quest 2 |
| `--port N` | port on 127.0.0.1 (default: any free port) |
| `--no-browser` | do not open a browser |
| `--mock` | fake Quest 2, no hardware |
| `--home DIR` | data folder (default `~/QDisplay`, or `$QDISPLAY_HOME`) |
| `--summary` | print the latest session summary and exit |
| `--no-screens`, `--screen-interval S`, `--live-interval S` | screenshot and polling control |

## The panels

- **Device**: finds adb (and shows where it looked), lists connected
  headsets (serials are shown as the last 4 characters only), shows model, OS
  build, battery and whether QDisplay is installed. **Wi-Fi ADB** helpers:
  find the headset's IP, `adb tcpip 5555`, `adb connect IP`, disconnect, and
  pairing (`adb pair IP:PORT CODE`).
- **Install**: `adb install -r` for a chosen `.apk`, the newest `.apk` in a
  folder, or a file picked in the browser. Installs are **manifest-aware**:
  the APK must be one of our three apps and its SHA-256 and versionCode must
  match an entry in a `qdisplay-releases-v1` manifest (`releases.json` next to
  the APK, an explicit path, or `~/QDisplay/releases.json`). A downgrade needs
  the **Allow downgrade** box (`adb install -r -d`). **Install without a
  manifest entry** is an explicit, off-by-default override; a SHA-256 mismatch
  against a manifest entry is never overridable. Uploaded files have no manifest
  beside them, so they need the override unless `~/QDisplay/releases.json` lists
  them. Every install archives the new APK (and the one it replaces, pulled from
  the headset) under `~/QDisplay/apk-archive/` for rollback. **Launch QDisplay**,
  **Open Monitor mode** (starts `io.github.zombi3slayz.qdisplay.monitor/.LaunchActivity` with the home app's display/source extras when the Monitor APK is installed; otherwise shows “Monitor app not installed” and an Install Monitor button that uses the manifest-aware update flow). The in-home placeholder is not exported and is never targeted. 
  force stop. **Clear app data** and **Uninstall** both ask you to confirm first.
- **Apps & recovery**: versions of QDisplay, Q-UI and Monitor, update from the
  manifest, **roll back** from the archive (`adb install -r -d`, confirm first),
  a warning if the three apps are signed with different keys (the settings
  bridge needs one key), **settings backup** (asks the app to export, pulls the
  file, strips secret-like keys) and **restore** (only stages the file: you
  confirm the import on the headset), **device log pull** into
  `~/QDisplay/device-logs/`, **adb reverse** for the USB video path (safe to
  repeat) and **Recovery** (type `RECOVER`; see below).
- **Live**: sends the Team link broadcasts and polls `status.json`. Shows
  the current screen, focused element, active input source, gamepads, the
  last-inputs table and errors/crash. Below it a live **logcat** stream,
  filtered to the `QDisplay`, `Input` and `InputDevice` tags by default, with
  an **All tags** switch, pause and a text filter.
- **Screen**: an auto-refreshing `adb screencap` preview. If
  [scrcpy](https://github.com/Genymobile/scrcpy) is installed (detected, not
  bundled) a button launches it for real-time mirroring.
- **Team link**: start or stop sharing the session through one **secret
  GitHub gist** (needs `gh auth login` or `GITHUB_TOKEN`), or to a local
  folder only. The gist URL is shown with a Copy button, and a
  **Delete gist** button (with confirm). This reuses
  [`../teamlink/qdisplay_teamlink.py`](../teamlink/) by importing it.
- **Session logs**: where the files below live, with a viewer for each.

Dark and light themes use QDisplay's own colour tokens; the choice is
remembered in the browser. The page loads no external scripts, fonts or
images.

## Session logs (always on while the app runs)

```
~/QDisplay/sessions/2026-12-07_013045/
  session.md              human summary, rewritten every ~5 s and on exit
  status.jsonl            one JSON object per change: {"host_ts": ..., "status": {...}}
  status.json             the latest app status
  logcat.txt              the logcat stream (filtered, or all-tags while that switch is on)
  events.log              companion events + new lines from the headset's events.log
  crash.txt               last crash from the app, or "(none)"
  screenshots/latest.png  latest screen capture
  session.json            url, pid, start time
~/QDisplay/sessions/latest        symlink to the newest session (Linux, macOS)
~/QDisplay/sessions/latest.txt    the newest folder's name (all systems; the only one on Windows)
```

On Windows the folder is `%USERPROFILE%\QDisplay\sessions\...`. Folders are
created private to your user (mode 0700 on Linux and macOS). `logcat.txt`
rotates to `logcat.old.txt` at 20 MB. All text files use LF line endings.

### Reading them (for a person or a helper bot with shell access)

Linux / macOS:

```bash
cat ~/QDisplay/sessions/latest/session.md
tail -n 100 ~/QDisplay/sessions/latest/events.log
tail -n 1   ~/QDisplay/sessions/latest/status.jsonl
tail -n 100 ~/QDisplay/sessions/latest/logcat.txt
cat ~/QDisplay/sessions/latest/crash.txt
```

Windows PowerShell:

```powershell
Get-Content $env:USERPROFILE\QDisplay\sessions\$(Get-Content $env:USERPROFILE\QDisplay\sessions\latest.txt)\session.md
Get-Content -Tail 100 $env:USERPROFILE\QDisplay\sessions\$(Get-Content $env:USERPROFILE\QDisplay\sessions\latest.txt)\events.log
```

Any system: `python3 companion/app/qdisplay_companion.py --summary` prints
the latest `session.md`.

## Safety

- The server listens on **127.0.0.1 only**. Every request must carry a
  per-run random token and a loopback `Host` header, so other websites and
  other machines cannot drive it. The page sends a strict
  Content-Security-Policy and `X-Frame-Options: DENY`.
- Only a short **allow-list of adb commands** is ever run: `qdisplay_core/guard.py`,
  shared with the CLI. Anything else, including `reboot`, `fastboot`, `flash`,
  bootloader, recovery, `settings`, `setprop`, `su` and `rm`, is refused before it
  reaches adb. The mock headset goes through the same check. The full list of
  allowed commands, including the ones recovery uses, is in
  [../qdisplay_core/README.md](../qdisplay_core/README.md#what-the-guard-allows).
- Uninstall, rollback, clear-data, recovery (`RECOVER`) and gist deletion need an
  explicit confirm. Settings restore only stages a file; the headset asks you.
- **Quest 3 / 3S are protected**: install, update, rollback, uninstall,
  clear-data, launch, force-stop, recovery and settings restore are refused with
  a 403 unless you start the app with `--allow-protected`. Reading and backing up
  still work.
- Recovery never runs `cmd package set-home-activity` (no guessed component names).
  It only clears our package as the HOME role holder if it is the current default,
  then re-enables `com.oculus.vrshell` if that package is disabled, and uninstalls
  our three apps.
- HTTP status from the API:
  **422** is a bad or unverified request (missing or mismatched releases manifest,
  invalid APK, a settings file the bridge cannot accept);
  **403** is a policy refusal (Quest 3 / 3S protection, a command the adb allow-list
  refused, a missing token, or a non-loopback `Host`).
- It never touches firmware or system settings. **No flashing, ever.**
- Data lives beside the sessions folder: `~/QDisplay/{sessions, uploads,
  apk-archive, settings-backups, device-logs, operations.log, releases.json}`
  (`$QDISPLAY_HOME` or `--home` moves all of it).

## Tests

```bash
python3 companion/app/tests/test_companion_mock.py        # 62 tests, ~20 s, no headset
python3 -m unittest discover -s companion/tests            # the shared core, instant
QD_TEST_GIST=1 python3 companion/app/tests/test_companion_mock.py MockApp.test_07_real_gist   # real gist, then deleted
```

## Limits

- Not yet tried on a real headset or on real Windows/macOS machines
  (Windows- and macOS-specific code paths are covered by mocked tests only).
- One headset at a time. `adb screencap` is the 2D compositor, not the
  stereo VR view. Screenshots are full size locally, every 5 s by default.
- Closing the terminal window on Windows does not run the shutdown steps
  (use Ctrl+C); the session files are still intact.
- A secret gist is unlisted, not private. Delete it after the session.
- scrcpy, adb, `gh` and Python are not bundled.
