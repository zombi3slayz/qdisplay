# Copyright 2026 QDisplay contributors
# SPDX-License-Identifier: Apache-2.0
"""Command-line interface. All device work goes through the core library."""

from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

from qdisplay_core import __version__
from qdisplay_core.adb.devices import list_devices, require_usable
from qdisplay_core.launch import launch_monitor
from qdisplay_core.adb.find import find_adb
from qdisplay_core.adb.runner import AdbError, GuardedRunner, RealAdbRunner
from qdisplay_core.apk.manager import ApkManager
from qdisplay_core.apk.releases import ManifestError, load_releases, resolve_manifest
from qdisplay_core.constants import (
    APP_KEYS,
    HOME_PACKAGE,
    MONITOR_ACTION,
    MONITOR_EXTRA_VALUES,
    MONITOR_LAUNCH_COMPONENT,
    MONITOR_PACKAGE,
    OUR_PACKAGES,
    PACKAGE_TO_KEY,
)
from qdisplay_core.device_info import collect_device_info
from qdisplay_core.logs import collect_logs
from qdisplay_core.operations import log_operation
from qdisplay_core.recovery import CONFIRM_PHRASE, recover_stock_home
from qdisplay_core.settings import SettingsError, SettingsStore
from qdisplay_core.signing import compare_installed_signatures
from qdisplay_core.video.sender import SenderConfig, VideoSenderStub


def build_parser() -> argparse.ArgumentParser:
    p = argparse.ArgumentParser(
        prog="python3 -m qdisplay_core",
        description="QDisplay PC companion: detect a Quest over ADB, install and "
        "roll back APKs, back up settings, pull logs, and recover stock home.",
    )
    p.add_argument("--version", action="version", version=f"qdisplay-companion {__version__}")
    p.add_argument("--adb", help="Path to adb (otherwise SideQuest, PATH, or the Android SDK)")
    p.add_argument("--serial", "-s", help="ADB serial when more than one device is attached")
    p.add_argument(
        "--allow-protected",
        action="store_true",
        help="Permit mutating commands on a Quest 3-family headset (off by default)",
    )
    sub = p.add_subparsers(dest="cmd", required=True)

    sub.add_parser("devices", help="List ADB devices and classify Quest headsets")
    sub.add_parser("info", help="Show model, OS, battery, storage, and our app versions")

    inst = sub.add_parser(
        "install",
        help="Install or update an APK, verified against a releases manifest (qdisplay-releases-v1)",
    )
    inst.add_argument("apk", type=Path, help="APK file")
    inst.add_argument(
        "--manifest",
        type=Path,
        help="releases JSON (default: releases.json beside the APK, then ~/QDisplay/releases.json)",
    )
    inst.add_argument("--sha256", help="Expected SHA-256 (hex) instead of a manifest")
    inst.add_argument(
        "--allow-unverified",
        action="store_true",
        help="Install WITHOUT a manifest entry (override; off by default; a SHA-256 mismatch is still refused)",
    )
    inst.add_argument("--allow-downgrade", action="store_true", help="Use adb install -r -d")

    upd = sub.add_parser("update", help="Install the latest (or a given) release from a manifest")
    upd.add_argument("--manifest", type=Path, required=True)
    upd.add_argument("--app", choices=list(APP_KEYS), default="home")
    upd.add_argument("--version-code", type=int)
    upd.add_argument("--allow-downgrade", action="store_true")

    rb = sub.add_parser("rollback", help="Install a previously archived APK (downgrade)")
    rb.add_argument("--app", choices=list(APP_KEYS), default="home")
    rb.add_argument("--version-code", type=int)
    rb.add_argument("--archive-dir", type=Path)

    un = sub.add_parser("uninstall", help="Uninstall one of our packages")
    un.add_argument("--app", choices=list(APP_KEYS), default="home")
    un.add_argument("--confirm", help=f"Must be 'uninstall <package>' (e.g. uninstall {HOME_PACKAGE})")

    bk = sub.add_parser("backup-settings", help="Trigger EXPORT_SETTINGS and pull the JSON (secrets stripped)")
    bk.add_argument("--out", type=Path)
    bk.add_argument("--package", default=HOME_PACKAGE, help="Package whose external files dir is used")

    rs = sub.add_parser("restore-settings", help="Stage a settings file; confirm the import on the headset")
    rs.add_argument("file", type=Path)
    rs.add_argument("--package", default=HOME_PACKAGE)

    lg = sub.add_parser("logs", help="Pull app logs, Team link files, and a filtered logcat")
    lg.add_argument("--out", type=Path, help="Parent folder for the timestamped pull")
    lg.add_argument("--bugreport", action="store_true", help="Also capture adb bugreport (large, private)")
    lg.add_argument("--package", action="append", dest="packages", help="Limit to one or more packages (repeatable)")

    rec = sub.add_parser("recover", help="Uninstall our apps and restore stock home (confirmation required)")
    rec.add_argument("--confirm", required=True, help=f"Must be {CONFIRM_PHRASE}")

    sub.add_parser("launch", help="Start the home app")
    mon = sub.add_parser("monitor", help=f"Start {MONITOR_LAUNCH_COMPONENT} if the Monitor APK is installed")
    mon.add_argument("--source", choices=MONITOR_EXTRA_VALUES["source"], help="Normalised source extra (default: derived from monitor.source)")
    mon.add_argument("--screen-size", dest="screen_size", choices=MONITOR_EXTRA_VALUES["display.screen_size"])
    mon.add_argument("--distance", choices=MONITOR_EXTRA_VALUES["display.distance"])
    mon.add_argument("--curvature", choices=MONITOR_EXTRA_VALUES["display.curvature"])
    mon.add_argument("--theme", choices=MONITOR_EXTRA_VALUES["display.theme"])
    mon.add_argument("--monitor-source", dest="monitor_source", choices=MONITOR_EXTRA_VALUES["monitor.source"])

    st = sub.add_parser("stream", help="Start or stop the desktop video-sender stub (QDMP)")
    st.add_argument("--stop", action="store_true")
    st.add_argument("--port", type=int, default=47800)
    st.add_argument("--codec", default="auto", choices=["auto", "h264", "hevc"])
    st.add_argument("--size", default="1920x1080")
    st.add_argument("--fps", type=int, default=60)
    st.add_argument("--adb-reverse", action="store_true", help="Set adb reverse tcp:PORT tcp:PORT (idempotent) for USB")

    return p


