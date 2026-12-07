# Home app (`io.github.zombi3slayz.qdisplay`)

This is the QDisplay launcher: the home screen, settings, input test, and
the entry hook for Monitor mode. Version **0.2.0**.

Build it from the repository root with `./scripts/build.sh`. Details are in
[../../scripts/README.md](../../scripts/README.md) and
[../../docs/home-app-v0.2.md](../../docs/home-app-v0.2.md).

## Layout

```
app/AndroidManifest.xml
app/assets/theme_tokens.json   # dark / light / midnight / contrast + accents
app/res/drawable/              # launcher icon
app/src/io/github/zombi3slayz/qdisplay/
  HomeActivity.java            # home screen
  SettingsActivity.java        # settings
  InputTestActivity.java       # raw input / controller test
  MonitorActivity.java         # monitor-mode hook (preview only)
  BaseActivity.java            # theme, remapping, gamepad focus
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
