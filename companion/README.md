# QDisplay companion

PC-side tools for QDisplay, for **Linux (primary), macOS and Windows**. The
code is Python 3.9+ with the standard library only.

| Folder | What it is | Status |
|---|---|---|
| [`app/`](app/) | **Desktop companion**: a local web dashboard (127.0.0.1) with device, install, live state and logcat, screen, Team link and always-on session logs | first draft, tested with `--mock` |
| [`teamlink/`](teamlink/) | **Team link**: share a live headset session through one secret GitHub gist, plus a reader for it. The app imports this | working, tested with a real gist |

Quick start: `python3 companion/app/qdisplay_companion.py` (Windows:
`python companion\app\qdisplay_companion.py`). Add `--mock` to try it
without a headset. The app writes everything to `~/QDisplay/sessions/`, which
can be read with plain `cat` (see [app/README.md](app/README.md)).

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
- Start Monitor mode (`adb shell am start -a io.github.zombi3slayz.qdisplay.MONITOR`)
- A documented one-click recovery path that uninstalls QDisplay and
  leaves Horizon OS as it was
- Later: start or embed the wireless desktop stream server

Out:

- Flashing firmware or unlocking a bootloader
- Requiring a specific commercial streaming app (ALVR and similar
  should be optional integrations)
- Hard-coding a single development headset

## Technology (proposal, not locked)

The original project notes suggested C# / .NET for a long-term desktop
app. A well-documented Python prototype is also acceptable if it keeps
Windows and Linux on the same codebase. Configuration in JSON, structured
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
