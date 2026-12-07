# Copyright 2026 QDisplay contributors
# SPDX-License-Identifier: Apache-2.0
"""The ONLY adb commands the companion (web dashboard, CLI, and core library) will run.

``guard(args)`` takes the adb arguments after any ``-s SERIAL`` and raises
:class:`Unsafe` unless they match an explicit pattern. Every runner the
dashboard and the CLI hand to the core goes through it (including the mock
headset), so a bug or a bad request cannot reach ``reboot``, ``fastboot``,
``flash``, ``su``, ``settings``, ``setprop``, ``rm`` and friends.

Package scope is exactly our three apps: ``io.github.zombi3slayz.qdisplay``
(home), ``.qui`` and ``.monitor``. Anything else (``com.oculus.*`` included)
is refused, with one narrow exception: re-enabling ``com.oculus.vrshell`` if
it was disabled, which is what recovery needs.
"""
from __future__ import annotations

import re

from qdisplay_core.constants import (
    HOME_PACKAGE,
    MONITOR_ACTION,
    MONITOR_EXTRA_VALUES,
    MONITOR_LAUNCH_COMPONENT,
    OUR_PACKAGES,
    STOCK_HOME_PACKAGE,
)


class Unsafe(RuntimeError):
    pass


_PKG = re.escape(HOME_PACKAGE)  # the home package (historic name in the dashboard)
_ANY = "(?:" + "|".join(re.escape(p) for p in sorted(OUR_PACKAGES, key=len, reverse=True)) + ")"
_VRSHELL = re.escape(STOCK_HOME_PACKAGE)
_FILES = rf"/sdcard/Android/data/{_ANY}/files"

_SHELL_ALLOWED = [
    re.compile(r"^getprop$"),
    re.compile(r"^getprop ro\.[A-Za-z0-9_.]{1,80}$"),
    re.compile(r"^dumpsys battery$"),
    re.compile(rf"^dumpsys package {_ANY}$"),
    re.compile(rf"^pm list packages( {_PKG})?$"),
    re.compile(r"^pm list packages -d$"),
    re.compile(rf"^pm path {_ANY}$"),
    re.compile(rf"^pm clear {_PKG}$"),
    re.compile(rf"^pm enable {_VRSHELL}$"),  # recovery only: re-enable stock home if it was disabled
    re.compile(rf"^pidof {_ANY}$"),
    re.compile(r"^df -h$"),
    re.compile(rf"^am start -n {_PKG}/\.HomeActivity -a android\.intent\.action\.MAIN "
               r"-c android\.intent\.category\.LAUNCHER$"),
    # Monitor is allowed only via the structured parser below (explicit
    # .monitor/.LaunchActivity + the home app's --es extras). The implicit
    # MONITOR action alone, and the non-exported home placeholder, are refused.
    re.compile(rf"^am force-stop {_PKG}$"),
    re.compile(rf"^am broadcast -p {_PKG} -a {_PKG}\.TEAMLINK_(ON|OFF|SNAPSHOT)$"),
    # Settings bridge: package-scoped, action namespaced to the home package.
    re.compile(rf"^am broadcast -p {_ANY} -a {_PKG}\.(EXPORT|IMPORT)_SETTINGS$"),
    re.compile(rf"^mkdir -p {_FILES}/import$"),
    re.compile(r"^ip -f inet addr show wlan0$"),
    # Recovery (read-mostly): inspect and clear OUR HOME role only.
    re.compile(r"^cmd package resolve-activity --brief -c android\.intent\.category\.HOME$"),
    re.compile(rf"^cmd role remove-role-holder android\.app\.role\.HOME {_ANY}$"),
    # Debuggable builds only: read the settings prefs file (never write).
    re.compile(rf"^run-as {_ANY} cat (?:/data/data/{_ANY}/shared_prefs/qdisplay\.xml|shared_prefs/qdisplay\.xml)$"),
]
_TEAMLINK_FILE = rf"/sdcard/Android/data/{_PKG}/files/teamlink/[A-Za-z0-9_.-]+"
_EXEC_OUT_ALLOWED = [
    re.compile(r"^screencap -p$"),
    # Preferred: one exec-out argument, sh -c 'cat -- /path ...'
    re.compile(rf"^sh -c '(?:cat|tail -c [0-9]+) -- {_TEAMLINK_FILE} 2>/dev/null \|\| true'$"),
    # Legacy three-argv form (still accepted so older callers keep working)
    re.compile(rf"^sh -c (?:cat|tail -c [0-9]+) -- '{_TEAMLINK_FILE}' 2>/dev/null \|\| true$"),
]
_PULL_REMOTE = [
    re.compile(rf"^{_FILES}/(?:settings-export|qdisplay-settings|monitor-settings)\.json$"),
    re.compile(rf"^{_FILES}/logs/[A-Za-z0-9_.-]+\.log$"),
    re.compile(rf"^{_FILES}/teamlink/?$"),
    re.compile(rf"^{_FILES}/teamlink/[A-Za-z0-9_.-]+$"),
    # The installed APK, as listed by `pm path` (archive-before-update).
    re.compile(r"^/data/app/[A-Za-z0-9_=~./-]+\.apk$"),
]
_PUSH_REMOTE = re.compile(rf"^{_FILES}/(?:import/settings|theme_tokens|monitor-settings)\.json$")
_DENY = re.compile(
    r"\b(fastboot|flash|flashing|bootloader|reboot|recovery|sideload|oem|unlock|wipe|"
    r"factory|setprop|settings|remount|disable-verity|root|su|dd|mount|rm)\b",
    re.I,
)
_ADDR = re.compile(r"^[A-Za-z0-9][A-Za-z0-9.\-]*:[0-9]{1,5}$", re.ASCII)
_LOGCAT_SPEC = re.compile(r"^(\*|[A-Za-z0-9_.]+):[VDIWEFS]$", re.ASCII)
_TCP = re.compile(r"^tcp:([0-9]{1,5})$", re.ASCII)


