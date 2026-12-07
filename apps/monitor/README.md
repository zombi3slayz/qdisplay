# Monitor module (placeholder)

**Status:** stub. This directory is the intended home for the virtual-monitor
client. It is not implemented in this repository yet.

QDisplay’s main product goal is to make the headset act like a monitor:
a single adjustable virtual screen showing a PC desktop (wireless first)
or an external HDMI source (wired, as far as Horizon OS allows).

Work on this module may also land from a sibling project later. When that
code is ready, it should be merged here rather than living in a second
public tree.

## Scope

In:

- A streaming client for a wireless PC desktop (prefer reusing
  [ALVR](https://alvr.app/) or a similar open stack before inventing a
  protocol)
- Rendering that desktop on a virtual surface whose size, distance, and
  curvature come from the home app’s saved settings
- Reconnect, aspect ratio, optional passthrough background, and basic
  stream stats
- A wired path: today that almost certainly means handing off to Meta’s
  **HDMI Link** app, because current Horizon OS builds block third-party
  UVC capture. Keep checking for a supported API; do not require a
  system mod
- Being launchable from the home app with no controller required

Out:

- Firmware or driver changes to force HDMI / DisplayPort input
- Replacing Meta Home
- Assuming the companion app exists (it should be a host for the stream
  later, but the headset client must have a documented manual path)

## Contract with the home app

The home app already exports an entry point:

```bash
adb shell am start -a io.github.zombi3slayz.qdisplay.MONITOR
```

`MonitorActivity` in `apps/home` is a preview stub. Integration options:

1. Ship code in the `io.github.zombi3slayz.qdisplay` package and replace the body of
   `MonitorActivity`, or
2. Ship a separate APK that handles the same intent action, and point the
   home tile at it.

Settings to honor (SharedPreferences file `qdisplay`, or a settings JSON
export once a ContentProvider exists):

- `monitor.source` — `PC wireless` / `Wired HDMI` / `Ask each time`
- `display.screen_size`, `display.distance`, `display.curvature`
- `conn.display_pref`, `conn.stream`, `conn.capture`

Optional intent extras (proposed): `source=wireless|wired`, `stream_pkg`.

Full notes: [../../docs/architecture.md](../../docs/architecture.md).

## Suggested layout (when work starts)

```
apps/monitor/
  README.md          (this file)
  app/               or a library consumed by apps/home
  docs/              latency tests, capture-card notes (no serials)
```

Please open an issue before choosing option 1 vs 2, so the home-app hook
and this module stay in sync.


## Current hook (home app)

The receiver is still built from the sibling `/workspace/quest-monitor` tree
(package `io.github.zombi3slayz.qdisplay.monitor`). When that APK is
installed, the home tile launches it explicitly and passes screen settings
as extras (see [../../docs/architecture.md](../../docs/architecture.md) and
[../../docs/qdmp-protocol.md](../../docs/qdmp-protocol.md) §11). The
placeholder `MonitorActivity` no longer exports an implicit MONITOR filter.
Wired means the USB stream (`adb reverse`); HDMI Link is an optional hand-off.
