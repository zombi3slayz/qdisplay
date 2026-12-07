# QDisplay home app v0.2.0

Package `io.github.zombi3slayz.qdisplay`. It is a native Android app with no
frameworks, about 110 KB. Source lives in `apps/home`. Build with
`./scripts/build.sh` (see [../scripts/README.md](../scripts/README.md)).

APKs (and `.sha256` files) are written to `artifacts/` (gitignored):

- `qdisplay-0.2.0-debug.apk` — the **standard app**, with no HOME
  filter. **Test this one.**
- `qdisplay-0.2.0-launcher-debug.apk` — the **launcher candidate**. It
  is identical except for an extra `MAIN + HOME + DEFAULT` filter on
  the Home screen. Use it only on a development headset, and only after
  the standard app passes.

Both builds share the package name. `adb install -r` upgrades in place,
and `adb uninstall io.github.zombi3slayz.qdisplay` removes either build. Only one of
the two can be installed at a time. Updates require the same signing
key; debug builds use the public Android debug keystore.

This version has been built and the APKs have been signature-checked in
a development environment. **On-device testing is still needed.**

## Features: working vs placeholder

**Working**

- Home screen: clock and date (12/24 h, optional seconds), battery %
  with a charging indicator, Wi-Fi state, and Bluetooth on/off. After
  the Bluetooth permission is granted, it can also show a paired-device
  count.
- App grid of all launchable 2D and VR apps, with icons, names, and
  VR/2D badges. Filter tabs: All / VR / 2D. Sort: A-Z, Z-A, recent,
  most used, VR first, 2D first. Selecting an app launches it. The grid
  refreshes when apps are installed or removed.
- Favorites row: pin, unpin, and reorder. App options (long-press,
  Menu, Start, or X) also cover hide, set as auto-launch, App info, and
  Uninstall.
- Quick tiles:
  - **Monitor mode** (the first, larger tile).
  - PC streaming: launches ALVR or Virtual Desktop if installed, or a
    custom app.
  - HDMI Link.
  - Bluetooth, Wi-Fi, and system Settings: these call standard Android
    settings screens, which Quest may not support. If one is not
    available, the app falls back to a message.
  - Input test.
- Settings, saved in SharedPreferences, with 9 sections: Display,
  Monitor, Input, Controllers, Home layout, Startup, Connections,
  Developer, About & Recovery.
  - Theme: Follow system / Dark / Light / Midnight / High contrast.
    Also accent color, UI scale, focus style, and focus zoom.
  - Grid columns, icon size, labels, which rows show, system apps,
    wallpaper presets, hidden-apps picker.
  - Startup: default mode (Home / Monitor / last used). Optional
    auto-launch of a chosen app, with a cancel countdown, never twice
    within 60 s.
  - Preferred streaming and capture apps, plus custom app pickers.
    Shows the headset IP for ADB over Wi-Fi (do not publish that IP).
  - Developer: device info (serial is intentionally not shown), log
    viewer (also written to
    `/sdcard/Android/data/io.github.zombi3slayz.qdisplay/files/logs/qdisplay.log`),
    export/import of settings JSON
    (`.../files/qdisplay-settings.json`), and reset to defaults.
  - About & Recovery: uninstall command, how to restore stock Home,
    and an Uninstall button.
- Input. None of these is required:
  - Keyboard: arrows/Tab, Enter, Esc = back, Menu = options, F1
    settings, F2 Monitor, F3 streaming, F12 input test.
  - D-pad or remote.
  - Mouse: click, long-press = options.
  - Hand tracking (pinch) and Touch controllers (ray + trigger) work
    natively on 2D panels. Tiles are large enough to target.
  - Bluetooth Xbox/PS5 gamepads: A/✕ select, B/○ back, X/□ options,
    Y/△ settings, Start/Options menu, L1/R1 change tabs, View/Create
    opens Monitor, Xbox/PS button goes Home. D-pad, hat, and left
    stick move focus, with a configurable dead zone and repeat rate.
- Key remapping table: tap or ←/→ to change an action, “+ Add mapping”
  captures any key, reset to defaults, master on/off.
- Controllers section: detected input devices (name, type,
  vendor:product), gamepad mapping, controller test.
- Input test screen: raw key codes, scan codes, device names, live
  gamepad button grid, stick/trigger/hat axes, mouse and click events.
  Remapping is bypassed there. Exit with Back/B twice or by clicking
  Close.
- Visible focus highlight everywhere (border, glow, zoom) plus a hover
  highlight for the mouse.
- Theme tokens come from `apps/home/app/assets/theme_tokens.json`.
  - `./scripts/build.sh` will bundle `design/theme_tokens.json` or a
    path in `QDISPLAY_THEME_TOKENS` when present.
  - On the headset, pushing
    `/sdcard/Android/data/io.github.zombi3slayz.qdisplay/files/theme_tokens.json`
    and choosing Settings › Display › Reload applies new tokens
    without a rebuild.

**Partial / placeholder (clearly labeled in Settings)**