def valid_addr(addr: str) -> bool:
    """host:port with an ASCII host and a port from 1 to 65535."""
    if not addr or not addr.isascii() or len(addr) > 80 or not _ADDR.match(addr):
        return False
    return 1 <= int(addr.rsplit(":", 1)[1]) <= 65535


def ascii_digits(s: str, n: int | None = None) -> bool:
    return s.isascii() and s.isdigit() and (n is None or len(s) == n)


def _tcp_port(spec: str) -> int | None:
    m = _TCP.match(spec)
    if not m:
        return None
    port = int(m.group(1))
    return port if 1024 <= port <= 65535 else None


def _plain_local(path: str) -> bool:
    """A local file argument: non-empty, no leading dash, no NUL or newline."""
    return bool(path) and not path.startswith("-") and "\x00" not in path and "\n" not in path


def _allowed_monitor_start(rest: list[str]) -> bool:
    """``am start -n <monitor>/.LaunchActivity [-a MONITOR] (--es KEY VALUE)*``.

    Values must be exactly the enums the home app sends. The home placeholder
    ``.MonitorActivity`` is never allowed. Parsed as argv so values may contain
    spaces (``1.5 m``, ``PC wired (USB)``) without joining them first.
    """
    if len(rest) < 4 or rest[:3] != ["am", "start", "-n"]:
        return False
    if rest[3] != MONITOR_LAUNCH_COMPONENT:
        return False
    i = 4
    if i + 1 < len(rest) and rest[i] == "-a":
        if rest[i + 1] != MONITOR_ACTION:
            return False
        i += 2
    seen: set[str] = set()
    while i < len(rest):
        if i + 2 >= len(rest) or rest[i] != "--es":
            return False
        key, value = rest[i + 1], rest[i + 2]
        allowed = MONITOR_EXTRA_VALUES.get(key)
        if not allowed or value not in allowed or key in seen:
            return False
        seen.add(key)
        i += 3
    return True


