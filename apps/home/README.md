# Home app (`io.github.zombi3slayz.qdisplay`)

This is the QDisplay launcher: the home screen, settings, input test, and
the entry hook for Monitor mode. Version **0.3.0**.

Build it from the repository root with `./scripts/build.sh`. Details are in
[../../scripts/README.md](../../scripts/README.md) and
[../../docs/home-app-v0.3.md](../../docs/home-app-v0.3.md) (and v0.2).

## Layout

```
app/AndroidManifest.xml
app/assets/theme_tokens.json   # dark / light / midnight / contrast + accents
app/res/drawable/              # launcher icon
app/res/values/strings.xml     # tutorial + Team link text (edit here)
app/src/io/github/zombi3slayz/qdisplay/
  HomeActivity.java            # home screen
  SettingsActivity.java        # settings
  InputTestActivity.java       # raw input / controller test
  MonitorActivity.java         # monitor-mode hook (preview only)
  BaseActivity.java            # theme, remapping, gamepad focus
  Tutorial.java, CoachOverlay.java   # first-run walkthrough (steps + overlay)
  TeamLink.java, TeamLinkReceiver.java, QApp.java, InputInfo.java   # Team link hooks
  Prefs.java, KeyMap.java, AppRepo.java, Shortcuts.java, Ui.java, L.java
```

The manifest contains a `<!--HOME_FILTER-->` placeholder. The build script
leaves it empty for the standard APK and expands it to a `MAIN` / `HOME` /
`DEFAULT` filter for the launcher variant.

## Monitor-mode hook

Other modules should not fork this app to add streaming. Launch monitor
mode with:

```bash
adb shell am start -a io.github.zombi3slayz.qdisplay.MONITOR
```

See [../../docs/architecture.md](../../docs/architecture.md) for the
settings keys and the two integration options (code in this package, or a
separate APK that handles the same action).

## Recovery

```bash
adb uninstall io.github.zombi3slayz.qdisplay
```

## Developer options

The everyday Settings list does not include developer tools. Open
Settings › **Device details** and select **Build number** seven times
quickly (pinch, trigger, gamepad A, or Enter), or press and hold that row
for about three seconds. That reveals **Developer options**, including
Team link. See [../../docs/DEVELOPER_OPTIONS.md](../../docs/DEVELOPER_OPTIONS.md).
