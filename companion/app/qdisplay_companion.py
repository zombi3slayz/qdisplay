#!/usr/bin/env python3
# Copyright 2026 QDisplay contributors
# SPDX-License-Identifier: Apache-2.0
"""QDisplay desktop companion (first draft): Linux, macOS and Windows.

A local web dashboard (127.0.0.1 only, standard library only) for a Quest
running QDisplay: devices, install/launch, live app state, filtered logcat,
screen preview, Team link sharing, and always-on session logs.

    python3 companion/app/qdisplay_companion.py            # Linux / macOS
    python companion\\app\\qdisplay_companion.py            # Windows
    python3 companion/app/qdisplay_companion.py --mock     # fake headset
    python3 companion/app/qdisplay_companion.py --summary  # print latest session.md

Everything is written to a plain local folder, ~/QDisplay/sessions/<time>/,
so a person (or a bot with shell access) can read it with cat / Get-Content.

Safety: binds to 127.0.0.1 only; destructive actions need a confirm; only a
small allow-list of adb commands is ever run. It never touches system
settings, firmware, or a bootloader, and never flashes anything.
"""
from __future__ import annotations

import argparse
import collections
import hashlib
import hmac
import json
import math
import os
import re
import secrets
import signal
import shutil
import socket
import subprocess
import sys
import threading
import time
import webbrowser
from datetime import datetime, timezone
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from typing import Any, Callable, Iterator
from urllib.parse import parse_qs, urlparse

HERE = Path(__file__).resolve().parent
# Reuse the Team link code by importing it (no copy).
sys.path.insert(0, str(HERE.parent / "teamlink"))
import qdisplay_teamlink as tl  # noqa: E402

# The shared, stdlib-only core (ADB lookup, manifest-aware install, settings, recovery, ...).
sys.path.insert(0, str(HERE.parent))
from qdisplay_core import constants as core_const  # noqa: E402
from qdisplay_core import recovery as core_recovery  # noqa: E402
from qdisplay_core import signing as core_signing  # noqa: E402
from qdisplay_core.adb.devices import classify_headset, is_protected_kind  # noqa: E402
from qdisplay_core.adb.runner import AdbError as CoreAdbError, GuardedRunner, RealAdbRunner  # noqa: E402
from qdisplay_core.apk.axml import AxmlError, read_apk_identity  # noqa: E402
from qdisplay_core.launch import launch_monitor  # noqa: E402
from qdisplay_core.apk.manager import ApkManager  # noqa: E402
from qdisplay_core.apk.releases import ManifestError, ReleasesManifest, load_releases, resolve_manifest  # noqa: E402
from qdisplay_core.device_info import collect_device_info  # noqa: E402
from qdisplay_core.fake import FakeAdbRunner, FakeDevice, FakePackage  # noqa: E402
from qdisplay_core.logs import collect_logs  # noqa: E402
from qdisplay_core.operations import log_operation  # noqa: E402
from qdisplay_core.settings import SettingsError, SettingsStore  # noqa: E402
from qdisplay_core.video.reverse import ensure_adb_reverse, remove_adb_reverse  # noqa: E402

__version__ = "0.1.0"
PACKAGE = tl.PACKAGE
MONITOR_ACTION = f"{PACKAGE}.MONITOR"
WEB_DIR = HERE / "web"
REPO_ROOT = HERE.parent.parent

LOGCAT_FILTERED = ["*:S", "QDisplay:V", "InputDevice:V", "Input:V"]
LOGCAT_RING = 6000
LOGCAT_ROTATE_BYTES = 20 * 1024 * 1024
STATUS_STALE_S = 8.0
MAX_UPLOAD = 600 * 1024 * 1024
MAX_JSON = 1024 * 1024


# --------------------------------------------------------------------------
# Safety guard: the ONLY adb commands this app will ever run
# --------------------------------------------------------------------------


# The allow-list lives in the shared core so the dashboard, the CLI and the
# library all run the exact same gate (see companion/qdisplay_core/guard.py).
from qdisplay_core.guard import Unsafe, ascii_digits, guard, valid_addr  # noqa: E402,F401


def pull_args(remote: str, tail: int | None) -> list[str]:
    """The exact adb args teamlink's Adb.pull_bytes uses (so the mock runs the same guard)."""
    return tl.pull_remote_argv(remote, int(tail) if tail else None)


class GuardedAdb(tl.Adb):
    """teamlink's Adb, restricted to the allow-list above."""

    def run(self, extra: list[str], timeout: float = 30):  # type: ignore[override]
        guard(extra)
        return super().run(extra, timeout)


# --------------------------------------------------------------------------
# Helpers
# --------------------------------------------------------------------------


class ApiError(Exception):
    def __init__(self, message: str, status: int = 400) -> None:
        super().__init__(message)
        self.status = status


def to_int(value: Any, name: str, default: int | None = None, lo: int | None = None, hi: int | None = None) -> int:
    """Strict integer parsing for untrusted input: bad input is a 400, never a 500."""
    if value is None or value == "":
        if default is None:
            raise ApiError(f"{name} is required")
        return default
    if isinstance(value, bool):
        raise ApiError(f"{name} must be a number")
    if isinstance(value, int):
        n = value
    elif isinstance(value, float) and math.isfinite(value) and value.is_integer():
        n = int(value)
    elif isinstance(value, str) and value.strip().isascii() and re.fullmatch(r"-?[0-9]{1,18}", value.strip()):
        n = int(value.strip())
    else:
        raise ApiError(f"{name} must be a whole number")
    if (lo is not None and n < lo) or (hi is not None and n > hi):
        raise ApiError(f"{name} must be between {lo} and {hi}")
    return n


def to_float(value: Any, name: str, default: float, lo: float, hi: float) -> float:
    if value is None or value == "":
        return default
    if isinstance(value, bool):
        raise ApiError(f"{name} must be a number")
    try:
        f = float(value)
    except (TypeError, ValueError):
        raise ApiError(f"{name} must be a number")
    if not math.isfinite(f) or f < lo or f > hi:
        raise ApiError(f"{name} must be between {lo:g} and {hi:g}")
    return f


def clean_path(value: Any) -> str:
    """Explorer's "Copy as path" wraps paths in quotes; strip them (and whitespace)."""
    return str(value or "").strip().strip('"').strip("'").strip()


_WIN_RESERVED = {"CON", "PRN", "AUX", "NUL", *(f"COM{i}" for i in range(1, 10)), *(f"LPT{i}" for i in range(1, 10))}


def to_bool(value: Any, name: str, default: bool = False) -> bool:
    """Strict booleans: the string "false" is False, junk is a 400."""
    if value is None or value == "":
        return default
    if isinstance(value, bool):
        return value
    if isinstance(value, (int, float)) and value in (0, 1):
        return bool(value)
    if isinstance(value, str):
        s = value.strip().lower()
        if s in ("true", "1", "yes", "on"):
            return True
        if s in ("false", "0", "no", "off"):
            return False
    raise ApiError(f"{name} must be true or false")


def mask(serial: str) -> str:
    return "…" + serial[-4:] if len(serial) > 4 else "…"


def key_of(serial: str) -> str:
    return hashlib.sha1(serial.encode("utf-8")).hexdigest()[:8]


def now_utc() -> str:
    return tl.utc_stamp()


def png_size(blob: bytes | None) -> tuple[int, int] | None:
    if blob and blob.startswith(tl.PNG_SIG) and len(blob) >= 24:
        import struct

        w, h = struct.unpack(">II", blob[16:24])
        return w, h
    return None


def atomic_write(path: Path, data: bytes | str) -> None:
    tmp = path.with_name(path.name + ".tmp")
    if isinstance(data, str):
        data = data.encode("utf-8")
    tmp.write_bytes(data)
    for attempt in range(5):
        try:
            os.replace(tmp, path)
            return
        except PermissionError:  # Windows: reader has it open
            time.sleep(0.05 * (attempt + 1))
    path.write_bytes(data)


# FOLDERID_Downloads = {374DE290-123F-4565-9164-39C4925E467B}
_FOLDERID_DOWNLOADS = (0x374DE290, 0x123F, 0x4565, bytes([0x91, 0x64, 0x39, 0xC4, 0x92, 0x5E, 0x46, 0x7B]))


def windows_downloads_dir() -> Path | None:
    """The user's Downloads folder on Windows, even when OneDrive or policy has redirected it.

    Uses SHGetKnownFolderPath. Returns None on other platforms, or if the call fails
    (the caller then falls back to ~/Downloads).
    """
    if os.name != "nt":
        return None
    try:
        import ctypes
        from ctypes import wintypes

        class GUID(ctypes.Structure):
            _fields_ = [
                ("Data1", wintypes.DWORD),
                ("Data2", wintypes.WORD),
                ("Data3", wintypes.WORD),
                ("Data4", wintypes.BYTE * 8),
            ]

        fid = GUID(
            _FOLDERID_DOWNLOADS[0],
            _FOLDERID_DOWNLOADS[1],
            _FOLDERID_DOWNLOADS[2],
            (wintypes.BYTE * 8).from_buffer_copy(_FOLDERID_DOWNLOADS[3]),
        )
        path_ptr = ctypes.c_wchar_p()
        hr = ctypes.windll.shell32.SHGetKnownFolderPath(
            ctypes.byref(fid), 0, None, ctypes.byref(path_ptr)
        )
        if hr != 0 or not path_ptr.value:
            return None
        value = path_ptr.value
        try:
            ctypes.windll.ole32.CoTaskMemFree(path_ptr)
        except Exception:
            pass
        return Path(value)
    except Exception:
        return None


def user_downloads_dir() -> Path:
    """The user's Downloads folder, including a redirected one on Windows."""
    return windows_downloads_dir() or (Path.home() / "Downloads")


def default_home() -> Path:
    env = os.environ.get("QDISPLAY_HOME")
    return Path(env).expanduser() if env else Path.home() / "QDisplay"


def newest_session(sessions: Path) -> Path | None:
    """Resolve the latest session: symlink, else latest.txt, else newest folder."""
    link = sessions / "latest"
    try:
        if link.is_symlink() or link.is_dir():
            target = link.resolve()
            if target.is_dir():
                return target
    except OSError:
        pass
    txt = sessions / "latest.txt"
    if txt.is_file():
        name = txt.read_text(encoding="utf-8").strip()
        if name and (sessions / name).is_dir():
            return sessions / name
    if sessions.is_dir():
        dirs = sorted(
            d for d in sessions.iterdir() if d.is_dir() and re.match(r"^\d{4}-\d{2}-\d{2}_\d{6}", d.name)
        )
        if dirs:
            return dirs[-1]
    return None


def _windows_scrcpy_candidates() -> list[Path]:
    if os.name != "nt":
        return []
    home = Path.home()
    local = Path(os.environ.get("LOCALAPPDATA", home / "AppData" / "Local"))
    progdata = Path(os.environ.get("ProgramData", r"C:\ProgramData"))
    return [local / "Microsoft" / "WinGet" / "Links" / "scrcpy.exe",  # winget install Genymobile.scrcpy
            home / "scoop" / "shims" / "scrcpy.exe", progdata / "chocolatey" / "bin" / "scrcpy.exe"]


def find_scrcpy() -> str | None:
    found = tl.which("scrcpy") or tl.which("scrcpy.exe")
    if found:
        return found
    home = Path.home()
    for cand in (
        Path("/opt/homebrew/bin/scrcpy"),
        Path("/usr/local/bin/scrcpy"),
        Path("/usr/bin/scrcpy"),
        Path("/snap/bin/scrcpy"),
        home / "scrcpy" / "scrcpy",
        home / "scrcpy" / "scrcpy.exe",
        *_windows_scrcpy_candidates(),
    ):
        if cand.is_file():
            return str(cand)
    return None


def open_browser(url: str) -> bool:
    try:
        if sys.platform == "darwin":
            # run() waits for `open` to exit so no zombie process is left behind
            subprocess.run(["open", url], stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL,
                           stdin=subprocess.DEVNULL, timeout=15)
            return True
        return bool(webbrowser.open(url))
    except Exception:
        return False