- Monitor mode screen: a preview frame sized from the settings, plus
  buttons for PC wireless and wired HDMI (both launch the real apps).
  **There is no built-in streaming or capture yet.** The Monitor
  module will fill this in.
- Settings that are saved but not applied yet: virtual screen size,
  distance and curvature, Monitor source, preferred display source,
  PC companion link. Mouse pointer speed cannot be applied because
  apps cannot change it.
- Brightness only affects this app’s window, and Quest may ignore it.
- Bluetooth status uses a system setting. The paired-device count
  appears only after the Bluetooth permission is allowed (Settings ›
  Connections).
- Physical headset buttons: the volume keys show up in Input test and
  can be remapped. The power and Meta/Oculus buttons are reserved by
  the system.

## Launcher variant: what happens on Quest

- Horizon OS keeps its own shell (VRShell) as Home. Developers report
  that on a Quest 2, a sideloaded app with a HOME filter is **not
  offered as a home app**: `cmd package resolve-activity ... HOME`
  returns “No activity found” and `cmd package set-home-activity`
  fails. ([Stack Overflow](https://stackoverflow.com/questions/79471782/meta-quest-2-custom-launcher-not-recognized-as-default-home-app-android-2d-app))
- So the expected result is that **nothing changes**: Quest Home
  stays, and QDisplay just opens as an app. That is still useful to
  confirm, and it is why this variant exists.
- If Quest *does* accept it, a HOME chooser could appear, or QDisplay
  could open when Home is pressed. On QDisplay-as-Home, Back stays on
  Home, and Settings › About & Recovery has the restore steps.
- Removal, which always works while ADB works:
  `adb uninstall io.github.zombi3slayz.qdisplay`, then reboot. If a chooser
  appears, pick the Meta/Oculus entry. The app never disables or
  modifies Meta’s packages.
- Real launcher replacement would need deeper OS access. That is a
  later decision under the project safety rules, and only on a
  development headset you are prepared to recover.

## Monitor hook

`adb shell am start -a io.github.zombi3slayz.qdisplay.MONITOR` opens Monitor mode.
The activity is exported, and its settings keys are `monitor.source`,
`display.screen_size`, `display.distance`, and `display.curvature`.
See [architecture.md](architecture.md).

## On-device test steps

Developer Mode must already be on. Using **SideQuest** or `adb` on a
development headset:

1. Plug the headset into the PC. In SideQuest the connection dot
   should be **green**. Accept “Allow USB debugging” if asked.
2. Install `qdisplay-0.2.0-debug.apk` (drag and drop, or
   `adb install -r qdisplay-0.2.0-debug.apk`).
3. In the headset, go to Library › filter **Unknown Sources** ›
   **QDisplay**. (Or run
   `adb shell am start -n io.github.zombi3slayz.qdisplay/.HomeActivity`.)
4. Check each of these:
   - a. Home shows clock, battery, Wi-Fi and Bluetooth, the tiles,
     and your apps with icons. Do VR games and 2D apps both appear
     with the right badge?
   - b. Open one VR app and one 2D app from the grid.
   - c. Favorites: long-press an app (pinch-hold or trigger-hold),
     Add to favorites, move it, then hide another app and unhide it
     in Settings › Home layout.
   - d. Navigation: try **hand tracking**, **Touch controllers**, and,
     if you have them, a **Bluetooth keyboard**, **mouse**, and
     **Xbox or PS5 pad** (pair in Quest Settings › Devices ›
     Bluetooth). Is the focus highlight always visible?
   - e. Settings: switch Theme Dark ↔ Light, change accent, UI scale
     and grid columns, and change a key mapping. Close the app fully
     and reopen it. Did the settings stick?
   - f. Controllers › controller test: press every gamepad button and
     move the sticks, and press the headset **volume** buttons. Note
     what appears.
   - g. Tiles: Monitor mode, PC streaming (ALVR/VD if installed),
     HDMI Link, Bluetooth/Wi-Fi/Quest settings. Which ones open
     something and which show a message?
   - h. Developer › Export settings, then on the PC run
     `adb pull /sdcard/Android/data/io.github.zombi3slayz.qdisplay/files/qdisplay-settings.json`
     (the file should not contain a serial).
5. **Optional, only after steps 1–4 pass**, the launcher variant:
   - Install `qdisplay-0.2.0-launcher-debug.apk` the same way (it
     replaces the standard build).
   - Press the Meta button and go Home. Does anything change?
   - Run
     `adb shell cmd package resolve-activity --brief -a android.intent.action.MAIN -c android.intent.category.HOME`
     and include the output in your report (no serial).
   - Then reinstall the standard APK.
6. Uninstall at any time: SideQuest › Manage installed apps ›
   QDisplay, or `adb uninstall io.github.zombi3slayz.qdisplay`.

Please file results with the **Device test report** issue template.
Do not include serial numbers or account identifiers.

If anything crashed:

```bash
adb logcat -d -s QDisplay AndroidRuntime > qdisplay-logcat.txt
adb pull /sdcard/Android/data/io.github.zombi3slayz.qdisplay/files/logs/qdisplay.log
```

Strip identifiers from the logs before you attach them.
