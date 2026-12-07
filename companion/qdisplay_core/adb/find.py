# Copyright 2026 QDisplay contributors
# SPDX-License-Identifier: Apache-2.0
"""Locate the adb binary on Windows and Linux (and macOS, best-effort).

Search order (after an explicit override or ``$QDISPLAY_ADB``):

1. SideQuest's bundled platform-tools, if present. SideQuest is what many
   Quest owners already used to authorize the USB debugging prompt, so
   using the same binary avoids a second RSA fingerprint dance.
2. ``adb`` on PATH.
3. Android SDK platform-tools (``ANDROID_HOME`` / ``ANDROID_SDK_ROOT``,
   then well-known SDK folders).
4. A platform-tools tree the companion itself may have installed later.

Every candidate is injectable so unit tests can run without a real install.
"""

from __future__ import annotations

import os
import sys
from dataclasses import dataclass
from pathlib import Path
from typing import Callable, Iterable

from qdisplay_core.constants import ADB_ENV
from qdisplay_core.util import which

FileCheck = Callable[[Path], bool]


def _platform() -> str:
    if os.name == "nt":
        return "windows"
    if sys.platform == "darwin":
        return "macos"
    return "linux"


def adb_name(plat: str | None = None) -> str:
    return "adb.exe" if (plat or _platform()) == "windows" else "adb"


def _as_adb(value: str, is_file: FileCheck) -> Path | None:
    path = Path(value.strip().strip('"')).expanduser()
    if path.is_dir() if path.exists() else False:
        # When a real FS is used; the injected is_file path below also handles dirs.
        pass
    if is_file(path) and path.suffix.lower() in {".exe", ""} or is_file(path):
        # If the user passed a directory, append the binary name.
        if not path.name.lower().startswith("adb"):
            candidate = path / adb_name()
            if is_file(candidate):
                return candidate
            return None
        return path
    candidate = path / adb_name()
    if is_file(candidate):
        return candidate
    return None


def _looks_like_adb(path: Path, is_file: FileCheck) -> bool:
    name = path.name.lower()
    if name not in {"adb", "adb.exe"}:
        # A directory was passed.
        return False
    return is_file(path)


def resolve_explicit(value: str, is_file: FileCheck | None = None) -> Path | None:
    is_file = is_file or (lambda p: p.is_file())
    path = Path(value.strip().strip('"')).expanduser()
    if is_file(path):
        return path
    nested = path / adb_name()
    return nested if is_file(nested) else None


def sidequest_candidates(environ: dict[str, str] | None = None, plat: str | None = None) -> list[Path]:
    """Well-known SideQuest bundled-adb locations."""
    env = environ if environ is not None else os.environ
    plat = plat or _platform()
    home = Path(env.get("HOME") or Path.home())
    # On Windows tests we honor USERPROFILE / HOME but build AppData from env.
    name = adb_name(plat)
    rel = Path("resources") / "app.asar.unpacked" / "build" / "platform-tools" / name
    out: list[Path] = []

    if plat == "windows":
        home_win = Path(env.get("USERPROFILE") or env.get("HOME") or Path.home())
        localapp = Path(env.get("LOCALAPPDATA") or (home_win / "AppData" / "Local"))
        roaming = Path(env.get("APPDATA") or (home_win / "AppData" / "Roaming"))
        # The copy SideQuest actually launches:
        out.append(roaming / "SideQuest" / "platform-tools" / name)
        prog = Path(env.get("ProgramFiles") or r"C:\Program Files")
        prog86 = Path(env.get("ProgramFiles(x86)") or r"C:\Program Files (x86)")
        for root in (
            localapp / "Programs" / "SideQuest",
            localapp / "SideQuest",
            prog / "SideQuest",
            prog86 / "SideQuest",
        ):
            out.append(root / rel)
        return out

    if plat == "macos":
        unpacked = Path("Contents") / "Resources" / "app.asar.unpacked" / "build" / "platform-tools" / name
        for app_root in (Path("/Applications"), home / "Applications"):
            out.append(app_root / "SideQuest.app" / unpacked)
        return out

    xdg = Path(env.get("XDG_DATA_HOME") or (home / ".local" / "share"))
    for root in (
        Path("/opt/SideQuest"),
        Path("/usr/share/sidequest"),
        Path("/usr/lib/sidequest"),
        home / ".local" / "share" / "SideQuest",
        xdg / "SideQuest",
        home / "SideQuest",
        home / "Applications" / "SideQuest",
        home / ".SideQuest",
    ):
        out.append(root / rel)
    return out


