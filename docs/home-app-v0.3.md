# QDisplay home app v0.3.0

Package `io.github.zombi3slayz.qdisplay`, signed with the same public Android debug key as earlier versions, so `adb install -r` upgrades in place and keeps settings.
Source lives in `apps/home`. Build with `./scripts/build.sh`. APKs and `.sha256` files are written to `artifacts/` (gitignored):
- `qdisplay-0.3.0-debug.apk`: the **standard app**. Test this one.
- `qdisplay-0.3.0-launcher-debug.apk`: the same app plus the HOME filter (see home-app-v0.2.md for what Quest does with it).

## What's new
1. **First-run tutorial and walkthrough.** It starts the first time Home opens after install or upgrade, and has a **Skip** button. Replay it any time from **Settings › Help › Replay the tutorial**.
   - 16 coach-mark steps that highlight the real UI: home bar, quick tiles, **Monitor mode (marked COMING SOON)**, filters/sort, favorites, app grid, a short input practice step (select three squares), the Settings button, Settings sections, Themes, Controllers, Help, the Input test screen, and the Monitor screen.
   - Every step works with hand pinch, Touch controllers, mouse, gamepad (A = Next, B = Back, D-pad or stick moves the highlight), keyboard (Enter = Next, Esc = Back, arrows or Tab), and a remote D-pad. The Next button is focused by default, and the hint line shows which input to use.
   - It detects the input in use and shows the matching hint, with an "Input detected" line. Gamepads and keyboards are reliable. Hand tracking and Touch controllers arrive as pointer events and are told apart only by device name. If Quest doesn't name them, it shows "Hand or controller pointer" with both hints. The Input test log prints the device name, so a tester's report will settle this.
   - It follows the theme (dark, light, midnight, high contrast) from the theme tokens. If `design/theme_tokens.json` exists at build time (or `QDISPLAY_THEME_TOKENS` is set), it is bundled automatically.
   - **All text is in `app/res/values/strings.xml`** (`tut_<id>_title` and `tut_<id>_body`, plus hints and buttons). Step order and targets are in `Tutorial.java` (`STEPS`).
   - While it is up, shortcut keys (F1, F2 and so on) are disabled so nobody gets thrown out of the tour. Back/B goes one step back, and Skip is always visible.
2. **Team link hooks** (contract v1; the PC relay is built separately).
   - Settings › Developer options › **Share session with team (Team link)** (the section is hidden until you unlock it; see below): Off by default. Turning it on shows a confirmation that lists what is and isn't shared. While it's on, a green **● Team link** badge shows in the home bar.
   - While on, `/sdcard/Android/data/io.github.zombi3slayz.qdisplay/files/teamlink/status.json` is rewritten about every 2 s. It holds:
     - `schema` 1, `ts` (ISO-8601 UTC), `app_version`
     - `device` (model, `os_build`, battery percent, charging, Wi-Fi state)
     - `screen`, `focused_element`, `theme`
     - `input` (`active_source`, `connected_gamepads`)
     - `last_inputs` (up to 50), `settings`, `errors` (last 20)
   - `events.log` is appended to while on and trimmed to about 1 MB.
   - `crash.txt` is written by an uncaught-exception handler. That one always runs, even with the toggle off, and holds only the stack trace, version, device model and the current screen.
   - Broadcasts (all with `-p io.github.zombi3slayz.qdisplay`):
     ```
     adb shell am broadcast -a io.github.zombi3slayz.qdisplay.TEAMLINK_SNAPSHOT -p io.github.zombi3slayz.qdisplay   # writes status.json once, works with the toggle off, never starts continuous logging
     adb shell am broadcast -a io.github.zombi3slayz.qdisplay.TEAMLINK_ON       -p io.github.zombi3slayz.qdisplay   # same as the toggle, badge shows
     adb shell am broadcast -a io.github.zombi3slayz.qdisplay.TEAMLINK_OFF      -p io.github.zombi3slayz.qdisplay
     ```
   - The app never uses the network for this, and takes no screenshots, camera or passthrough data. The PC pulls files with `adb pull` and screenshots with `adb exec-out screencap -p`.
   - What is deliberately left out:
     - Letters, digits and symbols from a keyboard are logged as `CHAR_KEY(redacted)`, so typed text can't leak.
     - App tiles are reported as `app_tile:vr` or `app_tile:2d`, never with the app's name.
     - Launch events, package names, favorites, hidden apps and custom-app settings are kept out. Only counts of favorites and hidden apps are shared.
     - There is no serial number or account info.
     - Local-only log lines (Settings › Developer options › View log, after unlock) still keep package names for a developer's own use.
   - Notes for the relay worker:
     - `active_source` is `hand`, `controller`, `gamepad`, `keyboard` or `unknown`. A mouse or an unidentifiable pointer is reported as `unknown`. Extra fields `active_device_name` and `active_source_detail` give more.
     - `last_inputs[].source` can also be `mouse` or `pointer`.
     - `team_link_on` is an extra boolean in `status.json`.
     - The receiver is exported (needed for `adb shell`), so any app on the headset could send these three broadcasts. Files stay in the app's own storage, so the exposure is small.
     - Reset to defaults and Developer options › Import do not turn Team link on. Reset turns Team link off and re-locks the Developer options menu.
