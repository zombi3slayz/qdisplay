#!/usr/bin/env bash
# Build QDisplay home APKs (standard + launcher variant) from this monorepo.
#
# Requirements (install these yourself; this repo does not ship a toolchain):
#   - JDK 17 (JAVA_HOME must point at it, or `java`/`javac`/`keytool` must be on PATH)
#   - Android SDK with:
#       platforms;android-32
#       build-tools;34.0.0  (or another 34.x, via BUILD_TOOLS_VERSION)
#   - ANDROID_HOME or ANDROID_SDK_ROOT pointing at the SDK root
#   - Python 3 (used to merge classes.dex into the APK and validate theme JSON)
#
# Optional environment:
#   QD_DEBUG_KEYSTORE   path to a debug keystore (default: ~/.android/debug.keystore)
#   QDISPLAY_THEME_TOKENS  optional theme_tokens.json to bundle instead of the app default
#   QD_VARIANT          std | launcher | all  (default: all)
#   QD_OUT              output directory (default: <repo>/artifacts)
#
# The debug keystore uses the public Android debug credentials (alias
# androiddebugkey, password "android"). It is for sideload testing only,
# never for a Play/Horizon Store release.
set -euo pipefail

ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
APP="$ROOT/apps/home/app"
V="$(python3 -c '
import re, sys
text = open(sys.argv[1], encoding="utf-8").read()
m = re.search(r"VERSION\s*=\s*\"([^\"]+)\"", text)
if not m:
    raise SystemExit("could not read BuildInfo.VERSION")
print(m.group(1))
' "$APP/src/io/github/zombi3slayz/qdisplay/BuildInfo.java")"

die() { echo "error: $*" >&2; exit 1; }

# --- Java ---
if [[ -n "${JAVA_HOME:-}" && -x "$JAVA_HOME/bin/javac" ]]; then
  export PATH="$JAVA_HOME/bin:$PATH"
elif command -v javac >/dev/null 2>&1; then
  :
else
  die "JDK 17 is required. Install a JDK and set JAVA_HOME, or put javac on PATH."
fi
JAVA_VER="$(javac -version 2>&1 | awk '{print $2}')"
echo "javac $JAVA_VER"

# --- Android SDK ---
SDK="${ANDROID_HOME:-${ANDROID_SDK_ROOT:-}}"
[[ -n "$SDK" && -d "$SDK" ]] || die "Set ANDROID_HOME or ANDROID_SDK_ROOT to your Android SDK (needs platforms/android-32 and build-tools 34.x)."

BT_VER="${BUILD_TOOLS_VERSION:-}"
if [[ -z "$BT_VER" ]]; then
  if [[ -d "$SDK/build-tools/34.0.0" ]]; then
    BT_VER=34.0.0
  else
    BT_VER="$(ls -1 "$SDK/build-tools" 2>/dev/null | grep -E '^34\.' | sort -V | tail -n1 || true)"
  fi
fi
[[ -n "$BT_VER" ]] || die "Android build-tools 34.x not found under $SDK/build-tools. Install with: sdkmanager \"build-tools;34.0.0\""
BT="$SDK/build-tools/$BT_VER"
[[ -x "$BT/aapt2" && -x "$BT/d8" && -x "$BT/zipalign" && -x "$BT/apksigner" ]] \
  || die "build-tools $BT_VER is missing aapt2/d8/zipalign/apksigner"

PL="$SDK/platforms/android-32/android.jar"
[[ -f "$PL" ]] || die "Missing $PL. Install with: sdkmanager \"platforms;android-32\""

echo "SDK $SDK"
echo "build-tools $BT_VER"
echo "platform android-32"

OUT="${QD_OUT:-$ROOT/artifacts}"
W="$OUT/work-apk"
mkdir -p "$OUT"
rm -rf "$W"
mkdir -p "$W/classes" "$W/gen" "$W/res" "$W/assets"

# Design tokens: bundled default, optional override for design iteration.
cp -a "$APP/assets/." "$W/assets/"
OVERRIDE="${QDISPLAY_THEME_TOKENS:-}"
if [[ -z "$OVERRIDE" && -f "$ROOT/design/theme_tokens.json" ]]; then
  OVERRIDE="$ROOT/design/theme_tokens.json"