def sdk_candidates(environ: dict[str, str] | None = None, plat: str | None = None) -> list[Path]:
    env = environ if environ is not None else os.environ
    plat = plat or _platform()
    home = Path(env.get("USERPROFILE") or env.get("HOME") or Path.home())
    name = adb_name(plat)
    out: list[Path] = []
    android_home = (env.get("ANDROID_HOME") or env.get("ANDROID_SDK_ROOT") or "").strip()
    if android_home:
        out.append(Path(android_home) / "platform-tools" / name)
    if plat == "windows":
        localapp = Path(env.get("LOCALAPPDATA") or (home / "AppData" / "Local"))
        out.append(localapp / "Android" / "Sdk" / "platform-tools" / name)
    elif plat == "macos":
        out.extend(
            [
                Path("/opt/homebrew/bin") / name,
                Path("/usr/local/bin") / name,
                home / "Library" / "Android" / "sdk" / "platform-tools" / name,
                home / "Library" / "Android" / "Sdk" / "platform-tools" / name,
            ]
        )
    else:
        out.append(home / "Android" / "Sdk" / "platform-tools" / name)
        out.append(Path("/usr/bin") / name)
    # Last-resort tree a future installer may drop next to user data.
    if plat == "windows":
        localapp = Path(env.get("LOCALAPPDATA") or (home / "AppData" / "Local"))
        out.append(localapp / "QDisplay" / "platform-tools" / name)
    else:
        out.append(home / "QDisplay" / "platform-tools" / name)
    return out


def all_candidates(environ: dict[str, str] | None = None, plat: str | None = None) -> list[Path]:
    """SideQuest first, then SDK / well-known locations. PATH is handled separately."""
    seen: set[str] = set()
    out: list[Path] = []
    for p in list(sidequest_candidates(environ, plat)) + list(sdk_candidates(environ, plat)):
        key = str(p)
        if key not in seen:
            seen.add(key)
            out.append(p)
    return out


@dataclass(frozen=True)
class AdbLocation:
    path: Path
    source: str  # "override" | "env" | "sidequest" | "path" | "sdk"


def find_adb(
    explicit: str | None = None,
    *,
    environ: dict[str, str] | None = None,
    plat: str | None = None,
    is_file: FileCheck | None = None,
    path_adb: str | None | object = ...,
) -> AdbLocation | None:
    """Return the adb binary to use, or None if nothing was found.

    ``path_adb`` is the result of a PATH lookup (injectable). Pass ``None``
    to pretend adb is not on PATH; omit to call :func:`which`.
    """
    env = environ if environ is not None else os.environ
    plat = plat or _platform()
    is_file = is_file or (lambda p: p.is_file())

    if explicit:
        found = resolve_explicit(explicit, is_file)
        if found:
            return AdbLocation(found, "override")
        return None

    env_val = (env.get(ADB_ENV) or "").strip()
    if env_val:
        found = resolve_explicit(env_val, is_file)
        if found:
            return AdbLocation(found, "env")

    # Prefer SideQuest over PATH so we share the already-authorized binary.
    for cand in sidequest_candidates(env, plat):
        if is_file(cand):
            return AdbLocation(cand, "sidequest")

    if path_adb is ...:
        path_adb = which(adb_name(plat)) or which("adb")
    if isinstance(path_adb, str) and path_adb:
        p = Path(path_adb)
        if is_file(p):
            return AdbLocation(p, "path")

    for cand in sdk_candidates(env, plat):
        if is_file(cand):
            # Homebrew /usr/bin copies are treated as SDK/PATH-like fallbacks.
            source = "sdk"
            return AdbLocation(cand, source)
    return None