def main(argv: list[str] | None = None) -> int:
    args = build_parser().parse_args(argv)
    try:
        runner = _runner(args.adb)
        if args.cmd == "devices":
            return _cmd_devices(runner, args.adb)
        if args.cmd == "stream" and args.stop:
            print("Video sender stub is not a daemon in the CLI; nothing to stop.")
            return 0

        mutating = args.cmd in {
            "install",
            "update",
            "rollback",
            "uninstall",
            "backup-settings",
            "restore-settings",
            "recover",
            "launch",
            "monitor",
        }
        devices = list_devices(runner)
        if args.cmd == "stream" and not args.stop:
            # Stream can run without a headset (Wi-Fi discovery); still try to resolve.
            try:
                dev = require_usable(devices, args.serial, allow_protected=args.allow_protected, mutating=False)
                serial = dev.serial
            except AdbError:
                serial = args.serial
            return _cmd_stream(args, serial, runner)

        dev = require_usable(
            devices,
            args.serial,
            allow_protected=args.allow_protected,
            mutating=mutating and args.cmd not in {"backup-settings", "info", "logs"},
        )
        # logs / info / backup are read-ish; backup broadcasts but is not a "protected experiment"
        if args.cmd in {"info", "logs", "backup-settings"} and dev.protected:
            print(f"note: {dev.display_name} is protected; only read / backup operations will run.", file=sys.stderr)

        if args.cmd == "info":
            return _cmd_info(runner, dev.serial)
        if args.cmd == "install":
            return _cmd_install(runner, dev.serial, args)
        if args.cmd == "update":
            return _cmd_update(runner, dev.serial, args)
        if args.cmd == "rollback":
            return _cmd_rollback(runner, dev.serial, args)
        if args.cmd == "uninstall":
            return _cmd_uninstall(runner, dev.serial, args)
        if args.cmd == "backup-settings":
            return _cmd_backup(runner, dev.serial, args)
        if args.cmd == "restore-settings":
            return _cmd_restore(runner, dev.serial, args)
        if args.cmd == "logs":
            return _cmd_logs(runner, dev.serial, args)
        if args.cmd == "recover":
            return _cmd_recover(runner, dev.serial, args, dev)
        if args.cmd == "launch":
            r = runner.run(
                [
                    "shell", "am", "start", "-n", f"{HOME_PACKAGE}/.HomeActivity",
                    "-a", "android.intent.action.MAIN", "-c", "android.intent.category.LAUNCHER",
                ],
                serial=dev.serial,
            )
            print((r.stdout or r.stderr).strip())
            return 0 if r.ok else 1
        if args.cmd == "monitor":
            overrides = {}
            if getattr(args, "screen_size", None):
                overrides["display.screen_size"] = args.screen_size
            if getattr(args, "distance", None):
                overrides["display.distance"] = args.distance
            if getattr(args, "curvature", None):
                overrides["display.curvature"] = args.curvature
            if getattr(args, "theme", None):
                overrides["display.theme"] = args.theme
            if getattr(args, "monitor_source", None):
                overrides["monitor.source"] = args.monitor_source
            if getattr(args, "source", None):
                overrides["source"] = args.source
            result = launch_monitor(runner, dev.serial, extras=overrides or None)
            print(result.message)
            if not result.installed:
                print(
                    "Install the Monitor APK (io.github.zombi3slayz.qdisplay.monitor) first. "
                    "The home placeholder cannot be started from here (it is not exported).",
                    file=sys.stderr,
                )
            return 0 if result.ok else 1
        print(f"unknown command {args.cmd}", file=sys.stderr)
        return 2
    except (AdbError, ManifestError, SettingsError) as exc:
        print(f"error: {exc}", file=sys.stderr)
        return 1


