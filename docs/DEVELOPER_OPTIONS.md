# Developer options

QDisplay keeps the everyday Settings list uncluttered. Team link, logs, settings
export/import, and other developer tools live in a **Developer options** section
that is hidden until you unlock it.

This is documented here so contributors and testers can find it. The in-app
tutorial and Help screens do not mention it.

## How to unlock

1. Open QDisplay › Settings › **Device details**.
2. Select the **Build number** row **seven times quickly**.

   Any of these counts as a select: a hand pinch, a Meta Touch trigger, gamepad
   **A**, or keyboard **Enter**. A toast counts down, for example "3 more to
   unlock developer options". After the seventh select you will see
   "Developer options unlocked", and **Developer options** appears in the
   Settings list.

3. Alternatively, **press and hold** the Build number row for about **three
   seconds**. That path is aimed at hand tracking.

The unlock is saved on the headset, so it stays across restarts.

## What's in the section

- **Share session with team (Team link)** — off by default. See
  [home-app-v0.3.md](home-app-v0.3.md) for the file contract and ADB commands.
- Verbose logging, the in-app log viewer, settings export/import, detailed
  device info, and **Reset all settings to defaults**.
- **Hide developer options** — removes the section from Settings again. This
  does not turn Team link off.

## While the menu is hidden

- If Team link is on, the green **● Team link** badge still shows in the home
  bar.
- ADB broadcasts still work, so a PC companion can toggle or snapshot Team
  link without unlocking the menu:

  ```
  adb shell am broadcast -a io.github.zombi3slayz.qdisplay.TEAMLINK_SNAPSHOT -p io.github.zombi3slayz.qdisplay
  adb shell am broadcast -a io.github.zombi3slayz.qdisplay.TEAMLINK_ON       -p io.github.zombi3slayz.qdisplay
  adb shell am broadcast -a io.github.zombi3slayz.qdisplay.TEAMLINK_OFF      -p io.github.zombi3slayz.qdisplay
  ```

## Reset

**Reset all settings to defaults** (in Developer options) restores default
settings, turns Team link off, and hides Developer options again.

## Recovery

Uninstall and stock-Home recovery steps are in Settings › Device details, and
do not require unlocking developer options.
