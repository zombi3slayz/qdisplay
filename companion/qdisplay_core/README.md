# qdisplay_core: the shared companion core

Standard library only (Python 3.9+), no GUI toolkit. The web dashboard
(`../app/`) and the command line both sit on this package, so adb lookup,
install policy, settings, recovery and the safety guard exist exactly once.
Nothing here talks to a headset unless a caller hands it a real adb runner;
the tests use the in-memory fake in `fake.py`.

```
adb/        find.py (locate adb), devices.py (parse + classify), runner.py (real / guarded runner)
apk/        axml.py (read package + versionCode from an APK), releases.py (manifest), manager.py (install, update, rollback, archive)
guard.py    the adb allow-list (every command passes it)
settings.py backup / restore through the app's EXPORT_SETTINGS / IMPORT_SETTINGS bridge
logs.py, device_info.py, signing.py, recovery.py, operations.py, paths.py, constants.py
video/      QDMP framing helpers, adb reverse, VideoSender interface + stub
fake.py     fake adb used by tests and by the dashboard's --mock
cli.py      the command line
```

## Command line

```bash
cd companion
python3 -m qdisplay_core devices
python3 -m qdisplay_core info
python3 -m qdisplay_core install qdisplay-0.3.0-debug.apk --manifest releases.json
python3 -m qdisplay_core update --manifest releases.json --app monitor
python3 -m qdisplay_core rollback --app home
python3 -m qdisplay_core backup-settings
python3 -m qdisplay_core restore-settings ~/QDisplay/settings-backups/qdisplay-settings-....json   # then confirm on the headset
python3 -m qdisplay_core logs [--bugreport]
python3 -m qdisplay_core recover --confirm RECOVER
python3 companion/app/qdisplay_cli.py --help        # same thing, from the repo root
```

Global flags: `--adb PATH`, `--serial SERIAL` (needed when several devices are
attached), `--allow-protected` (see below). Exit code 0 means success.

## Finding adb

Order, first hit wins:

1. `--adb PATH` (a file, or a folder containing `adb`).
2. `$QDISPLAY_ADB`.
3. **SideQuest's bundled adb** (Windows `%APPDATA%\SideQuest\platform-tools\adb.exe` and the
   `Programs\SideQuest\resources\app.asar.unpacked\build\platform-tools` folders; macOS
   `SideQuest.app/Contents/Resources/...`; Linux `~/.local/share/SideQuest`, `/opt/SideQuest`, ...).
   SideQuest comes before `PATH` because it is usually where the headset's USB-debugging
   prompt was accepted, and two adb versions fight over one server.
4. `adb` on `PATH`.
5. The Android SDK (`ANDROID_HOME`, `ANDROID_SDK_ROOT`, well-known SDK folders, Homebrew), then
   `~/QDisplay/platform-tools`.

An override that points at nothing is an error, not a silent fall-through to a
different adb. `../teamlink/qdisplay_teamlink.py` uses the same order (a test keeps the two in step).

## Install, update and rollback

Only three packages are ever installed or uninstalled:
`io.github.zombi3slayz.qdisplay` (home), `.qui` and `.monitor`.

* **Manifest-aware.** `install` needs a releases manifest and checks, before adb is run, that the APK's
  package is one of ours, and that its **SHA-256, versionCode and versionName** equal the manifest entry
  (`format: qdisplay-releases-v1`; see `releases.example.json`). The manifest is the explicit
  `--manifest`, else `releases.json` next to the APK, else `~/QDisplay/releases.json`.
* **Override, off by default.** `--allow-unverified` (dashboard: "Install without a manifest entry")
  installs an APK that has no manifest or no entry in it. It is recorded as `unverified` in the
  result and the operations log. It never overrides a SHA-256 *mismatch* against an entry that exists,
  and it never lets a foreign package through.
* **Versions.** An older versionCode than the one on the headset is a downgrade and needs
  `--allow-downgrade` (`adb install -r -d`). Downgrades fail across different signing keys, and some
  packages refuse them; the fallback is uninstall + install, which **wipes app data** (back up settings first).
* **Archive.** Each install copies the new APK, and the APK it replaces (pulled from the headset), to
  `~/QDisplay/apk-archive/<package>/` with a `.sha256` sidecar. `rollback` reinstalls the newest archived
  version older than the one installed (or `--version-code N`) with `-r -d`, after re-checking the sidecar.