def _runner(explicit: str | None) -> GuardedRunner:
    loc = find_adb(explicit)
    if loc is None:
        raise AdbError(
            "adb not found. Install Android platform-tools or SideQuest, "
            "or pass --adb / set QDISPLAY_ADB."
        )
    return GuardedRunner(RealAdbRunner(loc.path))  # every command passes qdisplay_core.guard


def _cmd_devices(runner, explicit: str | None = None) -> int:
    loc = find_adb(explicit)
    print(f"adb: {runner.adb_path()}" + (f" ({loc.source})" if loc else ""))
    devices = list_devices(runner)
    if not devices:
        print("No devices attached.")
        return 0
    for d in devices:
        flag = " PROTECTED" if d.protected else ""
        print(f"{d.serial}\t{d.state.value}\t{d.display_name}\t{d.kind_label}{flag}")
    return 0


def _cmd_info(runner, serial: str) -> int:
    info = collect_device_info(runner, serial)
    print(f"serial:        {info.serial}")
    print(f"model:         {info.model} ({info.kind_label})")
    print(f"android:       {info.android_release}  sdk {info.sdk}")
    print(f"build:         {info.display_id}")
    print(f"fingerprint:   {info.fingerprint}")
    if info.battery.level is not None:
        print(f"battery:       {info.battery.level}%  status={info.battery.status}  temp={info.battery.temperature_c}°C")
    for s in info.storage:
        print(f"storage:       {s.mount}  {s.used}/{s.size} ({s.use_percent} used, {s.available} free)")
    for pkg, inst in info.packages.items():
        print(f"app:           {inst.label()}")
    report = compare_installed_signatures(runner, serial)
    print(f"signatures:    {report.message}")
    return 0


