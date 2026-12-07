#!/usr/bin/env python3
# Copyright 2026 QDisplay contributors
# SPDX-License-Identifier: Apache-2.0
"""QDisplay Team link — PC companion (Windows and Linux, stdlib only).

Pulls a live session from a Quest running QDisplay (status, input log,
errors, optional screenshot) and publishes it to one secret GitHub gist,
or writes the same files to a local folder with --out.

Auth for gists: the GitHub CLI (`gh`, must be logged in) or a
GITHUB_TOKEN environment variable with the gist scope. This tool never
stores the token and never prints it.

Example:
    python qdisplay_teamlink.py
    python3 qdisplay_teamlink.py --out ~/qdisplay-teamlink --once
"""
from __future__ import annotations

import argparse
import base64
import json
import os
import re
import shutil
import signal
import ssl
import struct
import subprocess
import sys
import threading
import time
import urllib.error
import urllib.request
import zlib
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Callable

PACKAGE = "io.github.zombi3slayz.qdisplay"
REMOTE_DIR = f"/sdcard/Android/data/{PACKAGE}/files/teamlink"
STATUS_REMOTE = f"{REMOTE_DIR}/status.json"
EVENTS_REMOTE = f"{REMOTE_DIR}/events.log"
CRASH_REMOTE = f"{REMOTE_DIR}/crash.txt"

ACTION_ON = "io.github.zombi3slayz.qdisplay.TEAMLINK_ON"
ACTION_OFF = "io.github.zombi3slayz.qdisplay.TEAMLINK_OFF"
ACTION_SNAPSHOT = "io.github.zombi3slayz.qdisplay.TEAMLINK_SNAPSHOT"

# Gist files are text. Screenshots are stored as base64 of a PNG.
# We try to downscale with a stdlib PNG codec; if that fails we keep
# the original and either upload it (if under the cap) or skip it and
# slow the screenshot rate. See README.md.
SCREEN_MAX_SIDE = 640
GIST_SCREEN_MAX_B64 = 800 * 1024  # ~800 KiB of text
FULLSIZE_SCREEN_INTERVAL = 15.0  # seconds, when we cannot downscale
EVENTS_TAIL_BYTES = 64 * 1024
EVENTS_TAIL_LINES = 200
REDACT_KEYS = {
    "serial",
    "serialno",
    "serial_number",
    "android_id",
    "device_id",
    "mac",
    "wifi_mac",
    "bluetooth_mac",
    "bt_address",
    "ssid",
    "bssid",
    "ip",
    "ip_address",
    "ipv6",
}

# ---------------------------------------------------------------------------
# Time helpers
# ---------------------------------------------------------------------------

def utc_now() -> datetime:
    return datetime.now(timezone.utc)


def utc_stamp(dt: datetime | None = None) -> str:
    dt = dt or utc_now()
    return dt.strftime("%Y-%m-%dT%H:%M:%S.%f")[:-3] + "Z"


def local_label(dt: datetime) -> str:
    """The machine's own time zone (no tzdata needed, so it works on Windows)."""
    local = dt.astimezone()
    off = local.strftime("%z")
    off_s = f"UTC{off[:3]}:{off[3:]}" if len(off) == 5 else ""
    zone = local.tzname() or ""
    tag = ", ".join(x for x in (zone, off_s) if x)
    return local.strftime("%Y-%m-%d %I:%M:%S %p") + (f" ({tag})" if tag else "")


def display_times(dt: datetime | None = None) -> tuple[str, str]:
    """Return (UTC stamp, local-time label) for humans."""
    dt = dt or utc_now()
    return utc_stamp(dt), local_label(dt)


# ---------------------------------------------------------------------------
# Minimal 8-bit RGB/RGBA PNG codec (stdlib only) for downscale / mock
# ---------------------------------------------------------------------------

PNG_SIG = b"\x89PNG\r\n\x1a\n"


def _png_chunk(tag: bytes, data: bytes) -> bytes:
    crc = zlib.crc32(tag + data) & 0xFFFFFFFF
    return struct.pack(">I", len(data)) + tag + data + struct.pack(">I", crc)


def encode_png(width: int, height: int, pixels: bytes, color_type: int) -> bytes:
    """Encode a non-interlaced 8-bit RGB (2) or RGBA (6) PNG."""
    if color_type not in (2, 6):
        raise ValueError("color_type must be 2 (RGB) or 6 (RGBA)")
    bpp = 3 if color_type == 2 else 4
    expected = width * height * bpp
    if len(pixels) != expected:
        raise ValueError(f"pixel buffer length {len(pixels)} != {expected}")
    raw = bytearray()
    stride = width * bpp
    for y in range(height):
        raw.append(0)  # filter: None
        raw.extend(pixels[y * stride : (y + 1) * stride])
    compressed = zlib.compress(bytes(raw), 9)
    ihdr = struct.pack(">IIBBBBB", width, height, 8, color_type, 0, 0, 0)
    return b"".join(
        [
            PNG_SIG,
            _png_chunk(b"IHDR", ihdr),
            _png_chunk(b"IDAT", compressed),
            _png_chunk(b"IEND", b""),
        ]
    )


def _paeth(a: int, b: int, c: int) -> int:
    p = a + b - c
    pa, pb, pc = abs(p - a), abs(p - b), abs(p - c)
    if pa <= pb and pa <= pc:
        return a
    if pb <= pc:
        return b
    return c


