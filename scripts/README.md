# Scripts

## `build.sh`

Builds the QDisplay home app (`apps/home`) into two sideload APKs:

- `artifacts/qdisplay-<version>-debug.apk` — standard app (test this first)
- `artifacts/qdisplay-<version>-launcher-debug.apk` — same app with a `HOME` intent filter (optional; Horizon OS usually ignores this)

This repository does **not** include an Android SDK, JDK, or a keystore. Contributors and CI fetch those themselves.

### Requirements

| Tool | Version | Notes |
|---|---|---|
| JDK | 17 | Set `JAVA_HOME`, or put `javac` / `keytool` on `PATH` |
| Android SDK platform | `android-32` | `sdkmanager "platforms;android-32"` |
| Android build-tools | 34.0.0 (or another 34.x) | `sdkmanager "build-tools;34.0.0"` |
| Python | 3 | Used to stitch `classes.dex` into the APK and to validate theme JSON |

On Debian/Ubuntu you can install a JDK with `sudo apt install openjdk-17-jdk`. Then install [Android command-line tools](https://developer.android.com/studio#command-line-tools-only), accept licenses, and install the packages above.

```bash
export JAVA_HOME=/usr/lib/jvm/java-17-openjdk-amd64   # or your JDK 17 path
export ANDROID_HOME="$HOME/Android/Sdk"
export ANDROID_SDK_ROOT="$ANDROID_HOME"
yes | sdkmanager --licenses
sdkmanager "platforms;android-32" "build-tools;34.0.0" "platform-tools"
```

### Build

From the repository root:

```bash
./scripts/build.sh
```

Optional environment variables:

- `ANDROID_HOME` / `ANDROID_SDK_ROOT` — SDK location (required)
- `JAVA_HOME` — JDK 17 location
- `BUILD_TOOLS_VERSION` — pin a 34.x build-tools version (default: 34.0.0 if present, else the latest 34.x installed)
- `QD_OUT` — output directory (default: `artifacts/`)
- `QD_VARIANT` — `std`, `launcher`, or `all` (default: `all`)
- `QD_DEBUG_KEYSTORE` — debug keystore path (default: `~/.android/debug.keystore`)
- `QDISPLAY_THEME_TOKENS` — optional `theme_tokens.json` to bundle instead of `apps/home/app/assets/theme_tokens.json`. If unset, `design/theme_tokens.json` is used when that file exists (and is gitignored).

The script will create a standard Android debug keystore if one is missing. That key uses the well-known public debug password and is **not** a release signing key. Do not commit keystores or APKs.

### Install on a headset

Developer Mode must already be on. Then, with the device connected:

```bash
adb install -r artifacts/qdisplay-0.2.0-debug.apk
adb uninstall io.github.zombi3slayz.qdisplay    # full removal at any time
```

You can also drag the APK onto SideQuest. See [docs/checklist-milestones-1-2.md](../docs/checklist-milestones-1-2.md) and [docs/home-app-v0.2.md](../docs/home-app-v0.2.md).

## `validate-catalog.py`

Validates every JSON file in `catalog/examples/` and `catalog/apps/`
against `catalog/store-catalog.schema.json`. Requires the Python
package `jsonschema` (`pip install jsonschema`).

```bash
python3 scripts/validate-catalog.py
```

GitHub Actions runs this on catalog changes.