def parse_getprop(text: str) -> dict[str, str]:
    props: dict[str, str] = {}
    for m in re.finditer(r"^\[([^\]]+)\]: \[(.*)\]$", text, re.M):
        props[m.group(1)] = m.group(2)
    return props


def parse_battery(text: str) -> dict[str, Any]:
    out: dict[str, Any] = {}
    for line in text.splitlines():
        if ":" not in line:
            continue
        k, v = line.split(":", 1)
        k, v = k.strip().lower(), v.strip()
        if k == "level" and v.isdigit():
            out["level"] = int(v)
        elif k == "status" and v.isdigit():
            out["status"] = {2: "charging", 3: "discharging", 4: "not charging", 5: "full"}.get(int(v), v)
        elif k in ("ac powered", "usb powered"):
            out[k.split()[0]] = v == "true"
        elif k == "temperature" and v.lstrip("-").isdigit():
            out["temp_c"] = int(v) / 10.0
    return out


# --------------------------------------------------------------------------
# Backends: real adb, and a mock headset
# --------------------------------------------------------------------------


class LogcatSource:
    """Wraps a running logcat process (or the mock generator)."""

    def __init__(self, proc: subprocess.Popen[bytes] | None = None, gen: Iterator[str] | None = None):
        self.proc = proc
        self.gen = gen
        self.closed = False

    def lines(self) -> Iterator[str]:
        if self.proc is not None and self.proc.stdout is not None:
            for raw in iter(self.proc.stdout.readline, b""):
                yield raw.decode("utf-8", "replace").rstrip("\r\n")
        elif self.gen is not None:
            for line in self.gen:
                if self.closed:
                    return
                yield line

    def close(self) -> None:
        self.closed = True
        if self.proc is not None:
            try:
                self.proc.terminate()
                try:
                    self.proc.wait(timeout=5)  # reap it
                except subprocess.TimeoutExpired:
                    self.proc.kill()
                    self.proc.wait(timeout=5)
            except Exception:
                pass
            try:
                if self.proc.stdout:
                    self.proc.stdout.close()
            except Exception:
                pass


def logcat_args(all_tags: bool) -> list[str]:
    args = ["logcat", "-v", "time", "-T", "200"]
    if not all_tags:
        args += LOGCAT_FILTERED
    return args


class RealBackend:
    mock = False

    def __init__(self, adb_path: str | None) -> None:
        self.adb_path = adb_path

    def set_adb(self, path: str | None) -> None:
        self.adb_path = path

    def _adb(self, serial: str | None = None) -> GuardedAdb:
        if not self.adb_path:
            raise tl.AdbError("adb not found. Install platform-tools or SideQuest, or set the path.")
        return GuardedAdb(self.adb_path, serial)

    def core_runner(self) -> GuardedRunner:
        """The shared core's runner: real adb behind the same allow-list guard."""
        if not self.adb_path:
            raise tl.AdbError("adb not found. Install platform-tools or SideQuest, or set the path.")
        return GuardedRunner(RealAdbRunner(self.adb_path))

    def adb_version(self) -> str:
        proc = self._adb().run(["version"], timeout=10)
        return proc.stdout.decode("utf-8", "replace").splitlines()[0] if proc.stdout else ""

    def devices(self) -> list[dict[str, str]]:
        return self._adb().devices()

    def _text(self, serial: str, args: list[str], timeout: float = 30) -> str:
        proc = self._adb(serial).run(args, timeout=timeout)
        return (proc.stdout + proc.stderr).decode("utf-8", "replace")

    def info(self, serial: str) -> dict[str, Any]:
        props = parse_getprop(self._text(serial, ["shell", "getprop"]))
        info: dict[str, Any] = {
            "model": props.get("ro.product.model", ""),
            "device": props.get("ro.product.device", ""),
            "manufacturer": props.get("ro.product.manufacturer", ""),
            "os_build": props.get("ro.build.display.id", ""),
            "android": props.get("ro.build.version.release", ""),
            "sdk": props.get("ro.build.version.sdk", ""),
        }
        info["battery"] = parse_battery(self._text(serial, ["shell", "dumpsys", "battery"]))
        info["app"] = self.package_info(serial)
        return info

    def package_info(self, serial: str) -> dict[str, Any]:
        text = self._text(serial, ["shell", "dumpsys", "package", PACKAGE], timeout=45)
        m = re.search(r"versionName=(\S+)", text)
        if "Unable to find package" in text or not m:
            return {"installed": False, "version": None}
        return {"installed": True, "version": m.group(1)}

    def install(self, serial: str, path: str) -> tuple[bool, str]:
        out = self._text(serial, ["install", "-r", path], timeout=300).strip()
        return ("Success" in out), out

    def uninstall(self, serial: str) -> tuple[bool, str]:
        out = self._text(serial, ["uninstall", PACKAGE], timeout=60).strip()
        return ("Success" in out), out

    def clear_data(self, serial: str) -> tuple[bool, str]:
        out = self._text(serial, ["shell", "pm", "clear", PACKAGE]).strip()
        return ("Success" in out), out

    def launch(self, serial: str) -> tuple[bool, str]:
        out = self._text(
            serial,
            ["shell", "am", "start", "-n", f"{PACKAGE}/.HomeActivity", "-a",
             "android.intent.action.MAIN", "-c", "android.intent.category.LAUNCHER"],
        ).strip()
        return ("Error" not in out), out

    def monitor(self, serial: str) -> tuple[bool, str]:
        out = self._text(serial, ["shell", "am", "start", "-a", MONITOR_ACTION]).strip()
        return ("Error" not in out), out

    def force_stop(self, serial: str) -> tuple[bool, str]:
        return True, self._text(serial, ["shell", "am", "force-stop", PACKAGE]).strip()

    def broadcast(self, serial: str, action: str) -> None:
        self._adb(serial).broadcast(action)

    def pull(self, serial: str, remote: str, tail: int | None = None) -> bytes | None:
        return self._adb(serial).pull_bytes(remote, tail_bytes=tail)

    def screenshot(self, serial: str) -> bytes | None:
        return self._adb(serial).screenshot_png()

    def wifi_ip(self, serial: str) -> str | None:
        m = re.search(r"inet (\d+\.\d+\.\d+\.\d+)/", self._text(serial, ["shell", "ip", "-f", "inet", "addr", "show", "wlan0"]))
        return m.group(1) if m else None

    def tcpip(self, serial: str, port: int) -> tuple[bool, str]:
        out = self._text(serial, ["tcpip", str(port)]).strip()
        return ("restarting" in out.lower()), out

    def connect(self, addr: str) -> tuple[bool, str]:
        out = self._plain(["connect", addr])
        return (out.lower().startswith(("connected", "already connected"))), out

    def disconnect(self, addr: str) -> tuple[bool, str]:
        return True, self._plain(["disconnect", addr])

    def pair(self, addr: str, code: str) -> tuple[bool, str]:
        out = self._plain(["pair", addr, code])
        return ("successfully paired" in out.lower()), out

    def _plain(self, args: list[str]) -> str:
        proc = self._adb().run(args, timeout=30)
        return (proc.stdout + proc.stderr).decode("utf-8", "replace").strip()

    def open_logcat(self, serial: str, all_tags: bool) -> LogcatSource:
        adb = self._adb(serial)
        args = logcat_args(all_tags)
        guard(args)
        proc = subprocess.Popen(
            adb._base() + args, stdout=subprocess.PIPE, stderr=subprocess.STDOUT, bufsize=-1,
            **tl.popen_kwargs(),
        )
        return LogcatSource(proc=proc)

    def scrcpy_env(self) -> dict[str, str]:
        return {"ADB": self.adb_path} if self.adb_path else {}