* **Signing.** After installs the dashboard (and `signing.py`) compare the signing certificates of the
  installed apps and warn if they differ; the settings bridge needs one key (dev builds use the standard
  debug keystore).

## Settings

`backup-settings` sends the package-scoped `EXPORT_SETTINGS` broadcast
(`am broadcast -p <package> -a io.github.zombi3slayz.qdisplay.EXPORT_SETTINGS`), pulls
`files/settings-export.json` (falling back to the v0.3 `qdisplay-settings.json`, and to `run-as` on a
debuggable build), strips secret-like keys, and saves under `~/QDisplay/settings-backups/`.
`restore-settings` strips them again, pushes the file to `files/import/settings.json`, and sends
`IMPORT_SETTINGS`; the headset applies it only after you **confirm on the headset**. The package is
configurable (home, Q-UI or Monitor). Secrets (pairing tokens, passwords, credentials, keys) are never saved,
exported, or pushed.

## Recovery

`recover --confirm RECOVER` (dashboard: type `RECOVER`) is conservative. It runs exactly these steps, through the guard:

1. `adb shell cmd package resolve-activity --brief -c android.intent.category.HOME`, to see whether our app is the default Home.
2. Only if it is: `adb shell cmd role remove-role-holder android.app.role.HOME io.github.zombi3slayz.qdisplay`.
3. `adb shell pm list packages -d`; only if `com.oculus.vrshell` is listed as disabled: `adb shell pm enable com.oculus.vrshell`.
4. `adb uninstall` of each of the three QDisplay packages (already absent counts as done).

No flashing, no factory reset, no bootloader, no `settings`/`setprop`, nothing outside our packages. Recovery **never runs** `cmd package set-home-activity`: a replacement home component is never guessed. Clearing our package as the HOME role holder (when it is the current default) and re-enabling `com.oculus.vrshell` only if it is disabled is enough; the system keeps or restores its own home.

## Launch Monitor

If `io.github.zombi3slayz.qdisplay.monitor` is installed (`pm path`, then `pm list packages`), the CLI `monitor` command and the dashboard **Open Monitor mode** button run:

```
adb shell am start -n io.github.zombi3slayz.qdisplay.monitor/.LaunchActivity \
  -a io.github.zombi3slayz.qdisplay.MONITOR \
  --es display.screen_size Large --es display.distance '1.5 m' \
  --es display.curvature Flat --es display.theme Dark \
  --es monitor.source 'PC wireless' --es source wireless
```

Those are the same string extras the home app's `Shortcuts.putMonitorExtras` sends (Prefs defaults if you don't override them). The home placeholder `MonitorActivity` is **not exported** and is never started with `-n`. HomeActivity has no exported extra that opens Monitor, so if the APK is missing the companion reports **Monitor app not installed** (the dashboard offers the manifest-aware Install Monitor button).

## What the guard allows

`guard.py` refuses every adb command that does not match one of these (arguments after any `-s SERIAL`):

