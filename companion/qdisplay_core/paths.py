# Copyright 2026 QDisplay contributors
# SPDX-License-Identifier: Apache-2.0
"""Data directories. Everything lives directly under ``~/QDisplay`` (or ``$QDISPLAY_HOME``):

    sessions/          web dashboard session logs (owned by the dashboard)
    uploads/           APKs uploaded through the dashboard
    apk-archive/       APKs archived before an update (for rollback)
    settings-backups/  settings backups (never contain secrets)
    device-logs/       logs/bugreports pulled from the headset
    operations.log     one line per mutating operation
    releases.json      optional default releases manifest (qdisplay-releases-v1)
"""

from __future__ import annotations

import os
from datetime import datetime
from pathlib import Path

from qdisplay_core.constants import APP_DATA_DIRNAME


def user_data_root() -> Path:
    """Root of QDisplay user data (``~/QDisplay`` or ``%USERPROFILE%\\QDisplay``)."""
    override = os.environ.get("QDISPLAY_HOME", "").strip()
    if override:
        return Path(override).expanduser()
    return Path.home() / APP_DATA_DIRNAME


def sessions_dir() -> Path:
    """The web dashboard's session folders (``~/QDisplay/sessions/<timestamp>/``)."""
    return user_data_root() / "sessions"


def apk_archive_dir() -> Path:
    return user_data_root() / "apk-archive"


def settings_backup_dir() -> Path:
    return user_data_root() / "settings-backups"


def pulled_logs_dir() -> Path:
    return user_data_root() / "device-logs"


def operation_log_path() -> Path:
    return user_data_root() / "operations.log"


def default_releases_path() -> Path:
    return user_data_root() / "releases.json"


def timestamp_label(when: datetime | None = None) -> str:
    return (when or datetime.now()).strftime("%Y-%m-%d_%H%M%S")


def ensure_dir(path: Path) -> Path:
    path.mkdir(parents=True, exist_ok=True)
    try:
        if os.name != "nt":
            os.chmod(path, 0o700)
    except OSError:
        pass
    return path