3. **Developer options are hidden** from the normal Settings list, so the main app stays uncluttered.
   - Settings › **Device details** (renamed from About & Recovery) shows version, **Build number**, device model, system build, variant, package and recovery/uninstall.
   - Unlock: select the **Build number** row **7 times quickly** (pinch, controller trigger, gamepad A, or keyboard Enter). Toasts count down, for example "3 more to unlock developer options", then "Developer options unlocked".
   - Or **press and hold** that row for about **3 seconds** (aimed at hand tracking).
   - Once unlocked, a **Developer options** section appears in Settings. It holds Team link, verbose logging, the log viewer, settings export/import, detailed device info, **Reset all settings**, and **Hide developer options** (re-locks the menu; Team link stays as it is).
   - The unlock is persisted. **Reset all settings** re-locks the menu and turns Team link off.
   - The Team link badge still shows whenever Team link is on, even if the menu is hidden.
   - ADB broadcasts (`TEAMLINK_SNAPSHOT` / `ON` / `OFF`) keep working regardless of the unlock state, so the companion tool can still toggle Team link.
   - The tutorial and Help do not mention developer options.
4. Smaller changes: a new Settings › **Help** section with tips, and `javac -encoding UTF-8` in build.sh.

## Placeholder and limits
- Monitor mode is still a preview (marked "coming soon" in the tour). The Monitor module (streaming and capture) is still pending.
- Hand versus controller detection depends on Quest's device names (see above).
- Team link has no encryption, authentication, push or network transport. It is a local-file contract only.
- Settings that were placeholders in v0.2 (size, distance, curvature, mouse speed and so on) are unchanged.
- The screenshot-based UI check was **not done**: the box has no emulator and Robolectric can't render pixels here. The behavior was checked with Robolectric (see the next section). The visual look of the coach marks on the Quest panel is untested.

## How it was verified
- `build.sh` builds both APKs. `apksigner verify` passes and the signer is the same debug cert (SHA-256 `76b8d929…aa0a`) as v0.1/v0.2. `aapt2 dump badging` shows package `io.github.zombi3slayz.qdisplay`, versionCode 3, versionName 0.3.0 (and `0.3.0-launcher`), minSdk 29 and targetSdk 32.
- Manifest check: the standard APK has no HOME category; the launcher variant has HOME + DEFAULT. Both declare `.QApp`, the exported `.TeamLinkReceiver` with the 3 actions, and the MONITOR hook.
- Android lint (command-line, standalone): 0 errors, 2 expected warnings (the exported Team link receiver, and `allowBackup`). I turned off two checks as false positives: UnusedResources, because strings are looked up by name, and Play's target-API rule, because this app is sideloaded.
- 13 Robolectric tests, all passing (they were run headlessly against the built classes; they are not in this repository yet):
  - The full 16-step tutorial walk across Home → Settings → Input test → Monitor → Home. Every target resolves, and the strings resolve (no missing resource).
  - Back and Skip.
  - Gamepad A/B, keyboard Enter/Esc and D-pad centre drive the tutorial. F-keys don't navigate away.
  - The Team link contract: `status.json` fields; snapshot broadcast with the toggle off doesn't start logging; ON/OFF broadcasts; `events.log`; `crash.txt`; the home-bar badge.
  - Normal Settings sections render, including Device details, with Developer options hidden until unlock.
  - Unlock flow: 7 clicks, keyboard Enter, gamepad A, D-pad centre, and a 3-second hold; Hide developer options re-locks; Reset re-locks and turns Team link off; the badge and ADB broadcasts still work while the menu is hidden; the tutorial text never mentions developer options.

