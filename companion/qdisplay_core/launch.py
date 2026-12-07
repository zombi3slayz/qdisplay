# Copyright 2026 QDisplay contributors
# SPDX-License-Identifier: Apache-2.0
"""Launch the Monitor APK the same way the home app does.

When ``io.github.zombi3slayz.qdisplay.monitor`` is installed (detected with
``pm path``, falling back to ``pm list packages``), we start
``am start -n io.github.zombi3slayz.qdisplay.monitor/.LaunchActivity`` and pass
the same ``display.*`` / ``source`` string extras as
``Shortcuts.putMonitorExtras``.

The home placeholder ``MonitorActivity`` is not exported (since bb0c7b7) and is
never targeted with ``-n``. HomeActivity has no exported extra that opens
Monitor, so if the Monitor APK is missing we return a clear
"Monitor app not installed" result instead of guessing a component.
"""
from __future__ import annotations

from dataclasses import dataclass, field

from qdisplay_core.constants import (
    MONITOR_ACTION,
    MONITOR_EXTRA_DEFAULTS,
    MONITOR_EXTRA_VALUES,
    MONITOR_LAUNCH_COMPONENT,
    MONITOR_PACKAGE,
)

NOT_INSTALLED_MESSAGE = (
    "Monitor app not installed. Install io.github.zombi3slayz.qdisplay.monitor "
    "to use Monitor mode. The home app's placeholder is not exported and is "
    "never opened from the companion; there is no exported home extra that "
    "opens Monitor either."
)


@dataclass
class MonitorLaunchResult:
    ok: bool
    installed: bool
    message: str
    extras: dict[str, str] = field(default_factory=dict)
    component: str | None = None


def normalize_monitor_source(monitor_source: str) -> str:
    """Match Shortcuts.monitorSourceExtra (without conn.display_pref, which lives only on the headset)."""
    v = (monitor_source or "").lower()
    if "ask" in v:
        return "ask"
    if "wireless" in v:
        return "wireless"
    if "hdmi" in v and "wired" not in v:
        return "hdmi"
    if "wired" in v or "usb" in v:
        return "usb"
    return "auto"


def resolve_monitor_extras(overrides: dict[str, str] | None = None) -> dict[str, str]:
    """Return the six extras the home app sends, with Prefs defaults unless overridden."""
    extras = dict(MONITOR_EXTRA_DEFAULTS)
    explicit_source = False
    if overrides:
        for key, raw in overrides.items():
            if raw is None or raw == "":
                continue
            value = str(raw)
            if key not in MONITOR_EXTRA_VALUES:
                raise ValueError(
                    f"unknown Monitor extra {key!r}; allowed: {', '.join(MONITOR_EXTRA_VALUES)}"
                )
            if value not in MONITOR_EXTRA_VALUES[key]:
                raise ValueError(
                    f"invalid value for {key}: {value!r} (expected one of {', '.join(MONITOR_EXTRA_VALUES[key])})"
                )
            extras[key] = value
            if key == "source":
                explicit_source = True
        if not explicit_source:
            extras["source"] = normalize_monitor_source(extras["monitor.source"])
    return extras


def monitor_installed(runner, serial: str) -> bool:
    """True if the Monitor APK is present. Uses ``pm path``, then ``pm list packages``."""
    path = runner.run(["shell", "pm", "path", MONITOR_PACKAGE], serial=serial, timeout=30)
    text = path.stdout or ""
    if path.ok and "package:" in text and MONITOR_PACKAGE in text:
        return True
    listed = runner.run(["shell", "pm", "list", "packages"], serial=serial, timeout=30)
    for line in (listed.stdout or "").splitlines():
        if line.strip() == f"package:{MONITOR_PACKAGE}":
            return True
    return False


def monitor_start_argv(extras: dict[str, str]) -> list[str]:
    args = ["shell", "am", "start", "-n", MONITOR_LAUNCH_COMPONENT, "-a", MONITOR_ACTION]
    for key in MONITOR_EXTRA_VALUES:
        args.extend(["--es", key, extras[key]])
    return args


def launch_monitor(runner, serial: str, *, extras: dict[str, str] | None = None) -> MonitorLaunchResult:
    """Start Monitor mode, or report that the Monitor APK is not installed."""
    if not monitor_installed(runner, serial):
        return MonitorLaunchResult(ok=False, installed=False, message=NOT_INSTALLED_MESSAGE)
    resolved = resolve_monitor_extras(extras)
    argv = monitor_start_argv(resolved)
    result = runner.run(argv, serial=serial, timeout=30)
    text = (result.stdout or result.stderr or "").strip()
    if not text:
        text = "Monitor started" if result.ok else "am start failed"
    ok = result.ok and "Error" not in text
    if ok and "Starting:" not in text:
        text = f"Started {MONITOR_LAUNCH_COMPONENT}. {text}".strip()
    return MonitorLaunchResult(
        ok=ok,
        installed=True,
        message=text,
        extras=resolved,
        component=MONITOR_LAUNCH_COMPONENT,
    )