| Command | Allowed form |
|---|---|
| `devices`, `get-state`, `version`, `start-server` | any |
| `install` | `-r [-d] <file>.apk` only |
| `uninstall` | one of our three packages only |
| `pull` | `files/{settings-export,qdisplay-settings,monitor-settings}.json`, `files/logs/*.log`, `files/teamlink[/*]` under one of our packages, and `/data/app/.../*.apk` (archive before update) |
| `push` | a local `.json` to `files/import/settings.json`, `files/theme_tokens.json` or `files/monitor-settings.json` under one of our packages |
| `shell` | `getprop [ro.*]`, `dumpsys battery`, `dumpsys package <ours>`, `pm list packages [-d]`, `pm path <ours>`, `pm clear <home>`, `pm enable com.oculus.vrshell`, `pidof <ours>`, `df -h`, `am start` (home launcher activity, or `io.github.zombi3slayz.qdisplay.monitor/.LaunchActivity` plus the home app's `--es` display/source extras), `am force-stop <home>`, `am broadcast -p <ours> -a <TEAMLINK_* / EXPORT_SETTINGS / IMPORT_SETTINGS>`, `mkdir -p .../files/import`, `ip -f inet addr show wlan0`, `cmd package resolve-activity --brief -c android.intent.category.HOME`, `cmd role remove-role-holder android.app.role.HOME <ours>`, `run-as <ours> cat .../shared_prefs/qdisplay.xml` |
| `exec-out` | `screencap -p` and the fixed Team link `cat`/`tail` form |
| `bugreport` | a local `.zip` |
| `reverse` | `tcp:P tcp:P` (P 1024-65535), `--remove tcp:P`, `--list` |
| `tcpip`, `connect`, `disconnect`, `pair`, `logcat` | validated ports / addresses / 6-digit codes / safe flags |

A deny list (`reboot`, `fastboot`, `flash`, `bootloader`, `recovery`, `sideload`, `settings`, `setprop`, `su`, `rm`, `dd`,
`mount`, `wipe`, `factory`, ...) is applied to `shell` and `exec-out` as a second layer.

## Protected headsets

A Quest 3 / 3S is **protected**: mutating commands
are refused unless you pass `--allow-protected` (dashboard: start it with `--allow-protected`). Detection reads
`model` / `device` / `product` from `adb devices -l` and `getprop` (`hollywood` is Quest 2, `eureka` Quest 3, `seacliff` Quest Pro).

## Dashboard HTTP status

The web dashboard (`../app/`) maps core outcomes to these HTTP codes (the CLI uses exit status 0 or 1 instead):

* **422** — bad or unverified request: missing or mismatched releases manifest, invalid APK, or a settings file the bridge cannot accept.
* **403** — policy refusal: a Quest 3 / 3S without `--allow-protected`, a command the adb allow-list refused, or a missing token / non-loopback `Host`.

## Data folders

Everything sits under `~/QDisplay/` (override with `$QDISPLAY_HOME`, or `--home` in the dashboard), next to the dashboard's
`sessions/` folder:

```
sessions/ uploads/ apk-archive/ settings-backups/ device-logs/ operations.log releases.json (optional)
```

## Video sender

The wire format is **QDMP**; the canonical spec is [`docs/qdmp-protocol.md`](../../docs/qdmp-protocol.md) (the repo's copy, synced from the Monitor tree's `PROTOCOL.md` until Monitor moves to `apps/monitor` in M2; that file lands with the Monitor commit, so the link may dangle until this branch is rebased). `video/protocol.py` only mirrors its constants. Decisions that shape this side:

* The PC is the TCP server (47800; UDP discovery 47801; mDNS `_qdmp._tcp` with TXT `version`, `port`, `name`, `codecs`, `auth`).
  `announce_payload` and `mdns_txt` build them; the name is human readable and carries no serial or account id.
* **One client at a time.** A second client gets `CONTROL {"type":"error","code":"busy"}` and is closed
  (`SessionGate`). Error codes are the closed set `version`, `busy`, `unsupported_codec`, `auth_required`, `bad_message`.
* **`adb reverse` for USB is owned by the companion** and is idempotent: `ensure_adb_reverse` checks `adb reverse --list`
  first, so it is safe even if a standalone sender (`qdmp_sender.py --adb-reverse`) set it already.
* **CONFIG changes only at an IDR boundary**, followed immediately by `VIDEO_CONFIG` and an IDR frame
  (`validate_config_boundaries` checks a stream against the rule). `CONFIG.features` may include
  `force_idr` **only** when the encoder can force an IDR within 100 ms; the stub and an ffmpeg-pipe
  path (including `qdmp_sender.py`) must leave it off (`force_idr_capability`). The headset may send
  `keyframe_ack` and `set_bitrate` hints; helpers parse and clamp them.
* PTS is microseconds on a monotonic clock and is used as the MediaCodec presentation time (A/V sync lands with v2).
* INPUT (0x20) stays off in milestone 1 (settings schema in milestone 2). Audio is QDMP v2 on the same socket, types
  0x30-0x3F. PIN + TLS-PSK arrives in milestone 3; secrets stay in the Monitor app's private storage and never appear in exports.
* The product sender is our GStreamer-based `VideoSender` (interface in `video/sender.py`, today only `VideoSenderStub`).
  The Monitor tree's `qdmp_sender.py` stays a test/reference sender.

## Tests

```bash
python3 -m unittest discover -s companion/tests     # from the repo root
```
