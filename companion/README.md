# QDisplay companion

PC-side tools for QDisplay, for **Linux (primary), macOS and Windows**. The
code is Python 3.9+ with the standard library only (no Qt, no pip installs).

| Folder | What it is | Status |
|---|---|---|
| [`qdisplay_core/`](qdisplay_core/) | **Shared core library + CLI**: adb lookup (SideQuest aware), device detection, manifest-aware APK install / update / rollback, settings backup and restore, device info and logs, recovery, the adb allow-list guard, and the video-sender stub | tested with a fake adb, no headset needed |
| [`app/`](app/) | **Desktop companion**: a local web dashboard (127.0.0.1) with device, install, apps and recovery, live state and logcat, screen, Team link and always-on session logs. Uses the core | first draft, tested with `--mock` |
| [`teamlink/`](teamlink/) | **Team link**: share a live headset session through one secret GitHub gist, plus a reader for it. The app imports this | working, tested with a real gist |

Quick start: `python3 companion/app/qdisplay_companion.py` (Windows:
`python companion\app\qdisplay_companion.py`). Add `--mock` to try it
without a headset. The app writes everything under `~/QDisplay/`, and the
session logs can be read with plain `cat` (see [app/README.md](app/README.md)).

Command line (same core, same safety guard):
`python3 companion/app/qdisplay_cli.py devices` or, from `companion/`,
`python3 -m qdisplay_core devices`. See [qdisplay_core/README.md](qdisplay_core/README.md).

Tests (standard `unittest`, no headset, no network):

```bash
python3 -m unittest discover -s companion/tests            # the core
python3 companion/app/tests/test_companion_mock.py          # the dashboard and Team link
```

Protocol for the headset video stream: the canonical spec is
[`docs/qdmp-protocol.md`](../docs/qdmp-protocol.md) (the repo's copy of QDMP, synced from the
Monitor tree's `PROTOCOL.md` until Monitor moves to `apps/monitor` in M2; the file lands with
the Monitor commit, so the link may dangle until this branch is rebased). The companion side
of it is described in [qdisplay_core/README.md](qdisplay_core/README.md#video-sender).

The rest of this file is the original scope for the full companion.

## Scope

In, from the start, on **Linux, macOS and Windows**:

- Discover a headset over ADB (USB first, wireless ADB later)
- Show a simple dashboard: model, connection, battery, software
  version, whether QDisplay is installed. Do not display or log serial
  numbers by default
- Install / update / remove the home APK (`adb install -r`,
  `adb uninstall io.github.zombi3slayz.qdisplay`)
- Pull logs and exported settings / theme tokens from the app’s
  external files directory
- Push a settings JSON or theme override
- Start Monitor mode when the Monitor APK is installed (`adb shell am start -n io.github.zombi3slayz.qdisplay.monitor/.LaunchActivity`); if it is missing, report that rather than targeting the non-exported home placeholder
- A documented one-click recovery path that uninstalls QDisplay and
  leaves Horizon OS as it was
- Later: start or embed the wireless desktop stream server

Out:

- Flashing firmware or unlocking a bootloader
- Requiring a specific commercial streaming app (ALVR and similar
  should be optional integrations)
- Hard-coding a single development headset

## Technology (decided: Python, stdlib only)

The original project notes suggested C# / .NET for a long-term desktop
app. We went with Python (standard library only) so Windows and Linux share
one codebase; the dashboard is a local web page, so no GUI toolkit is needed. Configuration in JSON, structured
logs, and no secrets in the repo.

## Suggested layout (when work starts)

```
companion/
  README.md
  windows/     or a shared .NET / Python project
  linux/
```

Please keep install and recovery usable from the command line even when
the GUI is not ready, so testers are never stuck.
