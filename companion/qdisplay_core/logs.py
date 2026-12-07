# Copyright 2026 QDisplay contributors
# SPDX-License-Identifier: Apache-2.0
"""Pull app logs, a filtered logcat, Team link files, and an optional bugreport.

Team link and other export files live in each app's external files dir,
for example ``/sdcard/Android/data/<package>/files/teamlink/``. The set of
packages is configurable (home, Q-UI, and Monitor by default).
"""

from __future__ import annotations

from dataclasses import dataclass, field
from pathlib import Path

from qdisplay_core.constants import (
    HOME_PACKAGE,
    LOGCAT_TAGS,
    OUR_PACKAGES,
    app_log_remote_path,
    teamlink_remote_dir,
)
from qdisplay_core.paths import ensure_dir, pulled_logs_dir, timestamp_label


@dataclass
class LogPull:
    folder: Path
    files: list[Path]
    notes: list[str]
    packages: tuple[str, ...] = field(default_factory=tuple)


def logcat_filter_args(tags: tuple[str, ...] = LOGCAT_TAGS) -> list[str]:
    """Build ``logcat -d`` tag filters (ends with a silent catch-all)."""
    return [f"{tag}:D" for tag in tags] + ["*:S"]


def collect_logs(
    runner,
    serial: str,
    *,
    dest_root: Path | None = None,
    include_bugreport: bool = False,
    label: str | None = None,
    packages: tuple[str, ...] | None = None,
) -> LogPull:
    packages = tuple(packages) if packages is not None else OUR_PACKAGES
    folder = ensure_dir((dest_root or pulled_logs_dir()) / (label or f"{serial}_{timestamp_label()}"))
    notes: list[str] = []
    files: list[Path] = []

    for pkg in packages:
        slug = pkg.rsplit(".", 1)[-1]
        app_log = folder / f"{slug}.log"
        remote_log = app_log_remote_path(pkg, "qdisplay.log" if pkg == HOME_PACKAGE else f"{slug}.log")
        pulled = runner.run(["pull", remote_log, str(app_log)], serial=serial, timeout=60)
        if pulled.ok and app_log.is_file() and app_log.stat().st_size > 0:
            files.append(app_log)
        else:
            notes.append(f"app log not pulled for {pkg} ({remote_log})")

        team_dir = folder / f"teamlink-{slug}"
        remote_team = teamlink_remote_dir(pkg)
        team = runner.run(["pull", remote_team, str(team_dir)], serial=serial, timeout=60)
        if team.ok and team_dir.exists():
            found = sorted(p for p in team_dir.rglob("*") if p.is_file())
            files.extend(found)
            if not found:
                notes.append(f"empty teamlink folder for {pkg}")
        else:
            notes.append(f"no teamlink folder for {pkg} (normal if Team link is off)")

    pids = _pids(runner, serial, packages)
    logcat_path = folder / "logcat-filtered.txt"
    args = ["logcat", "-d"]
    if pids:
        for pid in pids:
            args += ["--pid", pid]
    else:
        args += logcat_filter_args()
    result = runner.run(args, serial=serial, timeout=60)
    logcat_path.write_text(result.stdout or result.stderr, encoding="utf-8", errors="replace")
    files.append(logcat_path)
    if not result.ok:
        notes.append(f"logcat exited {result.returncode}")

    if include_bugreport:
        dest = folder / "bugreport.zip"
        br = runner.run(["bugreport", str(dest)], serial=serial, timeout=600)
        if br.ok and dest.is_file():
            files.append(dest)
        else:
            notes.append(f"bugreport failed: {(br.stderr or br.stdout).strip() or f'exit {br.returncode}'}")
            notes.append("A full bugreport includes a lot of device state. Keep it private.")

    (folder / "README.txt").write_text(
        "QDisplay companion log pull\n"
        f"packages: {', '.join(packages)}\n"
        "Do not post serial numbers or bugreports in public issues or chat.\n",
        encoding="utf-8",
    )
    return LogPull(folder=folder, files=files, notes=notes, packages=packages)


def _pids(runner, serial: str, packages: tuple[str, ...]) -> list[str]:
    pids: list[str] = []
    for pkg in packages:
        result = runner.run(["shell", "pidof", pkg], serial=serial, timeout=15)
        for tok in (result.stdout or "").split():
            if tok.isdigit():
                pids.append(tok)
    return pids