class MockBackend:
    """A fake Quest 2 so the whole UI and the session logs can be tested anywhere."""

    mock = True
    SERIAL = "MOCKQ2DEV0001"

    def __init__(self, kind: str = "quest2") -> None:
        self.lock = threading.Lock()
        self.tick = 0
        # The core operations (install policy, settings, recovery, logs) run against an
        # in-memory fake adb, behind the same guard() as real adb.
        self.model, device = ("Quest 3", "eureka") if kind == "quest3" else ("Quest 2", "hollywood")
        self.fake = FakeAdbRunner([FakeDevice(
            self.SERIAL, model=self.model.replace(" ", "_"), product=device, device=device,
            packages={PACKAGE: FakePackage(2, "0.2.0-mock")}, pids={PACKAGE: "4242"},
        )])
        self.fake.devices[self.SERIAL].files["__export_payload__"] = json.dumps({
            "_format": core_const.SETTINGS_FORMAT, "_appVersion": "0.2.0-mock",
            "display.theme": "Dark", "display.accent": "Blue",
            "monitor.pairing_token": "mock-secret-must-never-be-saved",
        }).encode("utf-8")
        self.screen = "home"
        self.teamlink_on = False
        self.cached: dict[str, Any] | None = None
        self.crash = ""
        self.calls: list[str] = []
        self.adb_path = "mock-adb"

    def set_adb(self, path: str | None) -> None:
        self.adb_path = path or "mock-adb"

    @property
    def _dev(self) -> FakeDevice:
        return self.fake.devices[self.SERIAL]

    @property
    def installed(self) -> bool:
        return PACKAGE in self._dev.packages

    @installed.setter
    def installed(self, value: bool) -> None:
        if value and not self.installed:
            self._dev.packages[PACKAGE] = FakePackage(2, "0.2.0-mock")
        elif not value:
            self._dev.packages.pop(PACKAGE, None)

    @property
    def version(self) -> str:
        pkg = self._dev.packages.get(PACKAGE)
        return pkg.version_name if pkg else ""

    def core_runner(self) -> GuardedRunner:
        return GuardedRunner(self.fake)

    @staticmethod
    def _g(*args: str) -> None:
        guard(list(args))  # the mock runs the same allow-list as real adb

    def _note(self, what: str) -> None:
        self.calls.append(what)
        self.calls = self.calls[-200:]

    def adb_version(self) -> str:
        return "Android Debug Bridge version 1.0.41 (mock)"

    def devices(self) -> list[dict[str, str]]:
        self._g("devices", "-l")
        return [{"serial": self.SERIAL, "state": "device", "model": self.model}]

    def info(self, serial: str) -> dict[str, Any]:
        self._g("shell", "getprop")
        self._g("shell", "dumpsys", "battery")
        return {
            "model": self.model,
            "device": self._dev.device,
            "manufacturer": "Oculus",
            "os_build": "MOCK.2026.12.07",
            "android": "12",
            "sdk": "32",
            "battery": {"level": 87 - (self.tick // 40) % 20, "status": "discharging", "ac": False, "usb": True, "temp_c": 31.5},
            "app": self.package_info(serial),
        }

    def package_info(self, serial: str) -> dict[str, Any]:
        self._g("shell", "dumpsys", "package", PACKAGE)
        return {"installed": self.installed, "version": self.version if self.installed else None}

    def install(self, serial: str, path: str) -> tuple[bool, str]:
        self._g("install", "-r", path)
        self._note(f"install -r {Path(path).name}")
        self.installed = True
        return True, "Performing Streamed Install\nSuccess"

    def uninstall(self, serial: str) -> tuple[bool, str]:
        self._g("uninstall", PACKAGE)
        self._note("uninstall")
        self.installed = False
        self.teamlink_on = False
        return True, "Success"

    def clear_data(self, serial: str) -> tuple[bool, str]:
        self._g("shell", "pm", "clear", PACKAGE)
        self._note("pm clear")
        return True, "Success"

    def launch(self, serial: str) -> tuple[bool, str]:
        self._g("shell", "am", "start", "-n", f"{PACKAGE}/.HomeActivity", "-a",
                "android.intent.action.MAIN", "-c", "android.intent.category.LAUNCHER")
        self._note("launch")
        if not self.installed:
            return False, "Error: Activity class does not exist."
        self.screen = "home"
        return True, "Starting: Intent { act=android.intent.action.MAIN cmp=io.github.zombi3slayz.qdisplay/.HomeActivity }"

    def monitor(self, serial: str) -> tuple[bool, str]:
        self._g("shell", "am", "start", "-a", MONITOR_ACTION)
        self._note("monitor")
        if not self.installed:
            return False, "Error: Activity not started, unable to resolve Intent"
        self.screen = "monitor"
        return True, "Starting: Intent { act=io.github.zombi3slayz.qdisplay.MONITOR }"

    def force_stop(self, serial: str) -> tuple[bool, str]:
        self._g("shell", "am", "force-stop", PACKAGE)
        self._note("force-stop")
        return True, ""

    def broadcast(self, serial: str, action: str) -> None:
        self._g("shell", "am", "broadcast", "-p", PACKAGE, "-a", action)
        self._note(action.rsplit(".", 1)[-1])
        if action.endswith("TEAMLINK_ON"):
            self.teamlink_on = True
        elif action.endswith("TEAMLINK_OFF"):
            self.teamlink_on = False

    def _status_doc(self) -> dict[str, Any]:
        st = tl.mock_status(self.tick)
        st["screen"] = self.screen if self.tick % 12 else st["screen"]
        st["app_version"] = self.version
        st["device"] = {"model": self.model, "os_version": "mock"}
        if self.crash:
            st.setdefault("errors", []).append({"ts": tl.utc_stamp(), "level": "error", "message": "mock crash injected"})
        return st

    def pull(self, serial: str, remote: str, tail: int | None = None) -> bytes | None:
        guard(pull_args(remote, tail))
        if not self.installed:
            return None
        if remote.endswith("status.json"):
            with self.lock:
                if self.teamlink_on or self.cached is None:
                    self.tick += 1
                    self.cached = self._status_doc()
                return json.dumps(self.cached).encode("utf-8")
        if remote.endswith("events.log"):
            return tl.mock_events(self.tick).encode("utf-8") if self.teamlink_on or self.cached else None
        if remote.endswith("crash.txt"):
            return self.crash.encode("utf-8") if self.crash else None
        return None

    def screenshot(self, serial: str) -> bytes | None:
        self._g("exec-out", "screencap", "-p")
        return tl.make_mock_png(self.tick)

    def wifi_ip(self, serial: str) -> str | None:
        self._g("shell", "ip", "-f", "inet", "addr", "show", "wlan0")
        return "192.168.1.50"

    def tcpip(self, serial: str, port: int) -> tuple[bool, str]:
        self._g("tcpip", str(port))
        self._note(f"tcpip {port}")
        return True, f"restarting in TCP mode port: {port}"

    def connect(self, addr: str) -> tuple[bool, str]:
        self._g("connect", addr)
        self._note(f"connect {addr}")
        return True, f"connected to {addr} (mock)"

    def disconnect(self, addr: str) -> tuple[bool, str]:
        self._g("disconnect", addr)
        self._note(f"disconnect {addr}")
        return True, f"disconnected {addr} (mock)"

    def pair(self, addr: str, code: str) -> tuple[bool, str]:
        self._g("pair", addr, code)
        self._note(f"pair {addr}")
        return True, f"Successfully paired to {addr} (mock)"

    def open_logcat(self, serial: str, all_tags: bool) -> LogcatSource:
        guard(logcat_args(all_tags))

        def gen() -> Iterator[str]:
            i = 0
            while True:
                time.sleep(0.4)
                i += 1
                stamp = datetime.now().strftime("%m-%d %H:%M:%S.%f")[:-3]
                yield f"{stamp} I/QDisplay( 4242): screen={self.screen} focus=tile.monitor n={i}"
                if i % 2 == 0:
                    yield f"{stamp} D/InputDevice( 4242): Xbox Wireless Controller key BUTTON_A down"
                if i % 3 == 0:
                    yield f"{stamp} V/Input( 4242): hand_tracking pinch click"
                if all_tags:
                    yield f"{stamp} I/ActivityManager( 987): mock noise line {i}"
                    yield f"{stamp} W/Choreographer( 4242): Skipped 2 frames (mock)"

        return LogcatSource(gen=gen())

    def scrcpy_env(self) -> dict[str, str]:
        return {}


# --------------------------------------------------------------------------
# Session folder (the plain local log the bot reads)
# --------------------------------------------------------------------------


def write_lf(path: Path, text: str) -> None:
    """Text files always use LF, also on Windows, so grep / diff behave the same everywhere."""
    with open(path, "w", encoding="utf-8", newline="\n") as f:
        f.write(text)


def private_dir(path: Path) -> Path:
    """Create a folder only the current user can enter (0o700; a no-op on Windows)."""
    path.mkdir(parents=True, exist_ok=True)
    if os.name != "nt":
        try:
            os.chmod(path, 0o700)
        except OSError:
            pass
    return path


class SessionLog:
    def __init__(self, home: Path) -> None:
        self.home = home
        self.sessions = home / "sessions"
        private_dir(home)
        private_dir(self.sessions)
        base = datetime.now().strftime("%Y-%m-%d_%H%M%S")
        name, n = base, 1
        while (self.sessions / name).exists():
            n += 1
            name = f"{base}-{n}"
        self.name = name
        self.dir = self.sessions / name
        private_dir(self.dir)
        private_dir(self.dir / "screenshots")
        self.started = tl.utc_now()
        self.lock = threading.Lock()
        self._logcat_bytes = 0
        self._f: dict[str, Any] = {}
        for fname in ("status.jsonl", "logcat.txt", "events.log"):
            self._f[fname] = open(self.dir / fname, "a", encoding="utf-8", buffering=1, newline="\n")
        write_lf(self.dir / "crash.txt", "(none)\n")
        self.update_latest()

    def update_latest(self) -> None:
        # Always write latest.txt (folder name). On Linux/macOS also a symlink.
        write_lf(self.sessions / "latest.txt", self.name + "\n")
        if os.name == "nt":
            return
        link = self.sessions / "latest"
        tmp = self.sessions / f".latest-{os.getpid()}"
        try:
            if tmp.is_symlink() or tmp.exists():
                tmp.unlink()
            os.symlink(self.name, tmp)  # relative target
            os.replace(tmp, link)
        except OSError:
            pass

    def _write(self, fname: str, text: str) -> None:
        with self.lock:
            f = self._f.get(fname)
            if f and not f.closed:
                f.write(text)

    def event(self, text: str, who: str = "companion") -> None:
        self._write("events.log", f"{now_utc()} [{who}] {text}\n")

    def status_line(self, status: dict[str, Any] | None, error: str | None = None) -> None:
        row: dict[str, Any] = {"host_ts": now_utc(), "status": status}
        if error:
            row["error"] = error
        self._write("status.jsonl", json.dumps(row, sort_keys=True) + "\n")
        if status is not None:
            atomic_write(self.dir / "status.json", json.dumps(status, indent=2, sort_keys=True) + "\n")

    def logcat_line(self, line: str) -> None:
        self._write("logcat.txt", line + "\n")
        self._logcat_bytes += len(line) + 1
        if self._logcat_bytes > LOGCAT_ROTATE_BYTES:
            with self.lock:
                f = self._f["logcat.txt"]
                f.close()
                try:
                    os.replace(self.dir / "logcat.txt", self.dir / "logcat.old.txt")
                except OSError:
                    pass
                self._f["logcat.txt"] = open(self.dir / "logcat.txt", "a", encoding="utf-8", buffering=1, newline="\n")
                self._logcat_bytes = 0

    def crash(self, text: str) -> None:
        atomic_write(self.dir / "crash.txt", text if text.strip() else "(none)\n")

    def screenshot(self, png: bytes) -> None:
        atomic_write(self.dir / "screenshots" / "latest.png", png)

    def summary(self, md: str) -> None:
        atomic_write(self.dir / "session.md", md)

    def meta(self, doc: dict[str, Any]) -> None:
        atomic_write(self.dir / "session.json", json.dumps(doc, indent=2, sort_keys=True) + "\n")

    def close(self) -> None:
        with self.lock:
            for f in self._f.values():
                try:
                    f.close()
                except Exception:
                    pass


# --------------------------------------------------------------------------
# Team link share (runs teamlink's own main() in a thread)
# --------------------------------------------------------------------------


class Share:
    def __init__(self, app: "App") -> None:
        self.app = app
        self.thread: threading.Thread | None = None
        self.stop_event = threading.Event()
        self.state: dict[str, Any] = {
            "running": False, "stopping": False, "mode": None, "gist_url": None, "gist_id": None,
            "ticks": 0, "error": None, "started": None, "ended": None, "out_dir": None, "messages": [],
        }

    def snapshot(self) -> dict[str, Any]:
        s = dict(self.state)
        s["messages"] = list(s["messages"])[-15:]
        return s

    def start(self, mode: str, screens: bool, interval: float) -> dict[str, Any]:
        if self.thread and self.thread.is_alive():
            raise ValueError("Team link share is already running")
        serial = self.app.serial
        be = self.app.backend
        if not be.mock and not serial:
            raise ValueError("No headset selected")
        if mode not in ("gist", "local"):
            raise ValueError("mode must be gist or local")
        interval = max(2.0, min(float(interval), 120.0))
        argv = ["--interval", str(interval)]
        if not screens:
            argv.append("--no-screens")
        if be.mock:
            argv.append("--mock")
        else:
            if not be.adb_path or not serial:
                raise ValueError("adb is not configured")
            argv += ["--adb", be.adb_path, "--serial", serial]
        out_dir = None
        if mode == "local":
            out_dir = self.app.session.dir / "teamlink-share"
            argv += ["--out", str(out_dir)]
        else:
            via, reason = tl.gist_available()
            if not via:
                raise ValueError(reason)
        self.stop_event = threading.Event()
        self.state = {
            "running": True, "stopping": False, "mode": mode, "gist_url": None, "gist_id": None,
            "ticks": 0, "error": None, "started": now_utc(), "ended": None,
            "out_dir": str(out_dir) if out_dir else None, "messages": [],
        }
        ev = self.stop_event

        def on_url(url: str, gid: str) -> None:
            self.state["gist_url"], self.state["gist_id"] = url, gid
            self.app.session.event(f"Team link gist created: {url}")

        def on_msg(level: str, text: str) -> None:
            self.state["messages"].append(f"{level}: {text}")
            if level == "error":
                self.state["error"] = text

        def on_tick(n: int, _snap: dict[str, Any]) -> None:
            self.state["ticks"] = n

        def run() -> None:
            code = 1
            try:
                code = tl.main(argv, stop_event=ev, on_url=on_url, on_message=on_msg, on_tick=on_tick)
            except SystemExit as exc:  # defensive
                code = int(exc.code or 0) if isinstance(exc.code, int) else 1
            except Exception as exc:
                self.state["error"] = str(exc)
            finally:
                self.state["running"] = False
                self.state["stopping"] = False
                self.state["ended"] = now_utc()
                if code not in (0, None) and not self.state["error"]:
                    self.state["error"] = f"Team link exited with code {code}"
                self.app.session.event(f"Team link share ended (exit {code})")

        self.app.session.event(f"Team link share started (mode={mode}, screens={screens}, every {interval:g}s)")
        self.thread = threading.Thread(target=run, name="teamlink-share", daemon=True)
        self.thread.start()
        return self.snapshot()

    def stop(self, wait: float = 0) -> dict[str, Any]:
        if self.thread and self.thread.is_alive():
            self.state["stopping"] = True
            self.stop_event.set()
            if wait:
                self.thread.join(wait)
        return self.snapshot()


# --------------------------------------------------------------------------
# App: state, workers, API
# --------------------------------------------------------------------------


class App:
    def __init__(self, backend: Any, home: Path, screen_interval: float = 5.0,
                 live_interval: float = 2.0, no_screens: bool = False, allow_protected: bool = False) -> None:
        self.backend = backend
        self.home = home
        self.allow_protected = allow_protected  # --allow-protected: let mutations run on a Quest 3 / 3S
        self.session = SessionLog(home)
        self.lock = threading.RLock()
        self.stop = threading.Event()
        self.token = secrets.token_urlsafe(24)
        self.url = ""
        self.live_interval = live_interval
        self.screen_interval = screen_interval
        self.no_screens = no_screens

        self.devices: list[dict[str, str]] = []
        self.serial: str | None = None
        self.device_error: str | None = None
        self.info: dict[str, Any] = {}
        self.info_at = 0.0
        self.info_dirty = True

        self.live_enabled = True
        self.live: dict[str, Any] = {"status": None, "error": "waiting for the first poll", "polled_at": None,
                                     "polled_utc": None, "events_tail": "", "crash": ""}
        self._on_sent_at = 0.0
        self._sent_on = False
        self._last_status_key: str | None = None
        self._last_status_write = 0.0
        self._seen_errors: set[str] = set()
        self._seen_headset_events: collections.deque[str] = collections.deque(maxlen=400)
        self._seen_set: set[str] = set()
        self._last_crash = ""
        self._live_tick = 0
        self.status_count = 0

        self.logcat_all = False
        self.logcat_enabled = True
        self.logcat_ring: collections.deque[tuple[int, str]] = collections.deque(maxlen=LOGCAT_RING)
        self.logcat_seq = 0
        self.logcat_src: LogcatSource | None = None
        self.logcat_key: tuple[str | None, bool] | None = None
        self.logcat_count = 0

        self.shot: dict[str, Any] = {"png": None, "utc": None, "w": None, "h": None}
        self._shot_lock = threading.Lock()
        self._shot_at = 0.0

        self.scrcpy_proc: subprocess.Popen[bytes] | None = None
        self.share = Share(self)
        self.events: collections.deque[str] = collections.deque(maxlen=200)
        self.threads: list[threading.Thread] = []
        self.server: ThreadingHTTPServer | None = None

    # ---- logging helpers ----
    def log(self, text: str) -> None:
        self.events.append(f"{now_utc()} {text}")
        self.session.event(text)

    # ---- device selection ----
    def adb_ready(self) -> bool:
        return bool(self.backend.adb_path)

    def current(self) -> str:
        if not self.serial:
            raise ApiError("No headset selected. Connect one (or use --mock) and pick it in the Device panel.", 409)
        return self.serial

    def refresh_devices(self) -> None:
        if not self.adb_ready():
            self.device_error = "adb not found. Install platform-tools or SideQuest, or set its path in the Device panel."
            self.devices = []
            return
        try:
            devs = self.backend.devices()
            self.device_error = None
        except Exception as exc:
            self.device_error = str(exc)
            devs = []
        with self.lock:
            changed = [d["serial"] for d in devs] != [d["serial"] for d in self.devices]
            self.devices = devs
            ready = [d for d in devs if d["state"] == "device"]
            if self.serial and not any(d["serial"] == self.serial for d in ready):
                if len(ready) == 1:
                    self._select(ready[0]["serial"])
                elif changed:
                    self.log(f"Selected headset {mask(self.serial)} is no longer connected")
            if not self.serial and len(ready) == 1:
                self._select(ready[0]["serial"])
            if changed:
                self.log("Devices: " + (", ".join(f"{mask(d['serial'])} {d['state']} {d['model']}".strip() for d in devs) or "none"))

    def _select(self, serial: str | None) -> None:
        if serial == self.serial:
            return
        self.serial = serial
        self.info = {}
        self.info_dirty = True
        self._sent_on = False
        self._on_sent_at = 0.0
        self.live.update({"status": None, "error": "waiting for the first poll"})
        self._last_status_key = None
        self.restart_logcat()
        if serial:
            self.log(f"Selected headset {mask(serial)}")

    def refresh_info(self) -> None:
        serial = self.serial
        if not serial:
            return
        try:
            self.info = self.backend.info(serial)
            self.info_at = time.monotonic()
            self.info_dirty = False
        except Exception as exc:
            self.info = {**self.info, "error": str(exc)}
            self.info_at = time.monotonic()

    # ---- workers ----
    def start_workers(self) -> None:
        for name, fn in (("devices", self._device_loop), ("live", self._live_loop),
                         ("logcat", self._logcat_loop), ("screen", self._screen_loop),
                         ("summary", self._summary_loop)):
            t = threading.Thread(target=self._guarded(fn), name=name, daemon=True)
            t.start()
            self.threads.append(t)

    def _guarded(self, fn: Callable[[], None]) -> Callable[[], None]:
        def run() -> None:
            try:
                fn()
            except Exception as exc:  # keep the app up; log the failure
                self.log(f"worker {fn.__name__} crashed: {exc}")
        return run

    def _device_loop(self) -> None:
        while not self.stop.is_set():
            self.refresh_devices()
            if self.serial and (self.info_dirty or time.monotonic() - self.info_at > 20):
                self.refresh_info()
            self.stop.wait(3.0)

    def _live_loop(self) -> None:
        while not self.stop.wait(self.live_interval):
            serial = self.serial
            if not serial or not self.live_enabled:
                continue
            self.poll_live(serial)

    def poll_live(self, serial: str) -> None:
        be = self.backend
        self._live_tick += 1
        try:
            now = time.monotonic()
            if now - self._on_sent_at > 30:
                be.broadcast(serial, tl.ACTION_ON)
                if not self._sent_on:
                    self.log("Sent TEAMLINK_ON to the headset")
                self._sent_on = True
                self._on_sent_at = now
                try:
                    be.broadcast(serial, tl.ACTION_SNAPSHOT)
                except Exception:
                    pass
            raw = be.pull(serial, tl.STATUS_REMOTE)
            status, err = tl.parse_status(raw)
            polled = now_utc()
            with self.lock:
                self.live.update({"status": status, "error": err, "polled_at": time.monotonic(), "polled_utc": polled})
            self._record_status(status, err)
            if self._live_tick % 3 == 1:
                raw_ev = be.pull(serial, tl.EVENTS_REMOTE, tail=tl.EVENTS_TAIL_BYTES)
                raw_cr = be.pull(serial, tl.CRASH_REMOTE)
                ev = tl.events_tail(raw_ev)
                crash = raw_cr.decode("utf-8-sig", "replace") if raw_cr else ""
                self.live.update({"events_tail": ev, "crash": crash})
                self._record_headset_events(ev)
                if crash.strip() and crash != self._last_crash:
                    self._last_crash = crash
                    self.session.crash(crash)
                    self.log("CRASH reported by the app (see crash.txt)")
        except Exception as exc:
            msg = str(exc)
            if self.live.get("error") != msg:
                self.log(f"live poll failed: {msg}")
            self.live.update({"status": None, "error": msg, "polled_at": time.monotonic(), "polled_utc": now_utc()})

    def _record_status(self, status: dict[str, Any] | None, err: str | None) -> None:
        if status is None:
            key = "ERR:" + (err or "")
            if key != self._last_status_key:
                self._last_status_key = key
                self.session.status_line(None, err)
            return
        body = {k: v for k, v in status.items() if k != "ts"}
        key = json.dumps(body, sort_keys=True)
        now = time.monotonic()
        if key != self._last_status_key or now - self._last_status_write > 30:
            self._last_status_key = key
            self._last_status_write = now
            self.status_count += 1
            self.session.status_line(status)
        for e in status.get("errors") or []:
            sig = json.dumps(e, sort_keys=True)
            if sig not in self._seen_errors:
                self._seen_errors.add(sig)
                if isinstance(e, dict):
                    self.log(f"APP ERROR {e.get('level', 'error')}: {e.get('message', e)}")
                else:
                    self.log(f"APP ERROR: {e}")

    def _record_headset_events(self, tail: str) -> None:
        for line in tail.splitlines():
            if line and line not in self._seen_set:
                self._seen_set.add(line)
                self._seen_headset_events.append(line)
                if len(self._seen_set) > 800:
                    self._seen_set = set(self._seen_headset_events)
                self.session.event(line, who="headset")

    def restart_logcat(self) -> None:
        src = self.logcat_src
        if src:
            src.close()

    def _logcat_loop(self) -> None:
        while not self.stop.is_set():
            serial, all_tags = self.serial, self.logcat_all
            if not serial or not self.logcat_enabled:
                self.stop.wait(0.5)
                continue
            key = (serial, all_tags)
            try:
                src = self.backend.open_logcat(serial, all_tags)
            except Exception as exc:
                self.log(f"logcat could not start: {exc}")
                self.stop.wait(3.0)
                continue
            self.logcat_src = src
            self.logcat_key = key
            self.session.logcat_line(f"--- logcat started ({'all tags' if all_tags else 'QDisplay + Input + InputDevice'}) {now_utc()} ---")
            try:
                for line in src.lines():
                    if self.stop.is_set() or (self.serial, self.logcat_all) != key or not self.logcat_enabled:
                        break
                    self._add_logcat(line)
            except Exception as exc:
                self.log(f"logcat stream error: {exc}")
            finally:
                src.close()
                self.logcat_src = None
            self.stop.wait(1.0)

    def _add_logcat(self, line: str) -> None:
        with self.lock:
            self.logcat_seq += 1
            self.logcat_count += 1
            self.logcat_ring.append((self.logcat_seq, line))
        self.session.logcat_line(line)

    def _screen_loop(self) -> None:
        while not self.stop.wait(max(1.0, self.screen_interval)):
            if self.no_screens or not self.serial:
                continue
            try:
                self.capture_screen()
            except Exception as exc:
                self.log(f"screenshot failed: {exc}")

    def capture_screen(self, min_gap: float = 0.0) -> bool:
        serial = self.current()
        with self._shot_lock:
            if min_gap and time.monotonic() - self._shot_at < min_gap:
                return False
            png = self.backend.screenshot(serial)
            self._shot_at = time.monotonic()
            if not png:
                return False
            size = png_size(png) or (None, None)
            self.shot = {"png": png, "utc": now_utc(), "w": size[0], "h": size[1]}
            self.session.screenshot(png)
            return True

    def _summary_loop(self) -> None:
        while not self.stop.wait(5.0):
            self.write_summary()

    # ---- session.md ----
    def write_summary(self, final: bool = False) -> None:
        try:
            self.session.summary(self.build_summary(final))
        except Exception as exc:
            self.log(f"could not write session.md: {exc}")

    def build_summary(self, final: bool = False) -> str:
        utc, local = tl.display_times()
        s_utc, s_local = tl.display_times(self.session.started)
        st = self.live.get("status") or {}
        inp = st.get("input") if isinstance(st.get("input"), dict) else {}
        dev = st.get("device")
        dev_s = dev.get("model") if isinstance(dev, dict) else (dev or "?")
        gps = st.get("connected_gamepads") or []
        gp = ", ".join((g.get("name") if isinstance(g, dict) else str(g)) for g in gps) or "(none)"
        info = self.info or {}
        batt = info.get("battery") or {}
        app = info.get("app") or {}
        age = self.live_age()
        lines = [
            "# QDisplay companion session",
            "",
            f"- Session folder: `{self.session.dir}`",
            f"- Started: {s_local}  /  {s_utc}",
            f"- Updated: {local}  /  {utc}" + ("  (session ended)" if final else ""),
            f"- Companion: v{__version__}" + ("  (**MOCK** data, no real headset)" if self.backend.mock else ""),
            f"- adb: {self.backend.adb_path or 'not found'}",
            "",
            "## Device",
            "",
        ]
        if self.serial:
            lines += [
                f"- Headset: {info.get('model') or '?'} ({mask(self.serial)})",
                f"- OS build: {info.get('os_build') or '?'}  (Android {info.get('android') or '?'})",
                f"- Battery: {batt.get('level', '?')}% {batt.get('status', '')}".rstrip(),
                f"- QDisplay installed: {app.get('installed', '?')}  version: {app.get('version') or '-'}",
            ]
        else:
            lines.append(f"- No headset selected. {self.device_error or ''}".rstrip())
        lines += ["", "## Live app state", ""]
        if not self.serial:
            lines.append("(no headset)")
        elif st:
            lines += [
                f"- Freshness: {'STALE' if age is None or age > STATUS_STALE_S else 'live'}"
                + (f" (headset timestamp {age:.0f}s old)" if age is not None else ""),
                f"- App version: {st.get('app_version', '?')}",
                f"- Device: {dev_s}",
                f"- Screen: {st.get('screen', '?')}",
                f"- Focused element: {st.get('focused_element', '?')}",
                f"- Theme: {st.get('theme', '?')}",
                f"- Active input: {inp.get('active_source', '?')}",
                f"- Gamepads: {gp}",
            ]
        else:
            lines.append(f"- No status: {self.live.get('error') or 'not polled yet'}")
        lines += ["", "## Last inputs (newest last)", ""]
        li = st.get("last_inputs") or []
        if not li:
            lines.append("(none)")
        for item in li[-15:]:
            if isinstance(item, dict):
                lines.append(
                    f"- {item.get('ts', '?')}  {item.get('source', '?')}  {item.get('device_name', '')}  "
                    f"{item.get('keycode_or_gesture', '?')}  {item.get('action', '?')}"
                )
            else:
                lines.append(f"- {item}")
        lines += ["", "## Errors", ""]
        errs = st.get("errors") or []
        if not errs:
            lines.append("(none)")
        for e in errs:
            lines.append(f"- {e.get('ts', '?')}  {e.get('level', 'error')}: {e.get('message', e)}" if isinstance(e, dict) else f"- {e}")
        crash = self.live.get("crash") or ""
        lines += ["", "## Crash", ""]
        if crash.strip():
            lines += ["```", crash.strip()[:4000], "```"]
        else:
            lines.append("(none)")
        sh = self.share.snapshot()
        lines += ["", "## Team link share", ""]
        if sh["running"] or sh["gist_url"] or sh["out_dir"]:
            lines.append(f"- Running: {sh['running']}  mode: {sh['mode']}  uploads: {sh['ticks']}")
            if sh["gist_url"]:
                lines.append(f"- Gist: {sh['gist_url']}  (secret = unlisted, not private; delete it after the session)")
            if sh["out_dir"]:
                lines.append(f"- Local copy: {sh['out_dir']}")
            if sh["error"]:
                lines.append(f"- Last error: {sh['error']}")
        else:
            lines.append("(not sharing)")
        lines += [
            "", "## Counters", "",
            f"- Status changes recorded: {self.status_count}",
            f"- Logcat lines: {self.logcat_count}  (mode: {'all tags' if self.logcat_all else 'QDisplay + Input + InputDevice'})",
            f"- Screenshot: {self.shot['utc'] or 'none yet'}" + (f" ({self.shot['w']}x{self.shot['h']})" if self.shot["w"] else ""),
            "", "## Recent companion events", "",
        ]
        recent = list(self.events)[-15:]
        lines += [f"- {e}" for e in recent] or ["(none)"]
        lines += [
            "", "## Files in this folder", "",
            "- `status.jsonl` one JSON object per change: {host_ts, status}",
            "- `status.json` latest app status",
            "- `logcat.txt` filtered (or all-tags) logcat",
            "- `events.log` companion + headset events",
            "- `crash.txt` last crash text, or (none)",
            "- `screenshots/latest.png` latest screen capture",
            "",
        ]
        return "\n".join(lines)

    def live_age(self) -> float | None:
        ts = (self.live.get("status") or {}).get("ts")
        if not ts:
            return None
        try:
            dt = datetime.fromisoformat(str(ts).replace("Z", "+00:00"))
            if dt.tzinfo is None:
                dt = dt.replace(tzinfo=timezone.utc)
            return max(0.0, (datetime.now(timezone.utc) - dt).total_seconds())
        except ValueError:
            return None

    # ---- API: GET ----
    def public_devices(self) -> list[dict[str, Any]]:
        return [
            {"key": key_of(d["serial"]), "hint": mask(d["serial"]), "state": d["state"], "model": d.get("model", ""),
             "wifi": ":" in d["serial"], "selected": d["serial"] == self.serial,
             "kind": self.kind_of(d["serial"]), "protected": is_protected_kind(self.kind_of(d["serial"]))}
            for d in self.devices
        ]

    def get_state(self, q: dict[str, str]) -> dict[str, Any]:
        s = {k: v for k, v in self.shot.items() if k != "png"}
        return {
            "version": __version__, "mock": self.backend.mock, "platform": sys.platform,
            "adb": {"path": self.backend.adb_path, "found": self.adb_ready(),
                    "candidates": [str(c) for c in tl.adb_candidates()][:12]},
            "devices": self.public_devices(), "device_error": self.device_error,
            "selected": key_of(self.serial) if self.serial else None,
            "info": self.info, "live_enabled": self.live_enabled,
            "logcat": {"all": self.logcat_all, "enabled": self.logcat_enabled, "seq": self.logcat_seq},
            "screenshot": s, "scrcpy": self.scrcpy_state(), "teamlink": self.share.snapshot(),
            "session": {"name": self.session.name, "dir": str(self.session.dir), "sessions": str(self.session.sessions)},
            "gh": tl.gist_available()[0], "events": list(self.events)[-30:],
            "apk_folder": str(self.default_apk_folder()), "now_utc": now_utc(),
            "allow_protected": self.allow_protected, "data_dir": str(self.home),
        }

    def get_devices(self, q: dict[str, str]) -> dict[str, Any]:
        self.refresh_devices()
        return {"ok": True, "devices": self.public_devices(), "error": self.device_error}

    def get_device(self, q: dict[str, str]) -> dict[str, Any]:
        self.current()
        self.refresh_info()
        return {"ok": True, "info": self.info, "serial_hint": mask(self.serial or "")}

    def get_wifi_ip(self, q: dict[str, str]) -> dict[str, Any]:
        ip = self.backend.wifi_ip(self.current())
        return {"ok": True, "ip": ip}

    def default_apk_folder(self) -> Path:
        for cand in (REPO_ROOT / "artifacts", self.home / "apks", user_downloads_dir()):
            if cand.is_dir():
                return cand
        return self.home / "apks"

    def list_apks(self, folder: Path) -> list[dict[str, Any]]:
        out = []
        try:
            if folder.is_dir():
                for p in folder.iterdir():
                    if p.is_file() and p.suffix.lower() == ".apk":
                        stt = p.stat()
                        out.append({"name": p.name, "path": str(p), "size": stt.st_size,
                                    "mtime": datetime.fromtimestamp(stt.st_mtime, timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ"),
                                    "_m": stt.st_mtime})
        except (OSError, ValueError) as exc:
            raise ApiError(f"cannot read that folder: {exc.__class__.__name__}", 400)
        out.sort(key=lambda x: x["_m"], reverse=True)
        for o in out:
            o.pop("_m")
        return out[:60]

    def get_apks(self, q: dict[str, str]) -> dict[str, Any]:
        folder = Path(clean_path(q.get("folder")) or self.default_apk_folder()).expanduser()
        apks = self.list_apks(folder)
        return {"ok": True, "folder": str(folder), "exists": folder.is_dir(), "apks": apks}

    def get_live(self, q: dict[str, str]) -> dict[str, Any]:
        age = self.live_age()
        return {
            "ok": True, "enabled": self.live_enabled, "status": self.live.get("status"), "error": self.live.get("error"),
            "polled_utc": self.live.get("polled_utc"), "age_s": age,
            "stale": age is None or age > STATUS_STALE_S, "events_tail": self.live.get("events_tail", ""),
            "crash": self.live.get("crash", ""), "selected": bool(self.serial),
        }

    def get_logcat(self, q: dict[str, str]) -> dict[str, Any]:
        since = to_int(q.get("since"), "since", 0, 0, 2**62)
        with self.lock:
            lines = [[n, l] for n, l in self.logcat_ring if n > since]
            seq = self.logcat_seq
        if len(lines) > 800:
            lines = lines[-800:]
        return {"ok": True, "seq": seq, "lines": lines, "all": self.logcat_all, "enabled": self.logcat_enabled}

    def get_screenshot(self, q: dict[str, str]) -> tuple[bytes, str] | dict[str, Any]:
        if q.get("fresh") == "1":
            self.capture_screen(min_gap=1.0)
        png = self.shot.get("png")
        if not png:
            raise ApiError("No screenshot yet", 404)
        return png, "image/png"

    def scrcpy_state(self) -> dict[str, Any]:
        path = find_scrcpy()
        running = bool(self.scrcpy_proc and self.scrcpy_proc.poll() is None)
        return {"path": path, "available": bool(path), "running": running}

    def get_teamlink(self, q: dict[str, str]) -> dict[str, Any]:
        return {"ok": True, "teamlink": self.share.snapshot(), "gh": tl.gist_available()[0],
                "gh_hint": tl.gist_available()[1]}

    def get_sessions(self, q: dict[str, str]) -> dict[str, Any]:
        names = sorted((d.name for d in self.session.sessions.iterdir()
                        if d.is_dir() and not d.is_symlink() and re.match(r"^\d{4}-\d{2}-\d{2}_\d{6}", d.name)),
                       reverse=True)
        return {"ok": True, "sessions": names[:50], "current": self.session.name, "dir": str(self.session.sessions)}

    def get_session(self, q: dict[str, str]) -> tuple[bytes, str]:
        self.write_summary()
        return (self.session.dir / "session.md").read_bytes(), "text/markdown; charset=utf-8"

    def get_file(self, q: dict[str, str]) -> tuple[bytes, str]:
        name = q.get("name", "")
        if name not in ("status.jsonl", "status.json", "logcat.txt", "events.log", "crash.txt", "session.md", "session.json"):
            raise ApiError("unknown file", 400)
        tail = to_int(q.get("tail"), "tail", 200, 1, 5000)
        path = self.session.dir / name
        if not path.is_file():
            return b"(not written yet)\n", "text/plain; charset=utf-8"
        data = path.read_bytes()[-2_000_000:].decode("utf-8", "replace").splitlines()
        return ("\n".join(data[-tail:]) + "\n").encode("utf-8"), "text/plain; charset=utf-8"

    # ---- API: POST ----
    def post_adb(self, body: dict[str, Any]) -> dict[str, Any]:
        path = clean_path(body.get("path"))
        if self.backend.mock:
            self.backend.set_adb(path or None)
            return {"ok": True, "path": self.backend.adb_path}
        found = tl.find_adb(path or None)
        if not found:
            raise ApiError("adb not found" + (f" at {path}" if path else ""), 404)
        try:  # make sure it really is adb before accepting it
            probe = subprocess.run([found, "version"], stdout=subprocess.PIPE, stderr=subprocess.STDOUT, timeout=15,
                                   **tl.popen_kwargs())
            ok = probe.returncode == 0 and b"Android Debug Bridge" in probe.stdout
        except (OSError, subprocess.SubprocessError):
            ok = False
        if not ok:
            raise ApiError(f"`{Path(found).name} version` did not look like adb; not using it", 400)
        self.backend.set_adb(found)
        self.log(f"adb set to {found}")
        self.refresh_devices()
        return {"ok": True, "path": found}

    def post_select(self, body: dict[str, Any]) -> dict[str, Any]:
        key = str(body.get("key") or "")
        for d in self.devices:
            if key_of(d["serial"]) == key:
                if d["state"] != "device":
                    raise ApiError(f"that device is {d['state']}; accept the prompt in the headset", 409)
                self._select(d["serial"])
                self.refresh_info()
                return {"ok": True}
        raise ApiError("unknown device", 404)

    def _result(self, label: str, ok_msg: tuple[bool, str]) -> dict[str, Any]:
        ok, msg = ok_msg
        self.log(f"{label}: {'ok' if ok else 'FAILED'}" + (f" - {msg.splitlines()[-1]}" if msg else ""))
        return {"ok": ok, "message": msg}

    def post_wifi_tcpip(self, body: dict[str, Any]) -> dict[str, Any]:
        port = to_int(body.get("port"), "port", 5555, 1024, 65535)
        return self._result(f"adb tcpip {port}", self.backend.tcpip(self.current(), port))

    def post_wifi_connect(self, body: dict[str, Any]) -> dict[str, Any]:
        addr = str(body.get("addr") or "").strip()
        if ":" not in addr and addr:
            addr += ":5555"
        if not valid_addr(addr):
            raise ApiError("enter an IP address like 192.168.1.50 or 192.168.1.50:5555 (port 1-65535)")
        res = self._result(f"adb connect {addr}", self.backend.connect(addr))
        self.refresh_devices()
        return res

    def post_wifi_disconnect(self, body: dict[str, Any]) -> dict[str, Any]:
        addr = str(body.get("addr") or "").strip()
        if ":" not in addr and addr:
            addr += ":5555"
        if not valid_addr(addr):
            raise ApiError("bad address")
        res = self._result(f"adb disconnect {addr}", self.backend.disconnect(addr))
        self.refresh_devices()
        return res

    def post_wifi_pair(self, body: dict[str, Any]) -> dict[str, Any]:
        addr, code = str(body.get("addr") or "").strip(), str(body.get("code") or "").strip()
        if not valid_addr(addr) or ":" not in addr:
            raise ApiError("pairing needs IP:PORT from the headset's pairing dialog")
        if not ascii_digits(code, 6):
            raise ApiError("pairing code is 6 digits")
        return self._result(f"adb pair {addr}", self.backend.pair(addr, code))

    # ---- shared core: protection, manifest-aware install, settings, recovery, logs ----
    def kind_of(self, serial: str) -> str:
        """quest2 / quest3 / quest3s / questpro / other, from `adb devices -l` plus getprop."""
        model = next((d.get("model", "") for d in self.devices if d["serial"] == serial), "")
        device = ""
        if serial == self.serial and self.info:
            model = model or str(self.info.get("model") or "")
            device = str(self.info.get("device") or "")
        return classify_headset(model=model, device=device)

    def _mutable(self) -> str:
        """The selected serial, unless it is a protected Quest 3-family headset (and no --allow-protected)."""
        serial = self.current()
        kind = self.kind_of(serial)
        if is_protected_kind(kind) and not self.allow_protected:
            raise ApiError(
                f"This is a Quest 3-family headset ({kind}); changes are refused by default. "
                "Restart the companion with --allow-protected to change it.", 403)
        return serial

    def _runner(self) -> GuardedRunner:
        try:
            return self.backend.core_runner()
        except tl.AdbError as exc:
            raise ApiError(str(exc), 502)

    def _mgr(self) -> ApkManager:
        ser = self.serial or ""

        def log(msg: str) -> None:  # session logs never carry a full serial
            self.log(msg.replace(ser, mask(ser)) if ser else msg)
        return ApkManager(self._runner(), archive_dir=self.home / "apk-archive", log=log)

    def _core(self, fn: Callable[[], Any]) -> Any:
        """Run a core operation; a bad or unverified request becomes 422, an adb failure 502."""
        try:
            return fn()
        except (ManifestError, AxmlError, SettingsError) as exc:
            raise ApiError(str(exc), 422)
        except CoreAdbError as exc:
            raise ApiError(str(exc), 502)

    def _op(self, text: str) -> None:
        self.log(text)
        try:
            log_operation(text, path=self.home / "operations.log")
        except OSError:
            pass

    def _package(self, body: dict[str, Any]) -> str:
        """`app` (home|qui|monitor) or an explicit allow-listed `package`; default home."""
        if body.get("package"):
            pkg = str(body["package"])
            if pkg not in core_const.OUR_PACKAGES:
                raise ApiError("package must be one of: " + ", ".join(core_const.OUR_PACKAGES))
            return pkg
        key = str(body.get("app") or "home")
        if key not in core_const.APP_KEYS:
            raise ApiError("app must be one of: " + ", ".join(core_const.APP_KEYS))
        return core_const.APP_KEYS[key]

    def get_apps(self, q: dict[str, str]) -> dict[str, Any]:
        serial = self.current()
        mgr = self._mgr()
        runner = mgr.runner

        def gather() -> dict[str, Any]:
            installed = mgr.installed_ours(serial)
            manifest = resolve_manifest(clean_path(q.get("manifest")) or None, None, self.home / "releases.json")
            archives = []
            for pkg in core_const.OUR_PACKAGES:
                for apk, ident, digest in mgr.list_archives(pkg):
                    archives.append({"package": pkg, "versionCode": ident.version_code,
                                     "versionName": ident.version_name, "file": apk.name, "sha256": digest})
            signing = core_signing.compare_installed_signatures(runner, serial)
            return {
                "packages": [{"package": k, "app": core_const.PACKAGE_TO_KEY[k], "installed": v.installed,
                              "versionCode": v.version_code, "versionName": v.version_name}
                             for k, v in installed.items()],
                "archive": archives,
                "manifest": None if manifest is None else {
                    "path": str(manifest.path),
                    "releases": [{"app": r.app_key, "package": r.package, "versionCode": r.version_code,
                                  "versionName": r.version_name, "file": r.file, "channel": r.channel}
                                 for r in manifest.all_releases()]},
                "signing": {"mismatch": signing.mismatch, "message": signing.message},
                "kind": self.kind_of(serial), "allow_protected": self.allow_protected,
            }
        return self._core(gather)

    def _install_result(self, plan: Any, label: str) -> dict[str, Any]:
        self._op(f"{label}: ok [{plan.verification}] {plan.identity.label()}")
        res: dict[str, Any] = {"ok": True, "message": f"{plan.action}: {plan.identity.label()}", "action": plan.action,
                               "verification": plan.verification, "package": plan.identity.package,
                               "versionCode": plan.identity.version_code, "versionName": plan.identity.version_name,
                               "notes": plan.notes}
        try:
            report = core_signing.compare_installed_signatures(self._runner(), self.current())
            if report.mismatch:
                res["signing_warning"] = report.message
        except Exception:  # advisory only
            pass
        self.info_dirty = True
        self.refresh_info()
        return res

    def post_update(self, body: dict[str, Any]) -> dict[str, Any]:
        """Install the latest (or a given versionCode) release listed in a releases manifest."""
        serial = self._mutable()
        pkg = self._package(body)
        mpath = clean_path(body.get("manifest")) or None
        vc = to_int(body.get("version_code"), "version_code", -1, -1, 2**31 - 1)
        down = to_bool(body.get("allow_downgrade"), "allow_downgrade")

        def go() -> Any:
            manifest = resolve_manifest(mpath, None, self.home / "releases.json")
            if manifest is None:
                raise ManifestError("no releases manifest: pass `manifest` or put one at ~/QDisplay/releases.json")
            return self._mgr().install_from_manifest(manifest, pkg, serial=serial,
                                                     version_code=None if vc < 0 else vc, allow_downgrade=down)
        plan = self._core(go)
        return self._install_result(plan, f"update {core_const.PACKAGE_TO_KEY[pkg]}")

    def post_rollback(self, body: dict[str, Any]) -> dict[str, Any]:
        """Reinstall an archived APK with `adb install -r -d` (a downgrade)."""
        serial = self._mutable()
        pkg = self._package(body)
        if body.get("confirm") != f"rollback {pkg}":
            raise ApiError(f"confirm required: send confirm='rollback {pkg}' (downgrades can fail across signing "
                           "keys, and uninstalling to force one wipes app data)", 428)
        vc = to_int(body.get("version_code"), "version_code", -1, -1, 2**31 - 1)
        plan = self._core(lambda: self._mgr().rollback(pkg, serial=serial, version_code=None if vc < 0 else vc))
        return self._install_result(plan, "adb install -r -d (rollback)")

    def post_settings_backup(self, body: dict[str, Any]) -> dict[str, Any]:
        serial = self.current()
        pkg = self._package(body)
        store = SettingsStore(self._runner(), backup_dir=self.home / "settings-backups", package=pkg)
        r = self._core(lambda: store.backup(serial))
        self._op(f"settings backup {core_const.PACKAGE_TO_KEY[pkg]}: {'ok' if r.ok else 'FAILED'} ({r.source})")
        return {"ok": r.ok, "message": r.message, "source": r.source, "file": str(r.path) if r.path else None,
                "stripped_secret_keys": len(r.stripped_keys)}

    def post_settings_restore(self, body: dict[str, Any]) -> dict[str, Any]:
        serial = self._mutable()
        pkg = self._package(body)
        src = Path(clean_path(body.get("file"))).expanduser()
        if not src.is_file() or src.suffix.lower() != ".json":
            raise ApiError("file must be an existing settings .json file", 400)
        stage = self.home / "tmp"
        store = SettingsStore(self._runner(), backup_dir=self.home / "settings-backups", package=pkg)
        try:
            r = self._core(lambda: store.restore(serial, src, stage_dir=stage))
        finally:
            shutil.rmtree(stage, ignore_errors=True)
        self._op(f"settings restore {core_const.PACKAGE_TO_KEY[pkg]} staged (confirm on headset)")
        return {"ok": r.ok, "message": r.message, "source": r.source, "stripped_secret_keys": len(r.stripped_keys),
                "confirm_on_headset": True}

    def get_settings_backups(self, q: dict[str, str]) -> dict[str, Any]:
        folder = self.home / "settings-backups"
        files = []
        if folder.is_dir():
            for f in sorted(folder.glob("*.json"), key=lambda x: x.stat().st_mtime, reverse=True)[:50]:
                files.append({"name": f.name, "path": str(f), "size": f.stat().st_size})
        return {"ok": True, "dir": str(folder), "files": files}

    def post_logs_pull(self, body: dict[str, Any]) -> dict[str, Any]:
        serial = self.current()
        bug = to_bool(body.get("bugreport"), "bugreport")
        pull = self._core(lambda: collect_logs(self._runner(), serial, dest_root=self.home / "device-logs",
                                              include_bugreport=bug))
        self._op(f"logs pulled to {pull.folder}")
        return {"ok": True, "folder": str(pull.folder), "files": [f.name for f in pull.files], "notes": pull.notes}

    def post_recover(self, body: dict[str, Any]) -> dict[str, Any]:
        """Uninstall our three apps and make sure the stock home is enabled. Needs the phrase RECOVER."""
        serial = self._mutable()
        if body.get("confirm") != core_recovery.CONFIRM_PHRASE:
            raise ApiError(f"confirm required: send confirm='{core_recovery.CONFIRM_PHRASE}'", 428)
        report = self._core(lambda: core_recovery.recover_stock_home(
            self._runner(), serial, confirm=body["confirm"], manager=self._mgr()))
        self._op(f"recovery: {'ok' if report.ok else 'FAILED'}")
        self.info_dirty = True
        self.refresh_info()
        return {"ok": report.ok, "message": "recovery finished" if report.ok else "recovery had failures",
                "steps": [{"title": s.title, "ok": s.ok, "detail": s.detail} for s in report.steps]}

    def get_stream(self, q: dict[str, str]) -> dict[str, Any]:
        """Video-sender status (stub for now). The canonical spec is docs/qdmp-protocol.md."""
        from qdisplay_core.video import protocol as qdmp

        return {"ok": True, "sender": "stub (the GStreamer VideoSender is not built yet)",
                "tcp_port": qdmp.TCP_PORT, "discovery_udp_port": qdmp.DISCOVERY_UDP_PORT, "mdns": qdmp.MDNS_TYPE,
                "spec": "docs/qdmp-protocol.md", "reverse": f"tcp:{qdmp.TCP_PORT}"}

    def post_stream_reverse(self, body: dict[str, Any]) -> dict[str, Any]:
        """`adb reverse tcp:PORT tcp:PORT` for the USB path; safe to repeat (checks `reverse --list` first)."""
        from qdisplay_core.video import protocol as qdmp

        serial = self.current()
        port = to_int(body.get("port"), "port", qdmp.TCP_PORT, 1024, 65535)
        runner = self._runner()
        if to_bool(body.get("remove"), "remove"):
            remove_adb_reverse(runner, serial, port)
            self._op(f"adb reverse --remove tcp:{port}")
            return {"ok": True, "message": f"removed tcp:{port}", "added": False}
        added = self._core(lambda: ensure_adb_reverse(runner, serial, port))
        self._op(f"adb reverse tcp:{port} ({'added' if added else 'already set'})")
        return {"ok": True, "added": added, "message": f"tcp:{port} -> tcp:{port} " + ("set" if added else "was already set")}

    def _do_install(self, path: Path, manifest: str | None = None, allow_unverified: bool = False,
                    allow_downgrade: bool = False) -> dict[str, Any]:
        serial = self._mutable()
        try:
            if not path.is_file() or path.suffix.lower() != ".apk":
                raise ApiError("not an .apk file", 400)
            with open(path, "rb") as f:
                if f.read(2) != b"PK":
                    raise ApiError("that file is not a valid APK (zip) file", 400)
        except (OSError, ValueError) as exc:
            raise ApiError(f"cannot read that file: {exc.__class__.__name__}", 400)
        mgr = self._mgr()

        def go() -> Any:
            return mgr.install(path, serial=serial, manifest=resolve_manifest(manifest, path, self.home / "releases.json"),
                               allow_unverified=allow_unverified, allow_downgrade=allow_downgrade)
        plan = self._core(go)
        return self._install_result(plan, f"adb install -r{' -d' if plan.action == 'downgrade' else ''} {path.name}")

    def post_install(self, body: dict[str, Any]) -> dict[str, Any]:
        if body.get("latest_in"):
            apks = self.list_apks(Path(clean_path(body["latest_in"])).expanduser())
            if not apks:
                raise ApiError("no .apk files in that folder", 404)
            path = Path(apks[0]["path"])
        else:
            path = Path(clean_path(body.get("path"))).expanduser()
        res = self._do_install(path, clean_path(body.get("manifest")) or None,
                               to_bool(body.get("allow_unverified"), "allow_unverified"),
                               to_bool(body.get("allow_downgrade"), "allow_downgrade"))
        res["file"] = path.name
        return res

    def post_install_upload(self, body: dict[str, Any], h: "Handler") -> dict[str, Any]:
        if "chunked" in (h.headers.get("Transfer-Encoding") or "").lower():
            raise ApiError("chunked uploads are not supported; send a Content-Length header", 411)
        length = to_int(h.headers.get("Content-Length"), "Content-Length", 0, 0, MAX_UPLOAD)
        if length < 4:
            raise ApiError("upload must be an .apk of 4 bytes - 600 MB", 400)
        name = re.sub(r"[^A-Za-z0-9._-]", "_", Path(h.headers.get("X-Filename") or "upload.apk").name) or "upload.apk"
        if not name.lower().endswith(".apk"):
            raise ApiError("file name must end in .apk")
        if name.split(".")[0].upper() in _WIN_RESERVED:  # CON.apk, NUL.apk ... are devices on Windows
            name = "upload-" + name
        first = h.rfile.read(min(1 << 20, length))
        if not first.startswith(b"PK"):  # validate before anything touches the disk
            raise ApiError("that file is not a valid APK (zip) file", 400)
        updir = private_dir(self.home / "uploads")
        dest, part = updir / name, updir / (name + ".part")
        left = length - len(first)
        try:
            with open(part, "wb") as f:
                f.write(first)
                while left > 0:
                    chunk = h.rfile.read(min(1 << 20, left))
                    if not chunk:
                        break
                    f.write(chunk)
                    left -= len(chunk)
            if left:
                raise ApiError("upload was cut short")
            os.replace(part, dest)
        finally:
            if part.exists():
                try:
                    part.unlink()
                except OSError:
                    pass
        self.prune_uploads(updir, keep=dest)
        flag = lambda name: to_bool(h.headers.get(name), name)  # noqa: E731
        res = self._do_install(dest, None, flag("X-Allow-Unverified"), flag("X-Allow-Downgrade"))
        res["file"] = name
        return res

    @staticmethod
    def prune_uploads(updir: Path, keep: Path, max_files: int = 8, max_bytes: int = 1 << 30) -> None:
        """Keep ~/QDisplay/uploads small: newest files only, under a size cap."""
        try:
            files = sorted((f for f in updir.glob("*.apk") if f.is_file()), key=lambda f: f.stat().st_mtime, reverse=True)
            files = [keep] + [f for f in files if f != keep]  # the file just uploaded always counts first
            total = 0
            for i, f in enumerate(files):
                total += f.stat().st_size
                if f != keep and (i >= max_files or total > max_bytes):
                    f.unlink()
        except OSError:
            pass

    def post_uninstall(self, body: dict[str, Any]) -> dict[str, Any]:
        pkg = self._package(body)
        if body.get("confirm") != f"uninstall {pkg}":
            raise ApiError(f"confirm required: send confirm='uninstall {pkg}'", 428)
        serial = self._mutable()
        if pkg != PACKAGE:  # Q-UI / Monitor go through the core (still allow-listed)
            text = self._core(lambda: self._mgr().uninstall(serial, pkg))
            self._op(f"adb uninstall {pkg}: ok")
            self.info_dirty = True
            return {"ok": True, "message": text or "Success"}
        res = self._result("adb uninstall", self.backend.uninstall(serial))
        self.info_dirty = True
        self.refresh_info()
        return res

    def post_cleardata(self, body: dict[str, Any]) -> dict[str, Any]:
        if body.get("confirm") != f"clear data {PACKAGE}":
            raise ApiError(f"confirm required: send confirm='clear data {PACKAGE}'", 428)
        return self._result("pm clear", self.backend.clear_data(self._mutable()))

    def post_launch(self, body: dict[str, Any]) -> dict[str, Any]:
        return self._result("launch QDisplay", self.backend.launch(self._mutable()))

    def post_monitor(self, body: dict[str, Any]) -> dict[str, Any]:
        """Start the Monitor APK if it is installed; otherwise say so and offer an install."""
        serial = self._mutable()
        overrides: dict[str, str] = {}
        extras = body.get("extras") if isinstance(body.get("extras"), dict) else {}
        from qdisplay_core.constants import MONITOR_EXTRA_VALUES, MONITOR_LAUNCH_COMPONENT, MONITOR_PACKAGE
        for key in MONITOR_EXTRA_VALUES:
            raw = extras.get(key, body.get(key))
            if raw not in (None, ""):
                overrides[key] = str(raw)
        try:
            result = launch_monitor(self._runner(), serial, extras=overrides or None)
        except ValueError as exc:
            raise ApiError(str(exc), 422) from exc
        if result.ok and hasattr(self.backend, "screen"):
            self.backend.screen = "monitor"
            note = getattr(self.backend, "_note", None)
            if callable(note):
                note("monitor")
        if not result.installed:
            return {
                "ok": False,
                "error": result.message,
                "message": result.message,
                "code": "monitor_not_installed",
                "package": MONITOR_PACKAGE,
                "app": "monitor",
                "install": True,
            }
        self._op("Monitor: " + result.component)
        return {
            "ok": result.ok,
            "message": result.message,
            "component": result.component,
            "extras": result.extras,
        }

    def post_force_stop(self, body: dict[str, Any]) -> dict[str, Any]:
        return self._result("force-stop QDisplay", self.backend.force_stop(self._mutable()))

    def post_live_snapshot(self, body: dict[str, Any]) -> dict[str, Any]:
        serial = self.current()
        self.backend.broadcast(serial, tl.ACTION_SNAPSHOT)
        self.poll_live(serial)
        return {"ok": True}

    def post_live_toggle(self, body: dict[str, Any]) -> dict[str, Any]:
        on = to_bool(body.get("enabled"), "enabled", True)
        self.live_enabled = on
        if self.serial:
            try:
                self.backend.broadcast(self.serial, tl.ACTION_ON if on else tl.ACTION_OFF)
                self._sent_on = on
                self._on_sent_at = time.monotonic() if on else 0.0
            except Exception as exc:
                raise ApiError(str(exc), 502)
        self.log(f"Live polling {'on' if on else 'off'} (TEAMLINK_{'ON' if on else 'OFF'})")
        return {"ok": True, "enabled": on}

    def post_logcat_mode(self, body: dict[str, Any]) -> dict[str, Any]:
        self.logcat_all = to_bool(body.get("all"), "all", False)
        if "enabled" in body:
            self.logcat_enabled = to_bool(body["enabled"], "enabled", True)
        self.restart_logcat()
        self.log(f"logcat mode: {'all tags' if self.logcat_all else 'QDisplay + Input + InputDevice'}"
                 + ("" if self.logcat_enabled else " (paused)"))
        return {"ok": True, "all": self.logcat_all, "enabled": self.logcat_enabled}

    def post_logcat_clear(self, body: dict[str, Any]) -> dict[str, Any]:
        with self.lock:
            self.logcat_ring.clear()
        return {"ok": True}

    def post_screen_capture(self, body: dict[str, Any]) -> dict[str, Any]:
        ok = self.capture_screen(min_gap=1.0)
        return {"ok": True, "captured": ok, "screenshot": {k: v for k, v in self.shot.items() if k != "png"}}

    def _stop_scrcpy(self) -> None:
        proc = self.scrcpy_proc
        if proc and proc.poll() is None:
            proc.terminate()
            try:
                proc.wait(timeout=5)
            except subprocess.TimeoutExpired:
                proc.kill()
                proc.wait(timeout=5)

    def post_scrcpy(self, body: dict[str, Any]) -> dict[str, Any]:
        st = self.scrcpy_state()
        if to_bool(body.get("stop"), "stop", False):
            self._stop_scrcpy()
            return {"ok": True, "scrcpy": self.scrcpy_state()}
        serial = self.current()
        if not st["available"]:
            raise ApiError("scrcpy is not installed. Install it (e.g. apt/brew/winget install scrcpy) to mirror the screen.", 404)
        if st["running"]:
            return {"ok": True, "message": "scrcpy is already running", "scrcpy": st}
        if self.backend.mock:
            self.log("mock: would launch scrcpy")
            return {"ok": True, "message": "mock: scrcpy not launched", "scrcpy": st}
        env = {**os.environ, **self.backend.scrcpy_env()}
        self.scrcpy_proc = subprocess.Popen([st["path"], "-s", serial, "--window-title", "QDisplay mirror"],
                                            env=env, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL,
                                            **tl.popen_kwargs())
        self.log("Launched scrcpy")
        return {"ok": True, "message": "scrcpy started", "scrcpy": self.scrcpy_state()}

    def post_teamlink_start(self, body: dict[str, Any]) -> dict[str, Any]:
        try:
            snap = self.share.start(str(body.get("mode") or "gist"), to_bool(body.get("screens"), "screens", True),
                                    to_float(body.get("interval"), "interval", 5.0, 2.0, 120.0))
        except ValueError as exc:
            raise ApiError(str(exc), 409)
        return {"ok": True, "teamlink": snap}

    def post_teamlink_stop(self, body: dict[str, Any]) -> dict[str, Any]:
        return {"ok": True, "teamlink": self.share.stop(wait=to_float(body.get("wait"), "wait", 0.0, 0.0, 60.0))}

    def post_teamlink_delete(self, body: dict[str, Any]) -> dict[str, Any]:
        gid = str(body.get("gist_id") or self.share.state.get("gist_id") or "")
        if not re.fullmatch(r"[0-9a-f]{8,64}", gid):
            raise ApiError("no gist to delete", 404)
        if body.get("confirm") != f"delete gist {gid}":
            raise ApiError(f"confirm required: send confirm='delete gist {gid}'", 428)
        gh = tl._gh_bin()
        if not gh:
            raise ApiError("the gh CLI is needed to delete a gist; delete it at gist.github.com instead", 404)
        proc = subprocess.run([gh, "gist", "delete", gid, "--yes"], stdout=subprocess.PIPE, stderr=subprocess.PIPE, timeout=60,
                              **tl.popen_kwargs())
        ok = proc.returncode == 0
        self.log(f"gh gist delete {gid}: {'ok' if ok else 'FAILED'}")
        if ok:
            self.share.state["gist_url"] = None
            self.share.state["gist_id"] = None
        return {"ok": ok, "message": (proc.stdout + proc.stderr).decode("utf-8", "replace").strip()}

    def post_mock_crash(self, body: dict[str, Any]) -> dict[str, Any]:
        if not self.backend.mock:
            raise ApiError("only available with --mock", 404)
        self.backend.crash = "java.lang.RuntimeException: mock crash for testing\n\tat io.github.zombi3slayz.qdisplay.HomeActivity.onCreate(Mock.java:1)\n"
        self._live_tick = 0  # pull crash on the next poll
        self.poll_live(self.current())
        return {"ok": True}

    def post_quit(self, body: dict[str, Any]) -> dict[str, Any]:
        threading.Thread(target=self.shutdown, daemon=True).start()
        return {"ok": True, "message": "shutting down"}

    # ---- lifecycle ----
    def shutdown(self) -> None:
        if self.stop.is_set():
            return
        self.stop.set()
        self.log("Companion shutting down")
        self.restart_logcat()
        if self.share.thread and self.share.thread.is_alive():
            self.share.stop(wait=25)
        self._stop_scrcpy()
        if self.serial and self._sent_on:
            try:
                self.backend.broadcast(self.serial, tl.ACTION_OFF)
                self.log("Sent TEAMLINK_OFF to the headset")
            except Exception as exc:
                self.log(f"TEAMLINK_OFF failed: {exc}")
        self.write_summary(final=True)
        self.session.event("session ended")
        self.session.close()
        if self.server:
            threading.Thread(target=self.server.shutdown, daemon=True).start()


# --------------------------------------------------------------------------
# HTTP
# --------------------------------------------------------------------------

STATIC_NAME = re.compile(r"[A-Za-z0-9_-]+\.(?:html|css|js|svg)")
CONTENT_TYPES = {".html": "text/html; charset=utf-8", ".css": "text/css; charset=utf-8",
                 ".js": "text/javascript; charset=utf-8", ".svg": "image/svg+xml"}


class Handler(BaseHTTPRequestHandler):
    server_version = "QDisplayCompanion/" + __version__
    app: App
    port: int = 0
    timeout = 30  # seconds; stops a stalled client from pinning a handler thread
    CSP = ("default-src 'none'; script-src 'self'; style-src 'self'; img-src 'self' data:; "
           "connect-src 'self'; base-uri 'none'; form-action 'self'; frame-ancestors 'none'")

    def log_message(self, fmt: str, *args: Any) -> None:  # silence default access log
        pass

    def _host_ok(self) -> bool:
        host = (self.headers.get("Host") or "").lower()
        return host in (f"127.0.0.1:{self.port}", f"localhost:{self.port}")

    def _send(self, status: int, body: bytes, ctype: str) -> None:
        self.send_response(status)
        self.send_header("Content-Type", ctype)
        self.send_header("Content-Length", str(len(body)))
        self.send_header("Cache-Control", "no-store")
        self.send_header("X-Content-Type-Options", "nosniff")
        self.send_header("Referrer-Policy", "no-referrer")
        self.send_header("Content-Security-Policy", self.CSP)
        self.send_header("X-Frame-Options", "DENY")
        self.end_headers()
        if self.command != "HEAD":
            self.wfile.write(body)

    def _json(self, status: int, obj: Any) -> None:
        self._send(status, json.dumps(obj).encode("utf-8"), "application/json; charset=utf-8")

    def _dispatch(self, verb: str) -> None:
        if not self._host_ok():
            return self._json(403, {"ok": False, "error": "bad Host header"})
        u = urlparse(self.path)
        q = {k: v[0] for k, v in parse_qs(u.query).items()}
        path = u.path
        if verb == "GET" and not path.startswith("/api/"):
            return self._static(path)
        if not path.startswith("/api/"):
            return self._json(404, {"ok": False, "error": "not found"})
        supplied = self.headers.get("X-QD-Token") or (q.get("t") if verb == "GET" else "") or ""
        if not hmac.compare_digest(supplied.encode("utf-8", "replace"), self.app.token.encode("utf-8")):
            return self._json(403, {"ok": False, "error": "missing or wrong token"})
        name = verb.lower() + "_" + path[len("/api/"):].strip("/").replace("/", "_").replace("-", "_")
        fn = getattr(self.app, name, None)
        if not name.replace("_", "").isalnum() or fn is None or not callable(fn) or name.startswith("_"):
            return self._json(404, {"ok": False, "error": f"unknown endpoint {path}"})
        try:
            if verb == "POST":
                if name == "post_install_upload":
                    result = fn({}, self)
                else:
                    if self.headers.get("Transfer-Encoding"):
                        raise ApiError("chunked request bodies are not supported; send Content-Length", 411)
                    length = to_int(self.headers.get("Content-Length"), "Content-Length", 0, 0, MAX_JSON)
                    raw = self.rfile.read(length) if length else b"{}"
                    try:
                        body = json.loads(raw.decode("utf-8") or "{}")
                    except ValueError:  # bad JSON or non-UTF-8 bytes
                        raise ApiError("body must be UTF-8 JSON")
                    if not isinstance(body, dict):
                        raise ApiError("body must be a JSON object")
                    result = fn(body)
            else:
                result = fn(q)
            if isinstance(result, tuple):
                return self._send(200, result[0], result[1])
            if isinstance(result, dict) and "ok" not in result:
                result = {"ok": True, **result}
            self._json(200, result)
        except ApiError as exc:
            self._json(exc.status, {"ok": False, "error": str(exc)})
        except Unsafe as exc:
            self._json(403, {"ok": False, "error": str(exc)})
        except tl.AdbError as exc:
            self._json(502, {"ok": False, "error": str(exc)})
        except (ValueError, TypeError, OSError) as exc:
            if isinstance(exc, (ConnectionError, TimeoutError)):
                return
            self._json(400, {"ok": False, "error": f"bad request: {exc.__class__.__name__}: {exc}"})
        except Exception as exc:
            self.app.log(f"API {path} failed: {exc}")
            self._json(500, {"ok": False, "error": str(exc)})

    def _static(self, path: str) -> None:
        if path == "/":
            path = "/index.html"
        if path == "/favicon.ico":
            return self._send(204, b"", "image/x-icon")
        name = path[1:]
        # Whitelist, not blacklist: only plain file names of the right types, so a
        # backslash, drive letter (C:), UNC path or ".." can never leave web/ on Windows.
        if not STATIC_NAME.fullmatch(name):
            return self._json(404, {"ok": False, "error": "not found"})
        f = WEB_DIR / name
        if not f.is_file():
            return self._json(404, {"ok": False, "error": "not found"})
        data = f.read_bytes()
        if name == "index.html":
            data = data.replace(b"__QD_TOKEN__", self.app.token.encode()).replace(b"__QD_VERSION__", __version__.encode())
        self._send(200, data, CONTENT_TYPES[f.suffix])

    def do_GET(self) -> None:
        self._dispatch("GET")

    def do_HEAD(self) -> None:
        self._dispatch("GET")

    def do_POST(self) -> None:
        self._dispatch("POST")


class LocalServer(ThreadingHTTPServer):
    """Loopback-only HTTP server. On Windows SO_REUSEADDR lets a second process share a
    port, so it is off there and SO_EXCLUSIVEADDRUSE is set instead."""

    allow_reuse_address = os.name != "nt"
    daemon_threads = True

    def server_bind(self) -> None:
        if os.name == "nt" and hasattr(socket, "SO_EXCLUSIVEADDRUSE"):
            self.socket.setsockopt(socket.SOL_SOCKET, socket.SO_EXCLUSIVEADDRUSE, 1)
        super().server_bind()


def make_server(app: App, port: int = 0) -> ThreadingHTTPServer:
    class H(Handler):
        pass

    H.app = app
    try:
        srv = LocalServer(("127.0.0.1", port), H)  # loopback only, never 0.0.0.0
    except OSError as exc:
        raise OSError(f"port {port} is busy or reserved ({exc}); try --port 0 for any free port") from exc
    H.port = srv.server_address[1]
    app.server = srv
    app.url = f"http://127.0.0.1:{H.port}/"
    return srv


# --------------------------------------------------------------------------
# CLI
# --------------------------------------------------------------------------


def print_summary(home: Path) -> int:
    sessions = home / "sessions"
    latest = newest_session(sessions)
    if not latest or not (latest / "session.md").is_file():
        print(f"No QDisplay companion session found under {sessions}", file=sys.stderr)
        return 1
    for stream in (sys.stdout,):
        try:
            stream.reconfigure(encoding="utf-8", errors="replace")
        except Exception:
            pass
    print((latest / "session.md").read_text(encoding="utf-8"))
    return 0


def parse_args(argv: list[str] | None = None) -> argparse.Namespace:
    p = argparse.ArgumentParser(description="QDisplay desktop companion: a local web dashboard for your Quest.")
    p.add_argument("--adb", help="path to adb. Lookup order: --adb / $QDISPLAY_ADB, then SideQuest's bundled adb, "
                   "then PATH, then the Android SDK")
    p.add_argument("--allow-protected", action="store_true",
                   help="allow changes (install, uninstall, recovery, ...) on a Quest 3 / 3S (refused by default)")
    p.add_argument("--mock", action="store_true", help="fake headset, no hardware needed")
    p.add_argument("--port", type=int, default=0, help="port on 127.0.0.1 (default: any free port)")
    p.add_argument("--no-browser", action="store_true", help="do not open the browser")
    p.add_argument("--home", help="data folder (default ~/QDisplay or $QDISPLAY_HOME)")
    p.add_argument("--summary", action="store_true", help="print the latest session summary and exit")
    p.add_argument("--no-screens", action="store_true", help="do not capture screenshots")
    p.add_argument("--screen-interval", type=float, default=5.0, help="seconds between screenshots (default 5)")
    p.add_argument("--live-interval", type=float, default=2.0, help="seconds between status polls (default 2)")
    return p.parse_args(argv)


def main(argv: list[str] | None = None) -> int:
    args = parse_args(argv)
    home = Path(args.home).expanduser() if args.home else default_home()
    if args.summary:
        return print_summary(home)
    for stream in (sys.stdout, sys.stderr):
        try:
            stream.reconfigure(encoding="utf-8", errors="replace")
        except Exception:
            pass
    if args.mock:
        backend: Any = MockBackend()
    else:
        backend = RealBackend(tl.find_adb(args.adb))
        if not backend.adb_path:
            print("note: adb was not found. The dashboard will open so you can set its path.", file=sys.stderr)
    app = App(backend, home, screen_interval=args.screen_interval, live_interval=args.live_interval,
              no_screens=args.no_screens, allow_protected=args.allow_protected)
    try:
        server = make_server(app, args.port)
    except OSError as exc:
        app.session.close()
        print(f"error: {exc}", file=sys.stderr)
        return 2
    app.session.meta({"companion": __version__, "url": app.url, "pid": os.getpid(), "mock": args.mock,
                      "platform": sys.platform, "started_utc": tl.utc_stamp(app.session.started)})
    app.log(f"Companion v{__version__} started ({'mock' if args.mock else 'real adb'}) at {app.url}")
    app.start_workers()
    app.write_summary()
    print(f"QDisplay Companion  {app.url}", flush=True)
    print(f"Session logs:       {app.session.dir}", flush=True)
    print("Press Ctrl+C to stop.", flush=True)
    if not args.no_browser:
        if not open_browser(app.url):
            print("Could not open a browser; open the URL above yourself.", flush=True)

    fired = {"n": 0}

    def on_term(_signum: int, _frame: Any) -> None:
        # SIGTERM / SIGHUP / Ctrl+Break act like Ctrl+C so the shutdown path runs:
        # TEAMLINK_OFF is sent and session.md is finalized.
        fired["n"] += 1
        if fired["n"] == 1:
            raise KeyboardInterrupt

    for sig_name in ("SIGTERM", "SIGHUP", "SIGBREAK"):
        sig = getattr(signal, sig_name, None)
        if sig is not None:
            try:
                signal.signal(sig, on_term)
            except (ValueError, OSError):
                pass
    # Closing the console window is not a signal on Windows; hook it so shutdown
    # (TEAMLINK_OFF + session.md) still runs. No-op on Linux/macOS.
    tl.install_console_close_handler()
    try:
        server.serve_forever(poll_interval=0.3)
    except KeyboardInterrupt:
        print("\nStopping…", flush=True)
    finally:
        fired["n"] += 1  # a second signal during cleanup must not interrupt it
        app.shutdown()
        server.server_close()
    print(f"Session saved: {app.session.dir}", flush=True)
    return 0


if __name__ == "__main__":
    sys.exit(main())