def guard(args: list[str]) -> None:
    """Raise Unsafe unless ``args`` (the adb arguments after any -s serial) is allowed."""
    a = [str(x) for x in args]
    if not a:
        raise Unsafe("empty adb command")
    sub, rest = a[0], a[1:]
    if sub in ("devices", "get-state", "version", "start-server"):
        return
    if sub == "shell":
        if rest[:2] == ["am", "start"] and _allowed_monitor_start(rest):
            return
        cmd = " ".join(rest)
        if _DENY.search(cmd):  # defense in depth, device-side commands only
            raise Unsafe(f"blocked adb shell command: {cmd[:80]}")
        if any(p.match(cmd) for p in _SHELL_ALLOWED):
            return
        raise Unsafe(f"blocked adb shell command: {cmd[:80]}")
    if sub == "exec-out":
        cmd = " ".join(rest)
        if _DENY.search(cmd):
            raise Unsafe(f"blocked adb exec-out command: {cmd[:80]}")
        if any(p.match(cmd) for p in _EXEC_OUT_ALLOWED):
            return
        raise Unsafe(f"blocked adb exec-out command: {cmd[:80]}")
    if sub == "install":
        if len(rest) == 2 and rest[0] == "-r" and rest[1].lower().endswith(".apk") and _plain_local(rest[1]):
            return
        if len(rest) == 3 and rest[:2] == ["-r", "-d"] and rest[2].lower().endswith(".apk") and _plain_local(rest[2]):
            return  # downgrade (rollback); the caller must have confirmed
        raise Unsafe("only `adb install -r [-d] <file.apk>` is allowed")
    if sub == "uninstall":
        if len(rest) == 1 and re.fullmatch(_ANY, rest[0]):
            return
        raise Unsafe("can only uninstall io.github.zombi3slayz.qdisplay, .qui or .monitor")
    if sub == "pull":
        if len(rest) == 2 and _plain_local(rest[1]) and ".." not in rest[0] \
                and any(p.match(rest[0]) for p in _PULL_REMOTE):
            return
        raise Unsafe("blocked adb pull")
    if sub == "push":
        if len(rest) == 2 and rest[0].lower().endswith(".json") and _plain_local(rest[0]) \
                and _PUSH_REMOTE.match(rest[1]):
            return
        raise Unsafe("blocked adb push")
    if sub == "bugreport":
        if len(rest) == 1 and rest[0].lower().endswith(".zip") and _plain_local(rest[0]):
            return
        raise Unsafe("blocked adb bugreport")
    if sub == "reverse":
        if len(rest) == 2 and rest[0] == rest[1] and _tcp_port(rest[0]):
            return
        if len(rest) == 2 and rest[0] == "--remove" and _tcp_port(rest[1]):
            return
        if rest == ["--list"]:
            return
        raise Unsafe("blocked adb reverse")
    if sub == "tcpip":
        if len(rest) == 1 and ascii_digits(rest[0]) and 1024 <= int(rest[0]) <= 65535:
            return
        raise Unsafe("bad tcpip port")
    if sub == "connect" or sub == "disconnect":
        if len(rest) <= 1 and all(valid_addr(x) for x in rest) and (sub == "disconnect" or rest):
            return
        raise Unsafe("bad address")
    if sub == "pair":
        if len(rest) == 2 and valid_addr(rest[0]) and ascii_digits(rest[1], 6):
            return
        raise Unsafe("bad pairing arguments")
    if sub == "logcat":
        i = 0
        while i < len(rest):
            tok = rest[i]
            if tok == "-v" and i + 1 < len(rest) and rest[i + 1] in ("time", "threadtime"):
                i += 2
            elif tok == "-T" and i + 1 < len(rest) and ascii_digits(rest[i + 1]):
                i += 2
            elif tok == "--pid" and i + 1 < len(rest) and ascii_digits(rest[i + 1]):
                i += 2
            elif tok in ("-c", "-d"):
                i += 1
            elif _LOGCAT_SPEC.match(tok):
                i += 1
            else:
                raise Unsafe(f"blocked logcat argument: {tok[:40]}")
        return
    raise Unsafe(f"blocked adb subcommand: {sub}")