def _unfilter(data: bytes, width: int, height: int, bpp: int) -> bytes:
    stride = width * bpp
    expected = height * (1 + stride)
    if len(data) < expected:
        raise ValueError("decompressed PNG is shorter than the scanlines")
    out = bytearray(height * stride)
    prev = bytearray(stride)
    src = 0
    for y in range(height):
        ftype = data[src]
        src += 1
        row = bytearray(data[src : src + stride])
        src += stride
        if ftype == 0:
            pass
        elif ftype == 1:
            for i in range(stride):
                left = row[i - bpp] if i >= bpp else 0
                row[i] = (row[i] + left) & 255
        elif ftype == 2:
            for i in range(stride):
                row[i] = (row[i] + prev[i]) & 255
        elif ftype == 3:
            for i in range(stride):
                left = row[i - bpp] if i >= bpp else 0
                row[i] = (row[i] + ((left + prev[i]) // 2)) & 255
        elif ftype == 4:
            for i in range(stride):
                left = row[i - bpp] if i >= bpp else 0
                up = prev[i]
                ul = prev[i - bpp] if i >= bpp else 0
                row[i] = (row[i] + _paeth(left, up, ul)) & 255
        else:
            raise ValueError(f"unsupported PNG filter {ftype}")
        out[y * stride : (y + 1) * stride] = row
        prev = row
    return bytes(out)


def decode_png(blob: bytes) -> tuple[int, int, int, bytes]:
    """Return (width, height, color_type, pixel_bytes) for 8-bit RGB/RGBA."""
    if not blob.startswith(PNG_SIG):
        raise ValueError("not a PNG")
    pos = len(PNG_SIG)
    width = height = color_type = None
    idat = bytearray()
    while pos + 8 <= len(blob):
        length = struct.unpack(">I", blob[pos : pos + 4])[0]
        tag = blob[pos + 4 : pos + 8]
        data = blob[pos + 8 : pos + 8 + length]
        if pos + 12 + length > len(blob):
            raise ValueError("truncated PNG chunk")
        pos += 12 + length
        if tag == b"IHDR":
            width, height, bit_depth, color_type, comp, filt, inter = struct.unpack(
                ">IIBBBBB", data
            )
            if bit_depth != 8 or color_type not in (2, 6) or inter != 0 or comp != 0 or filt != 0:
                raise ValueError(
                    f"unsupported PNG (bit={bit_depth} type={color_type} interlace={inter})"
                )
        elif tag == b"IDAT":
            idat.extend(data)
        elif tag == b"IEND":
            break
        elif tag == b"PLTE" or (tag == b"tRNS"):
            raise ValueError("paletted / tRNS PNGs are not downscaled")
    if width is None or height is None or color_type is None:
        raise ValueError("PNG is missing IHDR")
    raw = zlib.decompress(bytes(idat))
    bpp = 3 if color_type == 2 else 4
    pixels = _unfilter(raw, width, height, bpp)
    return width, height, color_type, pixels


def downscale_png(blob: bytes, max_side: int = SCREEN_MAX_SIDE) -> tuple[bytes, str]:
    """Nearest-neighbor downscale. Returns (png_bytes, note).

    If the image cannot be decoded with the stdlib codec, the original
    bytes are returned and the note explains that.
    """
    try:
        width, height, color_type, pixels = decode_png(blob)
    except Exception as exc:
        return blob, f"original (could not downscale: {exc})"
    if width <= 0 or height <= 0:
        return blob, "original (empty image)"
    long_side = max(width, height)
    if long_side <= max_side:
        return blob, f"original {width}x{height} (already within {max_side}px)"
    scale = long_side / max_side
    nw, nh = max(1, int(round(width / scale))), max(1, int(round(height / scale)))
    bpp = 3 if color_type == 2 else 4
    src_stride = width * bpp
    dst = bytearray(nw * nh * bpp)
    for y in range(nh):
        sy = min(height - 1, int(y * height / nh))
        for x in range(nw):
            sx = min(width - 1, int(x * width / nw))
            si = sy * src_stride + sx * bpp
            di = (y * nw + x) * bpp
            dst[di : di + bpp] = pixels[si : si + bpp]
    out = encode_png(nw, nh, bytes(dst), color_type)
    return out, f"downscaled {width}x{height} -> {nw}x{nh}"


def make_mock_png(tick: int = 0) -> bytes:
    """A tiny, valid 48x28 RGBA PNG with a visible pattern (no deps)."""
    w, h = 48, 28
    pix = bytearray(w * h * 4)
    for y in range(h):
        for x in range(w):
            i = (y * w + x) * 4
            pix[i] = (40 + (x * 4) + tick * 3) & 255
            pix[i + 1] = (80 + (y * 5)) & 255
            pix[i + 2] = 160
            pix[i + 3] = 255
            # A 1-pixel frame and a moving bar so ticks look different.
            if x in (0, w - 1) or y in (0, h - 1):
                pix[i : i + 3] = b"\x22\x22\x22"
            if x == (tick * 3) % w:
                pix[i : i + 3] = b"\xff\xcc\x00"
    return encode_png(w, h, bytes(pix), 6)


# ---------------------------------------------------------------------------
# Privacy
# ---------------------------------------------------------------------------

def redact(value: Any) -> Any:
    """Strip obvious identifiers before a status document is shared."""
    if isinstance(value, dict):
        out = {}
        for key, val in value.items():
            if str(key).lower() in REDACT_KEYS:
                out[key] = "[redacted]"
            else:
                out[key] = redact(val)
        return out
    if isinstance(value, list):
        return [redact(v) for v in value]
    return value


# ---------------------------------------------------------------------------
# adb discovery and commands
# ---------------------------------------------------------------------------

def _windows() -> bool:
    return os.name == "nt"


def _platform() -> str:
    if os.name == "nt":
        return "windows"
    if sys.platform == "darwin":
        return "macos"
    return "linux"


def adb_candidates() -> list[Path]:
    """Well-known adb locations (after PATH), per platform. Not all exist."""
    home = Path.home()
    plat = _platform()
    adb_name = "adb.exe" if plat == "windows" else "adb"
    rel = Path("resources") / "app.asar.unpacked" / "build" / "platform-tools"
    android_home = os.environ.get("ANDROID_HOME") or os.environ.get("ANDROID_SDK_ROOT")
    out: list[Path] = []

    if plat == "windows":
        localapp = Path(os.environ.get("LOCALAPPDATA", home / "AppData" / "Local"))
        roaming = Path(os.environ.get("APPDATA", home / "AppData" / "Roaming"))
        # SideQuest copies its bundled adb here and runs it from here.
        out.append(roaming / "SideQuest" / "platform-tools" / adb_name)
        prog = Path(os.environ.get("ProgramFiles", r"C:\Program Files"))
        prog86 = Path(os.environ.get("ProgramFiles(x86)", r"C:\Program Files (x86)"))
        for root in (
            localapp / "Programs" / "SideQuest",
            localapp / "SideQuest",
            prog / "SideQuest",
            prog86 / "SideQuest",
        ):
            out.append(root / rel / adb_name)
        # Versioned SideQuest folders (e.g. app-0.10.33).
        for parent in (localapp / "sidequest", localapp / "SideQuest"):
            if parent.is_dir():
                out.extend(sorted(parent.glob("app-*/" + rel.as_posix() + "/" + adb_name)))
        out.append(localapp / "Android" / "Sdk" / "platform-tools" / adb_name)
    elif plat == "macos":
        for app_root in (Path("/Applications"), home / "Applications"):
            out.append(app_root / "SideQuest.app" / "Contents" / "Resources" / Path(*rel.parts[1:]) / adb_name)
        out.extend(
            [
                Path("/opt/homebrew/bin") / adb_name,  # Apple Silicon Homebrew
                Path("/usr/local/bin") / adb_name,  # Intel Homebrew
                home / "Library" / "Android" / "sdk" / "platform-tools" / adb_name,
                home / "Library" / "Android" / "Sdk" / "platform-tools" / adb_name,
            ]
        )
    else:
        xdg = Path(os.environ.get("XDG_DATA_HOME", home / ".local" / "share"))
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
            out.append(root / rel / adb_name)
        out.append(home / "Android" / "Sdk" / "platform-tools" / adb_name)
        out.append(Path("/usr/bin") / adb_name)

    if android_home:
        out.append(Path(android_home) / "platform-tools" / adb_name)
    # Where a QDisplay installer / launcher may put its own platform-tools (last resort).
    if plat == "windows":
        out.append(Path(os.environ.get("LOCALAPPDATA", home / "AppData" / "Local")) / "QDisplay" / "platform-tools" / adb_name)
    else:
        out.append(home / "QDisplay" / "platform-tools" / adb_name)
    return out


def _as_adb(value: str) -> str | None:
    path = Path(value.strip().strip('"')).expanduser()
    if path.is_dir():
        path = path / ("adb.exe" if _platform() == "windows" else "adb")
    return str(path) if path.is_file() else None


def which(cmd: str) -> str | None:
    """shutil.which, but never search the current directory on Windows.

    Windows prepends cwd to PATH inside shutil.which unless the process has
    NoDefaultCurrentDirectoryInExePath set, so a planted adb.exe or gh.exe in
    the working directory would win over PATH. Linux and macOS already skip cwd
    unless it is explicitly on PATH; this helper leaves that alone.
    """
    if os.name != "nt":
        return shutil.which(cmd)
    key = "NoDefaultCurrentDirectoryInExePath"
    existed = key in os.environ
    old = os.environ.get(key)
    os.environ[key] = "1"
    try:
        return shutil.which(cmd)
    finally:
        if existed:
            os.environ[key] = old  # type: ignore[assignment]
        else:
            os.environ.pop(key, None)


def find_adb(explicit: str | None = None) -> str | None:
    """Find adb. Order: --adb, $QDISPLAY_ADB, SideQuest's bundled adb, PATH, Android SDK / Homebrew,
    QDisplay's own platform-tools. (SideQuest first because its adb is the one the headset was
    authorised with, and a second adb server on another version would kill the first.)
    The shared core's find_adb (qdisplay_core.adb.find) uses the same order."""
    adb_name = "adb.exe" if _platform() == "windows" else "adb"
    if explicit:
        found = _as_adb(explicit)
        if found:
            return found
        sys.stderr.write(f"error: --adb is not an adb binary: {explicit}\n")
        return None
    env = os.environ.get("QDISPLAY_ADB", "").strip()
    if env:
        found = _as_adb(env)
        if found:
            return found
        sys.stderr.write(f"warning: QDISPLAY_ADB is not an adb binary: {env}\n")
    candidates = adb_candidates()
    sidequest = [p for p in candidates if "sidequest" in str(p).lower()]
    for path in sidequest:
        if path.is_file():
            return str(path)
    found = which(adb_name) or which("adb")
    if found:
        return found
    for path in candidates:
        if path not in sidequest and path.is_file():
            return str(path)
    return None


def popen_kwargs(with_stdin: bool = False) -> dict[str, Any]:
    """No console flash and no inherited stdin for child processes (matters on Windows)."""
    kw: dict[str, Any] = {} if with_stdin else {"stdin": subprocess.DEVNULL}
    if os.name == "nt":
        kw["creationflags"] = subprocess.CREATE_NO_WINDOW
    return kw


def run_cmd(
    args: list[str],
    *,
    timeout: float = 30,
    input_bytes: bytes | None = None,
    env: dict[str, str] | None = None,
) -> subprocess.CompletedProcess[bytes]:
    merged = os.environ.copy()
    if env:
        merged.update(env)
    return subprocess.run(
        args,
        input=input_bytes,
        stdout=subprocess.PIPE,
        stderr=subprocess.PIPE,
        timeout=timeout,
        env=merged,
        **popen_kwargs(with_stdin=input_bytes is not None),
    )


_REMOTE_SAFE = re.compile(r"^[A-Za-z0-9_./-]+$")


def pull_remote_argv(remote: str, tail_bytes: int | None = None) -> list[str]:
    """adb exec-out argv to read a file from the device.

    The script is sent as a *single* exec-out argument (``sh -c '...'``) so that
    adb clients which join argv with spaces and re-parse (historically true of
    some Windows builds) cannot break the command. The path must be a plain
    POSIX path; teamlink only passes STATUS_REMOTE, EVENTS_REMOTE or CRASH_REMOTE.
    """
    if not _REMOTE_SAFE.fullmatch(remote) or ".." in remote:
        raise ValueError(f"refusing unsafe remote path: {remote!r}")
    if tail_bytes:
        script = f"tail -c {int(tail_bytes)} -- {remote} 2>/dev/null || true"
    else:
        script = f"cat -- {remote} 2>/dev/null || true"
    # script has no single quotes (the path is allow-listed), so this quoting is safe.
    return ["exec-out", f"sh -c '{script}'"]


class AdbError(RuntimeError):
    pass


class Adb:
    def __init__(self, binary: str, serial: str | None = None) -> None:
        self.binary = binary
        self.serial = serial

    def _base(self) -> list[str]:
        cmd = [self.binary]
        if self.serial:
            cmd.extend(["-s", self.serial])
        return cmd

    def run(self, extra: list[str], timeout: float = 30) -> subprocess.CompletedProcess[bytes]:
        try:
            return run_cmd(self._base() + extra, timeout=timeout)
        except subprocess.TimeoutExpired as exc:
            raise AdbError(f"adb timed out: {' '.join(extra[:4])}") from exc
        except FileNotFoundError as exc:
            raise AdbError(f"adb not found: {self.binary}") from exc

    def devices(self) -> list[dict[str, str]]:
        proc = self.run(["devices", "-l"])
        if proc.returncode != 0:
            err = proc.stderr.decode("utf-8", "replace").strip()
            raise AdbError(err or "adb devices failed")
        text = proc.stdout.decode("utf-8", "replace")
        found: list[dict[str, str]] = []
        for line in text.splitlines():
            line = line.strip()
            if not line or line.startswith("List of devices"):
                continue
            parts = line.split()
            if len(parts) < 2:
                continue
            serial, state = parts[0], parts[1]
            model = ""
            for part in parts[2:]:
                if part.startswith("model:"):
                    model = part.split(":", 1)[1].replace("_", " ")
            found.append({"serial": serial, "state": state, "model": model})
        return found

    def ready_devices(self) -> list[dict[str, str]]:
        return [d for d in self.devices() if d["state"] == "device"]

    def broadcast(self, action: str, package: str = PACKAGE) -> str:
        proc = self.run(["shell", "am", "broadcast", "-p", package, "-a", action])
        out = (proc.stdout + proc.stderr).decode("utf-8", "replace").strip()
        if proc.returncode != 0:
            raise AdbError(f"broadcast {action} failed: {out or proc.returncode}")
        return out

    def pull_bytes(self, remote: str, tail_bytes: int | None = None) -> bytes | None:
        proc = self.run(pull_remote_argv(remote, int(tail_bytes) if tail_bytes else None))
        if proc.returncode != 0:
            return None
        data = proc.stdout
        # Android exec-out on a missing file often yields empty stdout.
        if not data:
            return None
        # Some firmwares print the error on stdout.
        if data.startswith(b"tail:") or data.startswith(b"cat:") or data.startswith(b"sh:"):
            return None
        return data

    def screenshot_png(self) -> bytes | None:
        proc = self.run(["exec-out", "screencap", "-p"], timeout=45)
        if proc.returncode != 0 or not proc.stdout.startswith(PNG_SIG):
            return None
        return proc.stdout


# CTRL_CLOSE_EVENT / logoff / shutdown. Ctrl+C and Ctrl+Break stay with signal handlers.
_CTRL_CLOSE, _CTRL_LOGOFF, _CTRL_SHUTDOWN = 2, 5, 6
# ctypes callbacks are GC'd if nothing holds them, which would silently drop the hook.
_console_ctrl_refs: list[Any] = []


def console_ctrl_handled(ctrl_type: int) -> bool:
    """True for events that mean the console is going away (not Ctrl+C / Ctrl+Break)."""
    return ctrl_type in (_CTRL_CLOSE, _CTRL_LOGOFF, _CTRL_SHUTDOWN)


def install_console_close_handler(callback: Callable[[], None] | None = None) -> bool:
    """On Windows, run *callback* (or interrupt the main thread) when the console
    window is closed, or at logoff/shutdown, so TEAMLINK_OFF and the session
    summary still get written. Returns True if the hook was installed.

    No-op on Linux/macOS (those already deliver SIGHUP / SIGTERM). Safe to call
    more than once. Does not hook Ctrl+C or Ctrl+Break, which the signal
    handlers already cover.
    """
    if os.name != "nt":
        return False
    try:
        import _thread
        import ctypes
        from ctypes import wintypes

        HandlerRoutine = ctypes.WINFUNCTYPE(wintypes.BOOL, wintypes.DWORD)

        def _handler(ctrl_type: int) -> bool:
            if not console_ctrl_handled(int(ctrl_type)):
                return False
            try:
                if callback is not None:
                    callback()
                else:
                    _thread.interrupt_main()
            except Exception:
                try:
                    _thread.interrupt_main()
                except Exception:
                    pass
            return True  # Windows then gives the process a few seconds to exit

        c_handler = HandlerRoutine(_handler)
        if not ctypes.windll.kernel32.SetConsoleCtrlHandler(c_handler, True):
            return False
        # Keep both the ctypes object (must not be GC'd) and the Python function (tests).
        _console_ctrl_refs.append((c_handler, _handler))
        return True
    except Exception:
        return False


def pick_device(devices: list[dict[str, str]], serial: str | None) -> dict[str, str]:
    if serial:
        for dev in devices:
            if dev["serial"] == serial:
                if dev["state"] != "device":
                    raise AdbError(f"device {serial} is {dev['state']}, not ready")
                return dev
        raise AdbError(f"no connected device with serial {serial}")
    ready = [d for d in devices if d["state"] == "device"]
    if not ready:
        unauthorized = [d for d in devices if d["state"] == "unauthorized"]
        if unauthorized:
            raise AdbError(
                "a headset is connected but unauthorized. Accept the USB "
                "debugging prompt in the headset (and the always-allow box), then retry."
            )
        raise AdbError(
            "no headset is connected. Plug it in (or connect wireless ADB), "
            "enable Developer Mode, and check `adb devices`."
        )
    if len(ready) == 1:
        return ready[0]
    print("Several devices are connected. Pick one:")
    for i, dev in enumerate(ready, 1):
        model = f"  {dev['model']}" if dev["model"] else ""
        print(f"  [{i}] ...{dev['serial'][-4:]}  {dev['state']}{model}")
    if sys.stdin is None or not sys.stdin.isatty():
        raise AdbError("several devices are connected; pass --serial (non-interactive).")
    while True:
        raw = input(f"Enter 1-{len(ready)}: ").strip()
        if raw.isdigit() and 1 <= int(raw) <= len(ready):
            return ready[int(raw) - 1]
        print("Please enter a number from the list.")


# ---------------------------------------------------------------------------
# Mock session data
# ---------------------------------------------------------------------------

def mock_status(tick: int) -> dict[str, Any]:
    screens = ["home", "settings", "input_test", "monitor"]
    screen = screens[tick % len(screens)]
    focused = {
        "home": "tile.monitor",
        "settings": "row.theme",
        "input_test": "pad.button_a",
        "monitor": "btn.disconnect",
    }[screen]
    ts = utc_stamp()
    inputs = [
        {
            "ts": ts,
            "source": "gamepad",
            "device_name": "Xbox Wireless Controller",
            "keycode_or_gesture": "BUTTON_A",
            "action": "click",
        },
        {
            "ts": ts,
            "source": "hand_tracking",
            "device_name": "hands",
            "keycode_or_gesture": "pinch",
            "action": "click",
        },
        {
            "ts": ts,
            "source": "headset_buttons",
            "device_name": "Quest 2",
            "keycode_or_gesture": "KEYCODE_VOLUME_UP",
            "action": "down",
        },
    ]
    return {
        "schema": 1,
        "ts": ts,
        "app_version": "0.2.0-mock",
        "device": {"model": "Quest 2", "os_version": "mock"},
        "screen": screen,
        "focused_element": focused,
        "theme": "dark",
        "input": {"active_source": "hand_tracking"},
        "connected_gamepads": [
            {"name": "Xbox Wireless Controller", "source": "bluetooth"}
        ],
        "last_inputs": inputs[: 1 + (tick % 3)],
        "settings": {"theme": "dark", "teamlink": True, "ui_scale": 1.0},
        "errors": (
            [{"ts": ts, "level": "warn", "message": "mock warning: HDMI Link not installed"}]
            if tick % 5 == 4
            else []
        ),
    }


def mock_events(tick: int) -> str:
    lines = [
        f"{utc_stamp()} INFO teamlink on (mock tick {i})"
        for i in range(max(0, tick - 4), tick + 1)
    ]
    return "\n".join(lines) + "\n"


# ---------------------------------------------------------------------------
# GitHub gist I/O (gh CLI, then GITHUB_TOKEN). Token is never printed.
# ---------------------------------------------------------------------------

def _gh_bin() -> str | None:
    """Find the GitHub CLI: PATH first, then common install spots (a GUI-launched or
    just-installed shell often lacks Homebrew's / the Windows installer's PATH entry)."""
    found = which("gh") or which("gh.exe")
    if found:
        return found
    cands: list[Path] = []
    if sys.platform == "darwin":
        cands = [Path("/opt/homebrew/bin/gh"), Path("/usr/local/bin/gh")]
    elif os.name == "nt":
        for base in (os.environ.get("ProgramFiles"), os.environ.get("LOCALAPPDATA")):
            if base:
                cands += [Path(base) / "GitHub CLI" / "gh.exe", Path(base) / "Programs" / "GitHub CLI" / "gh.exe"]
    for cand in cands:
        if cand.is_file():
            return str(cand)
    return None


def _gh_api(method: str, path: str, payload: dict[str, Any]) -> dict[str, Any]:
    gh = _gh_bin()
    if not gh:
        raise RuntimeError("gh is not installed")
    body = json.dumps(payload).encode("utf-8")
    env = {"GH_PROMPT_DISABLED": "1"}
    try:
        proc = run_cmd(
            [gh, "api", "--method", method, path, "--input", "-"],
            input_bytes=body,
            timeout=60,
            env=env,
        )
    except subprocess.TimeoutExpired as exc:
        raise RuntimeError("gh api timed out") from exc
    if proc.returncode != 0:
        err = proc.stderr.decode("utf-8", "replace").strip()
        # Make sure a leaked token in a verbose error never reaches the console.
        err = _scrub(err)
        raise RuntimeError(err or f"gh api {method} {path} failed")
    try:
        return json.loads(proc.stdout.decode("utf-8"))
    except json.JSONDecodeError as exc:
        raise RuntimeError("gh api returned non-JSON") from exc


def _token() -> str | None:
    tok = os.environ.get("GITHUB_TOKEN") or os.environ.get("GH_TOKEN")
    if tok:
        tok = tok.strip()
    return tok or None


def _scrub(text: str) -> str:
    for candidate in (
        os.environ.get("GITHUB_TOKEN") or "",
        os.environ.get("GH_TOKEN") or "",
    ):
        if candidate and len(candidate) >= 8:
            text = text.replace(candidate, "[redacted-token]")
    return text


def urlopen_checked(req: "urllib.request.Request", timeout: float = 60):
    """urllib.request.urlopen with a macOS fix: python.org builds of Python ship without
    CA certificates until 'Install Certificates.command' is run, which gives
    CERTIFICATE_VERIFY_FAILED. On macOS retry once with the system bundle."""
    try:
        return urllib.request.urlopen(req, timeout=timeout)
    except urllib.error.URLError as exc:
        reason = getattr(exc, "reason", None)
        if sys.platform == "darwin" and isinstance(reason, ssl.SSLCertVerificationError) \
                and os.path.isfile("/etc/ssl/cert.pem"):
            sys.stderr.write(
                "note: Python could not verify GitHub's certificate. Using /etc/ssl/cert.pem instead. "
                "To fix this permanently run 'Install Certificates.command' in /Applications/Python 3.x/.\n")
            ctx = ssl.create_default_context(cafile="/etc/ssl/cert.pem")
            return urllib.request.urlopen(req, timeout=timeout, context=ctx)
        raise


def _token_api(method: str, url: str, payload: dict[str, Any]) -> dict[str, Any]:
    token = _token()
    if not token:
        raise RuntimeError("no GITHUB_TOKEN")
    data = json.dumps(payload).encode("utf-8")
    req = urllib.request.Request(
        url,
        data=data,
        method=method,
        headers={
            "Accept": "application/vnd.github+json",
            "Authorization": "Bearer " + token,
            "X-GitHub-Api-Version": "2022-11-28",
            "User-Agent": "qdisplay-teamlink",
            "Content-Type": "application/json",
        },
    )
    try:
        with urlopen_checked(req, 60) as resp:
            raw = resp.read()
    except urllib.error.HTTPError as exc:
        detail = _scrub(exc.read().decode("utf-8", "replace")[:400])
        raise RuntimeError(f"GitHub API {exc.code}: {detail}") from None
    except urllib.error.URLError as exc:
        raise RuntimeError(f"GitHub API network error: {exc.reason}") from None
    return json.loads(raw.decode("utf-8"))


def gist_available() -> tuple[str, str] | tuple[None, str]:
    """Return ('gh'|'token', '') or (None, reason)."""
    if _gh_bin():
        gh = _gh_bin()
        try:
            proc = run_cmd(
                [gh, "auth", "status"],
                timeout=20,
                env={"GH_PROMPT_DISABLED": "1"},
            )
            if proc.returncode == 0:
                return "gh", ""
            return None, "gh is installed but not logged in (`gh auth login`)"
        except Exception:
            return None, "gh is installed but could not be run"
    if _token():
        return "token", ""
    return (
        None,
        "no gist auth: install the GitHub CLI and run `gh auth login`, "
        "or set the GITHUB_TOKEN environment variable (gist scope). "
        "Or use --out DIR for a local-only session.",
    )


def gist_create(description: str, files: dict[str, str], via: str) -> dict[str, Any]:
    payload = {"description": description, "public": False, "files": {n: {"content": c} for n, c in files.items()}}
    if via == "gh":
        return _gh_api("POST", "/gists", payload)
    return _token_api("POST", "https://api.github.com/gists", payload)


def gist_update(gist_id: str, files: dict[str, str], via: str, description: str | None = None) -> dict[str, Any]:
    payload: dict[str, Any] = {"files": {n: {"content": c} for n, c in files.items()}}
    if description:
        payload["description"] = description
    if via == "gh":
        return _gh_api("PATCH", f"/gists/{gist_id}", payload)
    return _token_api("PATCH", f"https://api.github.com/gists/{gist_id}", payload)


# ---------------------------------------------------------------------------
# Snapshot assembly
# ---------------------------------------------------------------------------

def parse_status(raw: bytes | None) -> tuple[dict[str, Any] | None, str | None]:
    if not raw:
        return None, "status.json was not found (is QDisplay open, with Team link on?)"
    text = raw.decode("utf-8-sig", "replace")
    try:
        data = json.loads(text)
    except json.JSONDecodeError as exc:
        return None, f"status.json is not valid JSON: {exc}"
    if not isinstance(data, dict):
        return None, "status.json must be an object"
    return redact(data), None


def events_tail(raw: bytes | None) -> str:
    if not raw:
        return ""
    text = raw.decode("utf-8-sig", "replace").replace("\r\n", "\n")
    lines = text.splitlines()
    if len(lines) > EVENTS_TAIL_LINES:
        lines = lines[-EVENTS_TAIL_LINES:]
    return "\n".join(lines) + ("\n" if lines else "")


def prepare_screenshot(png: bytes | None, allow: bool) -> tuple[bytes | None, str, str]:
    """Return (png_or_none, base64_or_empty, note)."""
    if not allow:
        return None, "", "screenshots disabled (--no-screens)"
    if not png:
        return None, "", "no screenshot this tick"
    scaled, note = downscale_png(png)
    b64 = base64.b64encode(scaled).decode("ascii")
    return scaled, b64, note


def build_summary(
    *,
    status: dict[str, Any] | None,
    status_error: str | None,
    events: str,
    crash: str,
    screen_note: str,
    tick: int,
    started: datetime,
    ended: datetime | None,
    gist_url: str | None,
    mock: bool,
    final: bool,
) -> str:
    utc, local = display_times(ended or utc_now())
    start_utc, start_local = display_times(started)
    lines = [
        "# QDisplay Team link session",
        "",
        "This is a **secret** gist: it is unlisted, not private. Anyone who has "
        "the URL can read it. Delete it when the session is over "
        "(`gh gist delete <id>`).",
        "",
    ]
    if mock:
        lines.append("_This session used `--mock` sample data; no headset was connected._")
        lines.append("")
    if gist_url:
        lines.append(f"- Gist: {gist_url}")
    lines.append(f"- Started: {start_local}  /  {start_utc}")
    lines.append(f"- Updated: {local}  /  {utc}")
    if ended and final:
        duration = int((ended - started).total_seconds())
        lines.append(f"- Ended after {duration}s, {tick} snapshot(s)")
    else:
        lines.append(f"- Snapshots uploaded: {tick}")
    lines.append(f"- Screenshot: {screen_note}")
    lines.append("")
    lines.append("## Latest state")
    lines.append("")
    if status_error:
        lines.append(f"Could not read status: {status_error}")
        lines.append("")
    elif status:
        inp = status.get("input") or {}
        if not isinstance(inp, dict):
            inp = {}
        gamepads = status.get("connected_gamepads") or []
        if isinstance(gamepads, list):
            gp = ", ".join(
                (g.get("name") if isinstance(g, dict) else str(g)) for g in gamepads
            ) or "(none)"
        else:
            gp = str(gamepads)
        device = status.get("device")
        if isinstance(device, dict):
            device_s = device.get("model") or json.dumps(device, sort_keys=True)
        else:
            device_s = device or "?"
        lines.extend(
            [
                f"- App version: {status.get('app_version', '?')}",
                f"- Device: {device_s}",
                f"- Screen: {status.get('screen', '?')}",
                f"- Focused element: {status.get('focused_element', '?')}",
                f"- Theme: {status.get('theme', '?')}",
                f"- Active input: {inp.get('active_source', '?')}",
                f"- Gamepads: {gp}",
                f"- Headset timestamp: {status.get('ts', '?')}",
            ]
        )
        errors = status.get("errors") or []
        lines.append("")
        lines.append("## Errors")
        lines.append("")
        if not errors:
            lines.append("(none)")
        elif isinstance(errors, list):
            for err in errors:
                if isinstance(err, dict):
                    lines.append(
                        f"- {err.get('ts', '?')}  {err.get('level', 'error')}: {err.get('message', err)}"
                    )
                else:
                    lines.append(f"- {err}")
        else:
            lines.append(str(errors))
        last_inputs = status.get("last_inputs") or []
        lines.append("")
        lines.append("## Last inputs")
        lines.append("")
        if not last_inputs:
            lines.append("(none)")
        elif isinstance(last_inputs, list):
            for item in last_inputs[-20:]:
                if isinstance(item, dict):
                    lines.append(
                        f"- {item.get('ts', '?')}  {item.get('source', '?')}  "
                        f"{item.get('device_name', '')}  "
                        f"{item.get('keycode_or_gesture', '?')}  {item.get('action', '?')}"
                    )
                else:
                    lines.append(f"- {item}")
        lines.append("")
        lines.append("## Settings (as reported)")
        lines.append("")
        settings = status.get("settings")
        if settings is None:
            lines.append("(none)")
        else:
            lines.append("```json")
            lines.append(json.dumps(settings, indent=2, sort_keys=True))
            lines.append("```")
    lines.append("")
    lines.append("## Crash file")
    lines.append("")
    if crash.strip():
        lines.append("```")
        lines.append(crash.strip()[:8000])
        lines.append("```")
    else:
        lines.append("(none)")
    lines.append("")
    lines.append("## Events log (tail)")
    lines.append("")
    if events.strip():
        lines.append("```")
        lines.append(events.strip()[-4000:])
        lines.append("```")
    else:
        lines.append("(empty)")
    lines.append("")
    lines.append("## Screenshot")
    lines.append("")
    if "disabled" in screen_note or "omitted" in screen_note or "no screenshot" in screen_note:
        lines.append(screen_note)
    else:
        lines.append(
            "The latest screenshot is stored as base64 PNG in `screenshot.b64` "
            f"({screen_note}). Gists only hold text, so the image is not a binary "
            "file. Decode it with `read_session.py`, or:"
        )
        lines.append("")
        lines.append("    base64 -d screenshot.b64 > screenshot.png          # Linux")
        lines.append("    certutil -decode screenshot.b64 screenshot.png     # Windows")
    if final:
        lines.append("")
        lines.append("## End of session")
        lines.append("")
        lines.append(
            "Team link logging was turned off on the headset (TEAMLINK_OFF). "
            "Please delete this gist if you no longer need it."
        )
    lines.append("")
    return "\n".join(lines)


def gist_files(
    *,
    status: dict[str, Any] | None,
    status_error: str | None,
    events: str,
    crash: str,
    b64: str,
    screen_note: str,
    recent: list[dict[str, Any]],
    summary: str,
    meta: dict[str, Any],
) -> dict[str, str]:
    files = {
        "SUMMARY.md": summary,
        "meta.json": json.dumps(meta, indent=2, sort_keys=True) + "\n",
        "recent.jsonl": "".join(json.dumps(row, sort_keys=True) + "\n" for row in recent),
        "events.log": events or "(empty)\n",
        "status.json": (
            json.dumps(status, indent=2, sort_keys=True) + "\n"
            if status is not None
            else json.dumps({"error": status_error or "missing"}, indent=2) + "\n"
        ),
    }
    if crash.strip():
        files["crash.txt"] = crash
    else:
        files["crash.txt"] = "(none)\n"
    if b64:
        files["screenshot.b64"] = b64 + "\n"
        files["screenshot.note.txt"] = screen_note + "\n"
    else:
        # Keep a placeholder so readers know why the image is missing.
        files["screenshot.note.txt"] = screen_note + "\n"
    return files


# ---------------------------------------------------------------------------
# Main loop
# ---------------------------------------------------------------------------

def print_gist_url(url: str) -> None:
    # Printed plainly, on its own, so it is easy to copy and paste.
    print()
    print(url)
    print()


def collect_snapshot(ctx: dict[str, Any]) -> dict[str, Any]:
    tick = ctx["tick"]
    mock = ctx["mock"]
    allow_screens = ctx["allow_screens"]
    want_fullsize_cap = ctx["want_fullsize_cap"]
    last_full_screen = ctx["last_full_screen"]
    interval = ctx["interval"]

    crash = ""
    raw_status = None
    raw_events = None
    png = None

    if mock:
        status = mock_status(tick)
        status_error = None
        events = mock_events(tick)
        crash = ""
        png = make_mock_png(tick) if allow_screens else None
    else:
        adb: Adb = ctx["adb"]
        if tick == 1 and ctx["once"]:
            try:
                adb.broadcast(ACTION_SNAPSHOT)
            except AdbError as exc:
                print(f"warning: TEAMLINK_SNAPSHOT failed: {exc}", file=sys.stderr)
        raw_status = adb.pull_bytes(STATUS_REMOTE)
        raw_events = adb.pull_bytes(EVENTS_REMOTE, tail_bytes=EVENTS_TAIL_BYTES)
        raw_crash = adb.pull_bytes(CRASH_REMOTE)
        crash = raw_crash.decode("utf-8-sig", "replace") if raw_crash else ""
        status, status_error = parse_status(raw_status)
        events = events_tail(raw_events)
        if allow_screens:
            # Cap full-size (undownscaleable) screenshots to 15s, otherwise
            # capture every tick.
            take = True
            if want_fullsize_cap and last_full_screen is not None:
                if time.monotonic() - last_full_screen < max(FULLSIZE_SCREEN_INTERVAL, interval):
                    take = False
            if take:
                png = adb.screenshot_png()
                if png is None:
                    print("warning: screencap failed this tick", file=sys.stderr)

    # Reuse the last image when we skipped screencap because of the
    # full-size rate cap, so the gist does not drop the picture.
    if (
        png is None
        and allow_screens
        and ctx.get("want_fullsize_cap")
        and ctx.get("last_b64")
        and not (ctx["mock"] and ctx["tick"] == 1)
    ):
        png_out = ctx.get("last_png")
        b64 = ctx.get("last_b64") or ""
        screen_note = (
            (ctx.get("last_screen_note") or "previous screenshot")
            + " (rate-capped; reused)"
        )
    else:
        png_out, b64, screen_note = prepare_screenshot(png, allow_screens)
        if b64 and len(b64) > GIST_SCREEN_MAX_B64 and not ctx["local_only"]:
            # Too heavy for a gist text file: omit and cap further screenshots.
            screen_note = (
                f"omitted from gist ({screen_note}; base64 was {len(b64)} bytes, "
                f"cap is {GIST_SCREEN_MAX_B64}). Use --out DIR to keep full images."
            )
            b64 = ""
            png_out = None
            ctx["want_fullsize_cap"] = True
            ctx["last_full_screen"] = time.monotonic()
        elif png_out is not None and "could not downscale" in screen_note and not ctx["local_only"]:
            ctx["want_fullsize_cap"] = True
            ctx["last_full_screen"] = time.monotonic()
        elif png_out is not None and "could not downscale" not in screen_note:
            ctx["want_fullsize_cap"] = False
        if b64:
            ctx["last_png"] = png_out
            ctx["last_b64"] = b64
            ctx["last_screen_note"] = screen_note

    recent_row: dict[str, Any] = {
        "tick": tick,
        "ts": utc_stamp(),
        "screen": (status or {}).get("screen") if status else None,
        "focused_element": (status or {}).get("focused_element") if status else None,
        "theme": (status or {}).get("theme") if status else None,
        "active_source": ((status or {}).get("input") or {}).get("active_source") if status else None,
        "error_count": len((status or {}).get("errors") or []) if status else None,
        "status_error": status_error,
        "screenshot": screen_note,
    }
    ctx["recent"].append(recent_row)
    ctx["recent"] = ctx["recent"][-20:]

    return {
        "status": status,
        "status_error": status_error,
        "events": events,
        "crash": crash,
        "png": png_out,
        "b64": b64,
        "screen_note": screen_note,
    }


def _atomic_replace(tmp: Path, path: Path, attempts: int = 6) -> bool:
    """os.replace with a short retry. On Windows a viewer (or antivirus) that has the target open
    makes the replace fail with PermissionError; usually it clears within a moment."""
    for attempt in range(attempts):
        try:
            os.replace(tmp, path)
            return True
        except PermissionError:
            time.sleep(0.05 * (attempt + 1))
    return False


def atomic_write_bytes(path: Path, data: bytes) -> None:
    """Write ``path`` so a reader never sees a half-written file: write ``<name>.tmp``, then replace.

    Retries the replace when the target is locked (Windows). If it stays locked we raise
    PermissionError (an OSError) and leave the old file intact; the caller already treats a
    failed local write as a warning, not a crash. The temp file never outlives the call.
    """
    path = Path(path)
    tmp = path.with_name(path.name + ".tmp")
    try:
        with open(tmp, "wb") as f:
            f.write(data)
        if not _atomic_replace(tmp, path):
            raise PermissionError(f"{path.name} is locked by another program (is it open in a viewer?)")
    finally:
        try:
            if tmp.exists():
                tmp.unlink()
        except OSError:
            pass


def _wt(path: Path, text: str, encoding: str = "utf-8") -> None:
    """Atomic text write with LF line endings on every OS."""
    atomic_write_bytes(path, text.replace("\r\n", "\n").encode(encoding))


def write_local(out_dir: Path, snap: dict[str, Any], ctx: dict[str, Any], summary: str, meta: dict[str, Any], final: bool) -> None:
    out_dir.mkdir(parents=True, exist_ok=True)
    shots = out_dir / "screenshots"
    shots.mkdir(exist_ok=True)
    _wt((out_dir / "SUMMARY.md"), summary, encoding="utf-8")
    _wt((out_dir / "meta.json"), json.dumps(meta, indent=2, sort_keys=True) + "\n", encoding="utf-8")
    _wt((out_dir / "recent.jsonl"), 
        "".join(json.dumps(r, sort_keys=True) + "\n" for r in ctx["recent"]),
        encoding="utf-8",
    )
    _wt((out_dir / "events.log"), snap["events"] or "", encoding="utf-8")
    if snap["status"] is not None:
        _wt((out_dir / "status.json"), 
            json.dumps(snap["status"], indent=2, sort_keys=True) + "\n", encoding="utf-8"
        )
    elif snap["status_error"]:
        _wt((out_dir / "status.json"), 
            json.dumps({"error": snap["status_error"]}, indent=2) + "\n", encoding="utf-8"
        )
    if snap["crash"].strip():
        _wt((out_dir / "crash.txt"), snap["crash"], encoding="utf-8")
    if snap["png"]:
        name = f"{ctx['tick']:04d}.png"
        path = shots / name
        atomic_write_bytes(path, snap["png"])
        atomic_write_bytes(out_dir / "latest.png", snap["png"])
    _wt((out_dir / "screenshot.note.txt"), snap["screen_note"] + "\n", encoding="utf-8")
    if final:
        _wt((out_dir / "ENDED.txt"), 
            f"Session ended {utc_stamp()} after {ctx['tick']} snapshot(s).\n",
            encoding="utf-8",
        )


def parse_args(argv: list[str] | None = None) -> argparse.Namespace:
    p = argparse.ArgumentParser(
        description=(
            "Share a live QDisplay headset session with the team via a secret "
            "GitHub gist, or write the same files to a local folder."
        )
    )
    p.add_argument("--adb", help="Path to the adb binary (otherwise PATH or SideQuest)")
    p.add_argument("-s", "--serial", help="Headset serial when more than one device is connected")
    p.add_argument("--interval", type=float, default=5.0, help="Seconds between pulls (default: 5)")
    p.add_argument("--no-screens", action="store_true", help="Do not capture or upload screenshots")
    p.add_argument("--out", metavar="DIR", help="Write files locally only; do not create a gist")
    p.add_argument("--once", action="store_true", help="Single snapshot, then exit")
    p.add_argument("--mock", action="store_true", help="Generate sample data; no headset required")
    p.add_argument("--ticks", type=int, default=None, help="Stop after N snapshots (short sessions / tests)")
    p.add_argument("--package", default=PACKAGE, help=argparse.SUPPRESS)
    return p.parse_args(argv)


def main(
    argv: list[str] | None = None,
    *,
    stop_event: "threading.Event | None" = None,
    on_url: "Callable[[str, str], None] | None" = None,
    on_message: "Callable[[str, str], None] | None" = None,
    on_tick: "Callable[[int, dict[str, Any]], None] | None" = None,
) -> int:
    """Run a Team link session.

    The optional hooks let another program (the desktop companion) run this
    as a start/stop thread: set ``stop_event`` to end the session cleanly
    (TEAMLINK_OFF + final summary), ``on_url(url, gist_id)`` fires once when
    the gist exists, ``on_message(level, text)`` mirrors console output, and
    ``on_tick(n, snapshot)`` fires after each upload.
    """
    args = parse_args(argv)

    def say(*parts: Any, err: bool = False) -> None:
        text = " ".join(str(x) for x in parts)
        print(text, file=sys.stderr if err else sys.stdout)
        if on_message:
            try:
                on_message("error" if err else "info", text)
            except Exception:
                pass

    if args.interval <= 0:
        say("error: --interval must be positive", err=True)
        return 2

    # Windows consoles often default to a legacy encoding.
    for stream in (sys.stdout, sys.stderr):
        try:
            stream.reconfigure(encoding="utf-8", errors="replace")
        except Exception:
            pass

    local_only = bool(args.out)
    via = None
    if not local_only:
        via, reason = gist_available()
        if not via:
            say(f"error: {reason}", err=True)
            return 2

    adb = None
    device_info = None
    if not args.mock:
        binary = find_adb(args.adb)
        if not binary:
            say(
                "error: adb not found. Install platform-tools and add them to PATH, "
                "install SideQuest, or pass --adb. Or use --mock to try the tool without a headset.",
                err=True,
            )
            return 2
        probe = Adb(binary)
        try:
            devices = probe.devices()
            device_info = pick_device(devices, args.serial)
        except AdbError as exc:
            say(f"error: {exc}", err=True)
            return 2
        adb = Adb(binary, device_info["serial"])
        model = device_info["model"] or "headset"
        say(f"Using {model} via {binary}" + (f" (serial ending {device_info['serial'][-4:]})" if len(device_info["serial"]) >= 4 else ""))
        try:
            if args.once:
                adb.broadcast(ACTION_SNAPSHOT)
                say("Sent TEAMLINK_SNAPSHOT")
            else:
                adb.broadcast(ACTION_ON)
                say("Sent TEAMLINK_ON")
                # Ask for an immediate write so the first pull is not empty.
                try:
                    adb.broadcast(ACTION_SNAPSHOT)
                except AdbError:
                    pass
        except AdbError as exc:
            say(f"error: {exc}", err=True)
            say("Is QDisplay installed and running?", err=True)
            return 2
    else:
        say("Mock mode: no headset will be contacted.")

    started = utc_now()
    out_dir = Path(args.out).expanduser() if args.out else None
    ctx: dict[str, Any] = {
        "tick": 0,
        "mock": args.mock,
        "allow_screens": not args.no_screens,
        "want_fullsize_cap": False,
        "last_full_screen": None,
        "interval": args.interval,
        "adb": adb,
        "once": args.once,
        "local_only": local_only,
        "recent": [],
    }

    gist_id = None
    gist_url = None
    last_snap = None
    exit_code = 0
    turned_off = False

    def shutdown(_signum=None, _frame=None):
        raise KeyboardInterrupt

    try:
        if threading.current_thread() is not threading.main_thread():
            raise RuntimeError('not main thread')
        signal.signal(signal.SIGINT, shutdown)
        for _name in ("SIGTERM", "SIGBREAK"):
            if hasattr(signal, _name):
                signal.signal(getattr(signal, _name), shutdown)
        install_console_close_handler()
    except Exception:
        pass

    try:
        while True:
            ctx["tick"] += 1
            tick = ctx["tick"]
            try:
                snap = collect_snapshot(ctx)
            except AdbError as exc:
                say(f"warning: pull failed: {exc}", err=True)
                snap = {
                    "status": None,
                    "status_error": str(exc),
                    "events": "",
                    "crash": "",
                    "png": None,
                    "b64": "",
                    "screen_note": "pull failed",
                }
            last_snap = snap
            meta = {
                "schema": 1,
                "tool": "qdisplay_teamlink.py",
                "mock": args.mock,
                "tick": tick,
                "started_utc": utc_stamp(started),
                "updated_utc": utc_stamp(),
                "screenshot": snap["screen_note"],
                "package": args.package,
                "once": args.once,
                "ended": False,
            }
            summary = build_summary(
                status=snap["status"],
                status_error=snap["status_error"],
                events=snap["events"],
                crash=snap["crash"],
                screen_note=snap["screen_note"],
                tick=tick,
                started=started,
                ended=None,
                gist_url=gist_url,
                mock=args.mock,
                final=False,
            )
            if out_dir is not None:
                try:
                    write_local(out_dir, snap, ctx, summary, meta, final=False)
                except OSError as exc:  # e.g. Windows: latest.png open in a viewer
                    say(f"warning: could not write a local file this tick: {exc}", err=True)
                say(f"[{tick}] wrote {out_dir}  screen={((snap['status'] or {}).get('screen') or '?')}  {snap['screen_note']}")
                if on_tick:
                    on_tick(tick, snap)
            if not local_only:
                files = gist_files(
                    status=snap["status"],
                    status_error=snap["status_error"],
                    events=snap["events"],
                    crash=snap["crash"],
                    b64=snap["b64"],
                    screen_note=snap["screen_note"],
                    recent=ctx["recent"],
                    summary=summary,
                    meta=meta,
                )
                desc = (
                    "QDisplay Team link session (secret/unlisted). "
                    f"Started {display_times(started)[1]}. Delete after the session."
                )
                if args.mock:
                    desc = "[mock data] " + desc
                try:
                    if gist_id is None:
                        result = gist_create(desc, files, via)
                        gist_id = result.get("id")
                        gist_url = result.get("html_url") or result.get("url")
                        if not gist_id or not gist_url:
                            raise RuntimeError("gist create returned no id/url")
                        say("Secret gist created. Paste this URL to the team:")
                        print_gist_url(gist_url)
                        if on_url:
                            on_url(gist_url, gist_id)
                    else:
                        result = gist_update(gist_id, files, via)
                        gist_url = result.get("html_url") or gist_url
                    screen = (snap["status"] or {}).get("screen") or "?"
                    say(f"[{tick}] updated gist  screen={screen}  {snap['screen_note']}")
                    if on_tick:
                        on_tick(tick, snap)
                except Exception as exc:
                    say(f"error: gist upload failed: {_scrub(str(exc))}", err=True)
                    exit_code = 1
                    if gist_id is None:
                        # First tick failed: no point looping without a place to publish.
                        break

            stop = args.once or (args.ticks is not None and tick >= args.ticks)
            if stop:
                break
            if stop_event is not None:
                if stop_event.wait(args.interval):
                    break
            else:
                time.sleep(args.interval)
    except KeyboardInterrupt:
        say("\nStopping…")
    finally:
        if adb is not None and not args.once:
            try:
                adb.broadcast(ACTION_OFF)
                turned_off = True
                say("Sent TEAMLINK_OFF")
            except AdbError as exc:
                say(f"warning: TEAMLINK_OFF failed: {exc}", err=True)
        ended = utc_now()
        if last_snap is not None:
            meta = {
                "schema": 1,
                "tool": "qdisplay_teamlink.py",
                "mock": args.mock,
                "tick": ctx["tick"],
                "started_utc": utc_stamp(started),
                "updated_utc": utc_stamp(ended),
                "ended_utc": utc_stamp(ended),
                "screenshot": last_snap["screen_note"],
                "package": args.package,
                "once": args.once,
                "ended": True,
                "teamlink_off_sent": turned_off,
            }
            summary = build_summary(
                status=last_snap["status"],
                status_error=last_snap["status_error"],
                events=last_snap["events"],
                crash=last_snap["crash"],
                screen_note=last_snap["screen_note"],
                tick=ctx["tick"],
                started=started,
                ended=ended,
                gist_url=gist_url,
                mock=args.mock,
                final=True,
            )
            if out_dir is not None:
                try:
                    write_local(out_dir, last_snap, ctx, summary, meta, final=True)
                except Exception as exc:
                    say(f"warning: could not write final local summary: {exc}", err=True)
            if not local_only and gist_id:
                files = gist_files(
                    status=last_snap["status"],
                    status_error=last_snap["status_error"],
                    events=last_snap["events"],
                    crash=last_snap["crash"],
                    b64=last_snap["b64"],
                    screen_note=last_snap["screen_note"],
                    recent=ctx["recent"],
                    summary=summary,
                    meta=meta,
                )
                try:
                    gist_update(gist_id, files, via, description=None)
                    say("Wrote final summary to the gist.")
                except Exception as exc:
                    say(f"warning: could not write final gist summary: {_scrub(str(exc))}", err=True)
        if gist_url:
            say("Session gist:")
            print_gist_url(gist_url)
            say("Delete it when you are done:  gh gist delete", gist_id)
        if out_dir is not None:
            say(f"Local files: {out_dir}")
    return exit_code


if __name__ == "__main__":
    sys.exit(main())
