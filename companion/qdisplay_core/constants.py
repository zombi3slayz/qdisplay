# Copyright 2026 QDisplay contributors
# SPDX-License-Identifier: Apache-2.0
"""Package IDs, on-device paths, and other project constants.

Keep these in one place so a future package rename is a single-file change.
"""

from __future__ import annotations

# Headset application IDs.
HOME_PACKAGE = "io.github.zombi3slayz.qdisplay"
QUI_PACKAGE = "io.github.zombi3slayz.qdisplay.qui"
MONITOR_PACKAGE = "io.github.zombi3slayz.qdisplay.monitor"

OUR_PACKAGES: tuple[str, ...] = (HOME_PACKAGE, QUI_PACKAGE, MONITOR_PACKAGE)

APP_KEYS = {
    "home": HOME_PACKAGE,
    "qui": QUI_PACKAGE,
    "monitor": MONITOR_PACKAGE,
}

PACKAGE_TO_KEY = {v: k for k, v in APP_KEYS.items()}

# Intent actions and broadcasts (always scoped with ``am ... -p <package>``).
MONITOR_ACTION = "io.github.zombi3slayz.qdisplay.MONITOR"
# Explicit component the home app starts when the Monitor APK is installed
# (Shortcuts.MONITOR_LAUNCH). The in-home MonitorActivity is not exported.
MONITOR_LAUNCH_CLASS = "io.github.zombi3slayz.qdisplay.monitor.LaunchActivity"
MONITOR_LAUNCH_COMPONENT = f"{MONITOR_PACKAGE}/.LaunchActivity"

# String extras Shortcuts.putMonitorExtras sends (all --es). Values are the
# Prefs enums in the home app; `source` is the normalised form it also sends.
MONITOR_EXTRA_VALUES: dict[str, tuple[str, ...]] = {
    "display.screen_size": ("Small", "Medium", "Large", "Huge", "Cinema"),
    "display.distance": ("0.8 m", "1.0 m", "1.5 m", "2.0 m", "3.0 m"),
    "display.curvature": ("Flat", "Slight", "Medium", "Strong"),
    "display.theme": ("Dark", "Midnight", "Light", "High contrast"),
    "monitor.source": ("PC wireless", "PC wired (USB)", "Ask each time"),
    "source": ("auto", "wireless", "usb", "hdmi", "ask"),
}
MONITOR_EXTRA_DEFAULTS: dict[str, str] = {
    "display.screen_size": "Large",
    "display.distance": "1.5 m",
    "display.curvature": "Flat",
    "display.theme": "Dark",
    "monitor.source": "PC wireless",
    "source": "wireless",  # derived from the default monitor.source
}
TEAMLINK_SNAPSHOT = "io.github.zombi3slayz.qdisplay.TEAMLINK_SNAPSHOT"
TEAMLINK_ON = "io.github.zombi3slayz.qdisplay.TEAMLINK_ON"
TEAMLINK_OFF = "io.github.zombi3slayz.qdisplay.TEAMLINK_OFF"
EXPORT_SETTINGS_ACTION = "io.github.zombi3slayz.qdisplay.EXPORT_SETTINGS"
IMPORT_SETTINGS_ACTION = "io.github.zombi3slayz.qdisplay.IMPORT_SETTINGS"


def app_files_dir(package: str) -> str:
    """External files dir for any of our packages (home, Q-UI, or Monitor)."""
    return f"/sdcard/Android/data/{package}/files"


def teamlink_remote_dir(package: str) -> str:
    return f"{app_files_dir(package)}/teamlink"


def app_log_remote_path(package: str, filename: str = "qdisplay.log") -> str:
    return f"{app_files_dir(package)}/logs/{filename}"


# On-device paths under the home app's external files directory (defaults).
HOME_FILES_DIR = app_files_dir(HOME_PACKAGE)
# v0.3 in-app export (still pulled as a fallback).
SETTINGS_REMOTE_PATH = f"{HOME_FILES_DIR}/qdisplay-settings.json"
# v0.4+ companion export produced by EXPORT_SETTINGS (settings + homes, no secrets).
SETTINGS_EXPORT_REMOTE_NAME = "settings-export.json"
SETTINGS_EXPORT_REMOTE_PATH = f"{HOME_FILES_DIR}/{SETTINGS_EXPORT_REMOTE_NAME}"
# IMPORT_SETTINGS reads a staged file; the headset applies it only after in-headset confirmation.
SETTINGS_IMPORT_REMOTE_NAME = "import/settings.json"
SETTINGS_IMPORT_REMOTE_PATH = f"{HOME_FILES_DIR}/{SETTINGS_IMPORT_REMOTE_NAME}"
THEME_TOKENS_REMOTE_PATH = f"{HOME_FILES_DIR}/theme_tokens.json"
APP_LOG_REMOTE_PATH = app_log_remote_path(HOME_PACKAGE)
TEAMLINK_REMOTE_DIR = teamlink_remote_dir(HOME_PACKAGE)
SHARED_PREFS_REMOTE = f"/data/data/{HOME_PACKAGE}/shared_prefs/qdisplay.xml"

MONITOR_FILES_DIR = app_files_dir(MONITOR_PACKAGE)
MONITOR_SETTINGS_REMOTE_PATH = f"{MONITOR_FILES_DIR}/monitor-settings.json"
QUI_FILES_DIR = app_files_dir(QUI_PACKAGE)

# Keys / JSON field names that must never be backed up or pushed. Matching is
# case-insensitive and looks at dotted path segments and substrings.
SECRET_KEY_MARKERS = (
    "pairing",
    "pairing_token",
    "pairingkey",
    "secret",
    "password",
    "passwd",
    "credential",
    "credentials",
    "private_key",
    "privatekey",
    "token",
    "auth_token",
    "api_key",
    "apikey",
    "wifi_password",
    "psk",
)

SETTINGS_FORMAT = "qdisplay-settings"
RELEASES_FORMAT = "qdisplay-releases-v1"

# Stock Horizon / Quest home. We re-enable this during recovery if it was
# disabled; we never disable it ourselves.
STOCK_HOME_PACKAGE = "com.oculus.vrshell"

# Logcat tags used by our apps (home uses "QDisplay", monitor uses "QDMonitor").
LOGCAT_TAGS = ("QDisplay", "QDMonitor", "QUI")

# Environment override for the adb binary (same name as the web companion).
ADB_ENV = "QDISPLAY_ADB"

# Default TCP / discovery ports for QDMP v1 (see docs/qdmp-protocol.md).
QDMP_TCP_PORT = 47800
QDMP_UDP_PORT = 47801
QDMP_MDNS_TYPE = "_qdmp._tcp.local."

# Data directory under the user's home (sessions/ is the web dashboard's; the rest sit beside it).
APP_DATA_DIRNAME = "QDisplay"