def _cmd_install(runner, serial: str, args) -> int:
    mgr = ApkManager(runner)
    manifest = resolve_manifest(args.manifest, args.apk)
    plan = mgr.install(
        args.apk,
        serial=serial,
        expected_sha256=args.sha256,
        allow_downgrade=args.allow_downgrade,
        manifest=manifest,
        allow_unverified=args.allow_unverified,
    )
    log_operation(f"{plan.action} {plan.identity.label()} on {serial} [{plan.verification}]")
    print(f"{plan.action}: {plan.identity.label()}  (verified: {plan.verification})")
    if plan.notes:
        print(plan.notes)
    return 0


def _cmd_update(runner, serial: str, args) -> int:
    mgr = ApkManager(runner)
    manifest = load_releases(args.manifest)
    pkg = APP_KEYS[args.app]
    plan = mgr.install_from_manifest(
        manifest, pkg, serial=serial, version_code=args.version_code, allow_downgrade=args.allow_downgrade
    )
    log_operation(f"{plan.action} {plan.identity.label()} on {serial}")
    print(f"{plan.action}: {plan.identity.label()}")
    return 0


def _cmd_rollback(runner, serial: str, args) -> int:
    mgr = ApkManager(runner, archive_dir=args.archive_dir)
    pkg = APP_KEYS[args.app]
    plan = mgr.rollback(pkg, serial=serial, version_code=args.version_code)
    log_operation(f"rollback {plan.identity.label()} on {serial}")
    print(f"rollback: {plan.identity.label()}")
    if plan.notes:
        print(plan.notes)
    return 0


def _cmd_uninstall(runner, serial: str, args) -> int:
    pkg = APP_KEYS[args.app]
    expected = f"uninstall {pkg}"
    if args.confirm != expected:
        raise AdbError(f"refusing uninstall: pass --confirm '{expected}'")
    text = ApkManager(runner).uninstall(serial, pkg)
    log_operation(f"uninstall {pkg} on {serial}")
    print(text or f"uninstalled {pkg}")
    return 0


def _cmd_backup(runner, serial: str, args) -> int:
    store = SettingsStore(runner, package=args.package)
    result = store.backup(serial, args.out)
    if not result.ok:
        print(f"error: {result.message}", file=sys.stderr)
        return 1
    log_operation(f"backup-settings {result.path} ({result.source})")
    print(f"wrote {result.path}")
    print(result.message)
    return 0


def _cmd_restore(runner, serial: str, args) -> int:
    store = SettingsStore(runner, package=args.package)
    result = store.restore(serial, args.file)
    log_operation(f"restore-settings {args.file} ({result.source})")
    print(result.message)
    return 0


def _cmd_logs(runner, serial: str, args) -> int:
    packages = tuple(args.packages) if args.packages else OUR_PACKAGES
    pull = collect_logs(runner, serial, dest_root=args.out, include_bugreport=args.bugreport, packages=packages)
    log_operation(f"logs -> {pull.folder}")
    print(f"wrote {pull.folder}")
    for note in pull.notes:
        print(f"note: {note}")
    return 0


def _cmd_recover(runner, serial: str, args, dev) -> int:
    print(f"Device: {dev.display_name}  serial={serial}  kind={dev.kind_label}")
    report = recover_stock_home(runner, serial, confirm=args.confirm)
    if report.aborted:
        print(f"error: {report.aborted}", file=sys.stderr)
        return 1
    for step in report.steps:
        flag = "ok" if step.ok else "FAIL"
        print(f"[{flag}] {step.title}: {step.detail}")
    log_operation(f"recover on {serial} ok={report.ok}")
    return 0 if report.ok else 1


def _cmd_stream(args, serial: str | None, runner=None) -> int:
    w, _, h = args.size.lower().partition("x")
    cfg = SenderConfig(
        port=args.port,
        codec=args.codec,
        width=int(w or 1920),
        height=int(h or 1080),
        fps=args.fps,
        serial=serial,
        adb_reverse=args.adb_reverse,
    )
    stub = VideoSenderStub(log=print, runner=runner)
    stub.start(cfg)
    print(stub.describe())
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
