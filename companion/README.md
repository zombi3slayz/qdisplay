# QDisplay companion (placeholder)

**Status:** stub. The Windows and Linux companion is not implemented in
this repository yet.

The companion is the PC-side management tool: it should make install,
update, troubleshooting, and recovery easier than raw `adb`, and later
it should host or launch the desktop stream for Monitor mode.

A separate implementation may appear in a sibling project first. When
it is ready, it should be merged into this directory so there is one
public tree.

## Scope

In, from the start, on **Windows and Linux**:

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