## Test steps for the tester (a development headset)
**Update:** with the headset connected and USB debugging allowed:
```
adb install -r qdisplay-0.3.0-debug.apk
```
or install the same APK with SideQuest (same signing key, so it upgrades and keeps settings). Or run `adb uninstall io.github.zombi3slayz.qdisplay` first for a clean first-run.

**Tutorial**
1. Open QDisplay (Library › Unknown Sources). The tutorial should start by itself. If you upgraded and it doesn't, use Settings › Help › Replay.
2. Go through all 16 steps with Next using each of: hand pinch, Touch controller trigger, Bluetooth gamepad (A next, B back), keyboard (Enter, Esc).
3. Check each step highlights the right thing, the card text is readable (also try Settings › Display › Theme = Light), and the input hint matches what you're using.
4. In the practice step, select all three squares and confirm "Nice!" appears.
5. Press Skip on a second run (Settings › Help › Replay, then Skip) and confirm Home looks normal.
6. Report which input names show under "Input detected" for hand tracking and controllers. Run the Input test (tile on Home) and send the device name lines.

**Developer options unlock**
1. Open Settings. Confirm there is a **Device details** section and **no** Developer options section.
2. In Device details, select **Build number** 7 times quickly with each of: hand pinch, Touch trigger, gamepad A, keyboard Enter. You should see countdown toasts ("6 more…", …, "1 more…") and then "Developer options unlocked". Developer options should appear in the left list.
3. Hide the menu (Developer options › Hide developer options), then press and hold Build number for about 3 seconds. It should unlock again.
4. Optional: leave the menu hidden, reboot or force-stop the app, and confirm it stayed unlocked or locked as you left it (the state is saved).

**Team link** (after unlocking Developer options)
1. Settings › Developer options › toggle Team link. Read the confirmation, choose Turn on, and confirm the green ● Team link badge appears in the home bar.
2. From the PC: `adb pull /sdcard/Android/data/io.github.zombi3slayz.qdisplay/files/teamlink/status.json` and `adb pull /sdcard/Android/data/io.github.zombi3slayz.qdisplay/files/teamlink/events.log`. Check the file updates every couple of seconds, `screen` and `focused_element` follow what you do, and `last_inputs` shows your inputs.
3. Hide developer options (or use Hide developer options). Confirm the badge **stays** while Team link is on.
4. Toggle Team link off in-app, then run `adb shell am broadcast -a io.github.zombi3slayz.qdisplay.TEAMLINK_SNAPSHOT -p io.github.zombi3slayz.qdisplay` and pull `status.json` again. It should be fresh, with `team_link_on: false` and no badge. Do this with the menu hidden as well, to confirm broadcasts still work.
5. With the menu still hidden, run `adb shell am broadcast -a io.github.zombi3slayz.qdisplay.TEAMLINK_ON -p io.github.zombi3slayz.qdisplay`. The badge should appear. Run it again with `TEAMLINK_OFF` and the badge should go.
6. Unlock again, turn Team link on, then Developer options › Reset all settings. Confirm Team link is off, the badge is gone, and Developer options has disappeared from the list.
7. Send the pulled `status.json` back, and a note on anything odd (badge missing, file not updating, text hard to read, unlock not registering from a particular input).