fi
if [[ -n "$OVERRIDE" ]]; then
  [[ -f "$OVERRIDE" ]] || die "QDISPLAY_THEME_TOKENS is set but $OVERRIDE does not exist"
  echo "Using design tokens from $OVERRIDE"
  cp "$OVERRIDE" "$W/assets/theme_tokens.json"
fi
python3 -c 'import json,sys; json.load(open(sys.argv[1])); print("theme tokens ok")' "$W/assets/theme_tokens.json"

"$BT/aapt2" compile --dir "$APP/res" -o "$W/res/res.zip"

sed 's#<!--HOME_FILTER-->##' "$APP/AndroidManifest.xml" > "$W/Manifest-std.xml"
sed 's#<!--HOME_FILTER-->#<intent-filter><action android:name="android.intent.action.MAIN" /><category android:name="android.intent.category.HOME" /><category android:name="android.intent.category.DEFAULT" /></intent-filter>#; s#android:versionName="\([^"]*\)"#android:versionName="\1-launcher"#' \
  "$APP/AndroidManifest.xml" > "$W/Manifest-launcher.xml"

"$BT/aapt2" link -o "$W/base-std.apk" -I "$PL" --manifest "$W/Manifest-std.xml" -R "$W/res/res.zip" -A "$W/assets" --java "$W/gen" --auto-add-overlay
"$BT/aapt2" link -o "$W/base-launcher.apk" -I "$PL" --manifest "$W/Manifest-launcher.xml" -R "$W/res/res.zip" -A "$W/assets" --auto-add-overlay

mapfile -t SRC < <(find "$APP/src" "$W/gen" -name '*.java' | sort)
javac -encoding UTF-8 -Xlint:-options --release 8 -classpath "$PL" -d "$W/classes" "${SRC[@]}"
# shellcheck disable=SC2046
"$BT/d8" --release --lib "$PL" --min-api 29 --output "$W" $(find "$W/classes" -name '*.class')

# Debug keystore (public Android debug credentials). Never commit one.
KS="${QD_DEBUG_KEYSTORE:-$HOME/.android/debug.keystore}"
mkdir -p "$(dirname "$KS")"
if [[ ! -f "$KS" ]]; then
  echo "Generating debug keystore at $KS"
  keytool -genkeypair -keystore "$KS" -storepass android -keypass android \
    -alias androiddebugkey -keyalg RSA -keysize 2048 -validity 10000 \
    -dname "CN=Android Debug,O=Android,C=US"
fi

VARIANT="${QD_VARIANT:-all}"
case "$VARIANT" in
  std|launcher|all) ;;
  *) die "QD_VARIANT must be std, launcher, or all (got $VARIANT)" ;;
esac

build_one() {
  local VAR="$1"
  local NAME="qdisplay-$V-debug.apk"
  [[ "$VAR" == launcher ]] && NAME="qdisplay-$V-launcher-debug.apk"
  python3 -c '
import sys, zipfile, shutil
w, var = sys.argv[1], sys.argv[2]
shutil.copy(f"{w}/base-{var}.apk", f"{w}/u-{var}.apk")
with zipfile.ZipFile(f"{w}/u-{var}.apk", "a") as z:
    z.write(f"{w}/classes.dex", "classes.dex")
' "$W" "$VAR"
  "$BT/zipalign" -f 4 "$W/u-$VAR.apk" "$W/a-$VAR.apk"
  "$BT/apksigner" sign --v1-signing-enabled true --v2-signing-enabled true \
    --v3-signing-enabled true --v4-signing-enabled false \
    --ks "$KS" --ks-pass pass:android --key-pass pass:android \
    --out "$OUT/$NAME" "$W/a-$VAR.apk"
  "$BT/apksigner" verify -v "$OUT/$NAME" | awk "NR<=4 {print} NR==4 {exit}"
  (cd "$OUT" && sha256sum "$NAME" > "$NAME.sha256")
  echo "built $OUT/$NAME ($(wc -c < "$OUT/$NAME" | tr -d " ") bytes) version $V"
}

[[ "$VARIANT" == std || "$VARIANT" == all ]] && build_one std
[[ "$VARIANT" == launcher || "$VARIANT" == all ]] && build_one launcher

echo "done. APKs are in $OUT"
