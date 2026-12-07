# First-run checklist — hardware inventory and Developer Mode

Rule: if you keep a **stock reference headset**, leave it stock. Do not
enable Developer Mode on it, do not sideload, and ideally do not update
it. Only read-only checks belong there.

**Do not post serial numbers, account identifiers, or IP addresses** in
issues, pull requests, or public chat. Record those privately if you
need them for your own notes.

Sideloading requires Developer Mode. Meta says that mode is intended
for development tasks, and that other uses may affect your account
(limitations, suspension, or termination). See the README safety notes.

## Milestone 1 — Hardware inventory (both headsets, no PC needed)

For each headset you will use (for example a development unit and a
stock reference unit):

1. Label them clearly (tape or a sticker such as “DEV” / “REF”).
2. Headset: Settings → System → Software Update — note the **version
   number** and **runtime / build** (also in Settings → About). Do not
   tap “update” if you are trying to keep a baseline.
3. Settings → About: note the model and storage size (64 / 128 / 256 GB).
   You may record the serial privately; never publish it.
4. Note whether an update-pending banner is showing, and whether
   auto-update is on. Turn auto-update off on a reference unit if you
   can.
5. Note battery health and anything physically wrong (display, lenses,
   speakers, charging, tracking).
6. Controllers: present and working? (Not required for QDisplay.)
7. Keep account details private. Do not share passwords or account IDs.

A useful private table: Headset | Software version | Build | Storage |
Condition. Firmware version and model are enough for a public
[device test report](../.github/ISSUE_TEMPLATE/device-test.yml).

## Shortcut: SideQuest already set up (development headset only)

If you already have a Meta developer account and SideQuest already
connects to the development headset, Developer Mode is on and you can
skip most of Milestone 2.

1. Plug the development headset into the PC with a data cable and open
   SideQuest. The dot at the top left should be **green**. If it is not,
   put the headset on and accept “Allow USB debugging → Always allow”.
2. Make sure SideQuest is talking to the **development** unit, never a
   headset you are keeping stock.
3. Install the test app: drag `qdisplay-0.2.0-debug.apk` onto the
   SideQuest window (or use “Install APK file from folder”). Then follow
   [home-app-v0.2.md](home-app-v0.2.md).
4. SideQuest ships its own `adb`, often under
   `%APPDATA%\SideQuest\platform-tools` on Windows. You can use that
   copy or official [Platform Tools](https://developer.android.com/tools/releases/platform-tools).
5. Uninstall anytime: in SideQuest, remove `io.github.zombi3slayz.qdisplay` from
   installed apps, or run `adb uninstall io.github.zombi3slayz.qdisplay`.

## Milestone 2 — Developer Mode + ADB (development headset only)

Do **not** do this on a headset you are keeping as a stock baseline.

1. On a phone: install the **Meta Horizon** app, sign in, and pair the
   development headset.
2. Go to https://developers.meta.com/horizon/manage/ — create or join a
   developer organization and verify the account if you have not
   already (a phone or payment method may be requested; 18+).
3. In the phone app: Menu → Devices → pick the headset → Headset
   Settings → Developer Mode → ON. Reboot the headset.
4. On the PC: install **Android SDK Platform Tools**
   (https://developer.android.com/tools/releases/platform-tools).
5. On Windows, also install **Oculus ADB Drivers**
   (https://developers.meta.com/horizon/downloads/package/oculus-adb-drivers/).
6. Use a USB-C **data** cable. Plug the headset in, put it on, and
   accept **“Allow USB debugging” → Always allow from this computer**.
   (If there is no prompt: Quick Settings → Settings → Developer → turn
   on MTP Notification, then replug.)
7. Confirm the device is authorized:

   ```bash
   adb devices
   ```

   You should see a device in the `device` state, not `unauthorized` or
   `offline`. If needed, replug and re-accept the prompt, or run
   `adb kill-server` and `adb start-server`.
8. Optional read-only checks (keep the output private if it includes a
   serial):

   ```bash
   adb shell getprop ro.product.model
   adb shell getprop ro.build.version.release
   adb shell getprop ro.build.version.sdk
   adb shell getprop ro.build.display.id
   adb shell df -h
   ```

   Prefer `ro.build.display.id` over `ro.build.fingerprint` in anything
   you might later share; fingerprints can be more identifying.

## After Milestone 2 — install the home app

Build or download `qdisplay-0.2.0-debug.apk` (from `./scripts/build.sh`
or from the GitHub Actions artifact once the repo is published):

```bash
adb install -r qdisplay-0.2.0-debug.apk
```

Launch it from the headset Library → **Unknown Sources** → **QDisplay**,
or:

```bash
adb shell am start -n io.github.zombi3slayz.qdisplay/.HomeActivity
```

Full uninstall:

```bash
adb uninstall io.github.zombi3slayz.qdisplay
```

What to try, and what to report, is in
[home-app-v0.2.md](home-app-v0.2.md). Please use the **Device test
report** issue template and leave serials out.
