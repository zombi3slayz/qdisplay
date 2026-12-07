# Copyright 2026 QDisplay contributors
# SPDX-License-Identifier: Apache-2.0
"""One-click recovery: uninstall our apps and restore stock home.

Conservative by design. We never flash firmware, never factory-reset, and
never disable system packages. If our home app was registered as a launcher
(the optional launcher build variant), we try to clear that default (the HOME
role only; we never run ``set-home-activity`` or guess a replacement component)
and re-enable ``com.oculus.vrshell`` only if it is disabled.

Confirmation phrase: ``RECOVER`` (CLI ``--confirm RECOVER``; the dashboard asks for the same phrase).
"""

from __future__ import annotations

from dataclasses import dataclass, field

from qdisplay_core.apk.manager import ApkManager
from qdisplay_core.constants import HOME_PACKAGE, OUR_PACKAGES, STOCK_HOME_PACKAGE

CONFIRM_PHRASE = "RECOVER"


@dataclass
class RecoveryStep:
    title: str
    ok: bool
    detail: str


@dataclass
class RecoveryReport:
    ok: bool
    steps: list[RecoveryStep] = field(default_factory=list)
    aborted: str | None = None

    def add(self, title: str, ok: bool, detail: str) -> None:
        self.steps.append(RecoveryStep(title, ok, detail))


def recover_stock_home(
    runner,
    serial: str,
    *,
    confirm: str,
    manager: ApkManager | None = None,
) -> RecoveryReport:
    report = RecoveryReport(ok=False)
    if confirm != CONFIRM_PHRASE:
        report.aborted = f"confirmation does not match {CONFIRM_PHRASE!r}; nothing was changed"
        return report

    mgr = manager or ApkManager(runner)

    # 1. Clear our package as the default HOME / role holder, if set.
    resolved = runner.run(
        ["shell", "cmd", "package", "resolve-activity", "--brief", "-c", "android.intent.category.HOME"],
        serial=serial,
        timeout=30,
    )
    report.add("inspect default HOME", resolved.ok, (resolved.stdout or resolved.stderr).strip()[:1000])
    if HOME_PACKAGE in (resolved.stdout or ""):
        # Android 10+ role; best effort (we never guess a replacement home component).
        role = runner.run(
            ["shell", "cmd", "role", "remove-role-holder", "android.app.role.HOME", HOME_PACKAGE],
            serial=serial,
            timeout=30,
        )
        report.add(
            "clear HOME role",
            True,  # best effort: command may not exist
            (role.stdout or role.stderr or f"exit {role.returncode}").strip()[:1000],
        )
    else:
        report.add(
            "default HOME",
            True,
            "Our home package is not the default HOME activity; leaving the system default as-is.",
        )

    # 2. Re-enable the stock shell only if it is disabled.
    disabled = runner.run(["shell", "pm", "list", "packages", "-d"], serial=serial, timeout=30)
    disabled_text = disabled.stdout or ""
    if STOCK_HOME_PACKAGE in disabled_text:
        en = runner.run(["shell", "pm", "enable", STOCK_HOME_PACKAGE], serial=serial, timeout=30)
        report.add(
            f"re-enable {STOCK_HOME_PACKAGE}",
            en.ok or "enabled" in (en.stdout or "").lower(),
            (en.stdout or en.stderr).strip()[:1000],
        )
    else:
        report.add(
            f"{STOCK_HOME_PACKAGE}",
            True,
            "Stock home package is not in the disabled list; not changing its enabled state.",
        )

    # 3. Uninstall our three packages (already-absent is success).
    all_uninstalled = True
    for pkg in OUR_PACKAGES:
        try:
            text = mgr.uninstall(serial, pkg)
            ok = True
            detail = text or "uninstalled (or was not present)"
        except Exception as exc:
            ok = False
            all_uninstalled = False
            detail = str(exc)
        report.add(f"uninstall {pkg}", ok, detail)
        if not ok:
            all_uninstalled = False

    report.ok = all_uninstalled
    return report
