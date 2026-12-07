# Copyright 2026 QDisplay contributors
# SPDX-License-Identifier: Apache-2.0
"""In-process fake ADB runner. Never talks to a real headset.

Used by the unit tests and by the dashboard's ``--mock`` mode (always behind
:class:`qdisplay_core.adb.runner.GuardedRunner`)."""

from __future__ import annotations

import shutil
from dataclasses import dataclass, field
from pathlib import Path

from qdisplay_core.adb.runner import AdbResult


@dataclass
class FakePackage:
    version_code: int
    version_name: str
    apk_on_device: Path | None = None  # local file that backs the package (served on pull)
    enabled: bool = True
    signing_sha256: str = "aa" * 32


@dataclass
class FakeDevice:
    serial: str
    state: str = "device"
    product: str = "hollywood"
    model: str = "Quest_2"
    device: str = "hollywood"
    props: dict[str, str] = field(default_factory=dict)
    battery: dict[str, str] = field(default_factory=lambda: {"level": "80", "status": "2", "temperature": "310"})
    packages: dict[str, FakePackage] = field(default_factory=dict)
    files: dict[str, bytes] = field(default_factory=dict)
    disabled: set[str] = field(default_factory=set)
    home_activity: str = "com.oculus.vrshell/.MainActivity"
    last_am_start: tuple[str, ...] = ()
    pids: dict[str, str] = field(default_factory=dict)
    logcat: str = "12-07 00:00:00.000  123  456 I QDisplay: hello\n"
    reverse: dict[str, str] = field(default_factory=dict)


class FakeAdbRunner:
    def __init__(self, devices: list[FakeDevice] | None = None, binary: str = "/fake/adb"):
        self._binary = binary
        self.devices = {d.serial: d for d in (devices or [])}
        self.calls: list[tuple[str | None, tuple[str, ...]]] = []
        self.fail_commands: dict[tuple[str, ...], AdbResult] = {}
        self.default_serial: str | None = next(iter(self.devices), None)

    def adb_path(self) -> str:
        return self._binary

    def add(self, device: FakeDevice) -> None:
        self.devices[device.serial] = device
        if self.default_serial is None:
            self.default_serial = device.serial

    def _dev(self, serial: str | None) -> FakeDevice:
        key = serial or self.default_serial
        if key is None or key not in self.devices:
            raise_serial = serial or "(none)"
            # Mimic adb: error on stderr
            return None  # type: ignore[return-value]
        return self.devices[key]

    def run(self, args, *, serial=None, timeout=60, check=False) -> AdbResult:
        args = tuple(str(a) for a in args)
        self.calls.append((serial, args))
        if args in self.fail_commands:
            return self.fail_commands[args]
        handler = self._dispatch(args)
        result = handler(args, serial)
        if check and not result.ok:
            from qdisplay_core.adb.runner import AdbError

            raise AdbError(result.stderr or result.stdout or f"exit {result.returncode}")
        return result

    def _result(self, args, stdout="", stderr="", rc=0, serial=None) -> AdbResult:
        cmd = (self._binary,) + (( "-s", serial) if serial else ()) + args
        return AdbResult(cmd, rc, stdout, stderr)

    def _dispatch(self, args: tuple[str, ...]):
        if args == ("devices", "-l") or args == ("devices",):
            return self._cmd_devices
        if args[:1] == ("install",):
            return self._cmd_install
        if args[:1] == ("uninstall",):
            return self._cmd_uninstall
        if args[:1] == ("pull",):
            return self._cmd_pull
        if args[:1] == ("push",):
            return self._cmd_push
        if args[:1] == ("bugreport",):
            return self._cmd_bugreport
        if args[:1] == ("logcat",):
            return self._cmd_logcat
        if args[:1] == ("shell",):
            return self._cmd_shell
        if args[:1] == ("reverse",):
            return self._cmd_reverse
        return lambda a, s: self._result(a, stderr=f"unknown command {a}", rc=1, serial=s)

    def _cmd_devices(self, args, serial):
        lines = ["List of devices attached"]
        for d in self.devices.values():
            extra = ""
            if d.state == "device":
                extra = f" product:{d.product} model:{d.model} device:{d.device}"
            lines.append(f"{d.serial}\t{d.state}{extra}")
        return self._result(args, "\n".join(lines) + "\n", serial=serial)

    def _cmd_install(self, args, serial):
        d = self._require(serial, args)
        if d is None:
            return self._result(args, stderr="error: device not found", rc=1, serial=serial)
        downgrade = "-d" in args
        apk = Path(args[-1])
        from qdisplay_core.apk.axml import read_apk_identity

        ident = read_apk_identity(apk)
        existing = d.packages.get(ident.package)
        if existing and ident.version_code < existing.version_code and not downgrade:
            return self._result(
                args,
                stdout="Performing Streamed Install\nINSTALL_FAILED_VERSION_DOWNGRADE\n",
                rc=1,
                serial=serial,
            )
        d.packages[ident.package] = FakePackage(
            ident.version_code,
            ident.version_name,
            apk_on_device=apk,
            signing_sha256=existing.signing_sha256 if existing else "aa" * 32,
        )
        return self._result(args, stdout="Performing Streamed Install\nSuccess\n", serial=serial)

    def _cmd_uninstall(self, args, serial):
        d = self._require(serial, args)
        if d is None:
            return self._result(args, stderr="error: device not found", rc=1, serial=serial)
        pkg = args[1]
        if pkg in d.packages:
            del d.packages[pkg]
            return self._result(args, stdout="Success\n", serial=serial)
        return self._result(args, stdout="Failure [DELETE_FAILED_INTERNAL_ERROR]\n", stderr="Unknown package\n", rc=0, serial=serial)

    def _cmd_pull(self, args, serial):
        d = self._require(serial, args)
        if d is None:
            return self._result(args, stderr="error: device not found", rc=1, serial=serial)
        remote, dest = args[1], Path(args[2])
        pkg_apks = {self._remote_apk(n): p.apk_on_device for n, p in d.packages.items() if p.apk_on_device}
        if remote in pkg_apks and Path(pkg_apks[remote]).is_file():
            dest.parent.mkdir(parents=True, exist_ok=True)
            shutil.copyfile(pkg_apks[remote], dest)
            return self._result(args, stdout=f"{remote}: 1 file pulled.\n", serial=serial)
        if remote in d.files:
            dest.parent.mkdir(parents=True, exist_ok=True)
            dest.write_bytes(d.files[remote])
            return self._result(args, stdout=f"{remote}: 1 file pulled.\n", serial=serial)
        # directory pull: copy keys with this prefix
        prefix = remote.rstrip("/") + "/"
        matched = {k[len(prefix):]: v for k, v in d.files.items() if k.startswith(prefix)}
        if matched:
            dest.mkdir(parents=True, exist_ok=True)
            for rel, data in matched.items():
                p = dest / rel
                p.parent.mkdir(parents=True, exist_ok=True)
                p.write_bytes(data)
            return self._result(args, stdout=f"pulled {len(matched)} files\n", serial=serial)
        return self._result(args, stderr=f"adb: error: failed to stat remote object '{remote}'", rc=1, serial=serial)

    def _cmd_push(self, args, serial):
        d = self._require(serial, args)
        if d is None:
            return self._result(args, stderr="error: device not found", rc=1, serial=serial)
        src, remote = Path(args[1]), args[2]
        if not src.is_file():
            return self._result(args, stderr=f"can't find {src}", rc=1, serial=serial)
        d.files[remote] = src.read_bytes()
        return self._result(args, stdout=f"{src} -> {remote}\n", serial=serial)

    def _cmd_reverse(self, args, serial):
        d = self._require(serial, args)
        if d is None:
            return self._result(args, stderr="error: device not found", rc=1, serial=serial)
        if args[1:] == ("--list",):
            lines = [f"host-19 {k} {v}" for k, v in d.reverse.items()]
            return self._result(args, "\n".join(lines) + ("\n" if lines else ""), serial=serial)
        if len(args) == 3 and args[1] == "--remove":
            d.reverse.pop(args[2], None)
            return self._result(args, serial=serial)
        d.reverse[args[1]] = args[2]
        return self._result(args, stdout=args[1].split(":")[1] + "\n", serial=serial)

    def _cmd_bugreport(self, args, serial):
        dest = Path(args[1])
        dest.write_bytes(b"PK\x03\x04fake-bugreport")
        return self._result(args, stdout=f"Bug report copied to {dest}\n", serial=serial)

    def _cmd_logcat(self, args, serial):
        d = self._require(serial, args)
        if d is None:
            return self._result(args, stderr="error: device not found", rc=1, serial=serial)
        return self._result(args, stdout=d.logcat, serial=serial)

    def _cmd_shell(self, args, serial):
        d = self._require(serial, args)
        if d is None:
            return self._result(args, stderr="error: device not found", rc=1, serial=serial)
        shell = args[1:]
        if not shell:
            return self._result(args, rc=1, stderr="no shell command", serial=serial)
        if shell[0] == "getprop":
            if len(shell) == 1:
                lines = [f"[{k}]: [{v}]" for k, v in self._props(d).items()]
                return self._result(args, "\n".join(lines) + "\n", serial=serial)
            return self._result(args, self._props(d).get(shell[1], "") + "\n", serial=serial)
        if shell[:2] == ("dumpsys", "battery"):
            text = "\n".join(f"  {k}: {v}" for k, v in d.battery.items())
            return self._result(args, "Current Battery Service state:\n" + text + "\n", serial=serial)
        if shell[:2] == ("dumpsys", "package"):
            if len(shell) == 3:
                return self._result(args, self._dumpsys_package(d, shell[2]), serial=serial)
            return self._result(args, "\n".join(self._dumpsys_package(d, p) for p in d.packages), serial=serial)
        if shell[0] == "df":
            return self._result(
                args,
                "Filesystem      Size  Used Avail Use% Mounted on\n"
                "/dev/block/data  110G   40G   70G  37% /data\n"
                "/dev/fuse        110G   40G   70G  37% /storage/emulated/0\n",
                serial=serial,
            )
        if shell[:2] == ("pm", "path"):
            pkg = shell[2] if len(shell) > 2 else ""
            if pkg in d.packages:
                return self._result(args, f"package:{self._remote_apk(pkg)}\n", serial=serial)
            return self._result(args, rc=1, serial=serial)
        if shell[:3] == ("pm", "list", "packages"):
            names = set(d.disabled) if "-d" in shell else set(d.packages)
            filt = [x for x in shell[3:] if not x.startswith("-")]
            if filt:
                names = {n for n in names if filt[0] in n}
            lines = [f"package:{p}" for p in sorted(names)]
            return self._result(args, "\n".join(lines) + ("\n" if lines else ""), serial=serial)
        if shell[:2] == ("pm", "enable"):
            pkg = shell[2]
            d.disabled.discard(pkg)
            return self._result(args, f"Package {pkg} new state: enabled\n", serial=serial)
        if shell[0] == "pidof":
            pid = d.pids.get(shell[1], "")
            return self._result(args, (pid + "\n") if pid else "", rc=0 if pid else 1, serial=serial)
        if shell[:2] == ("am", "broadcast"):
            return self._handle_broadcast(d, shell, args, serial)
        if shell[:2] == ("am", "start"):
            d.last_am_start = tuple(shell)
            return self._result(args, "Starting: Intent { " + " ".join(shell[2:]) + " }\n", serial=serial)
        if shell[:2] == ("am", "force-stop"):
            return self._result(args, serial=serial)
        if shell[:3] == ("cmd", "package", "resolve-activity"):
            return self._result(args, d.home_activity + "\n", serial=serial)
        if shell[:3] == ("cmd", "role", "remove-role-holder"):
            if d.home_activity.startswith(shell[-1] if shell else " "):
                d.home_activity = "com.oculus.vrshell/.MainActivity"
            return self._result(args, "Success\n", serial=serial)
        if shell[:2] == ("mkdir", "-p"):
            return self._result(args, serial=serial)
        if shell[0] == "run-as":
            return self._run_as(d, shell, args, serial)
        return self._result(args, stderr=f"fake adb: unhandled shell {shell}", rc=1, serial=serial)

    def _handle_broadcast(self, d: FakeDevice, shell, args, serial):
        # am broadcast -p PKG -a ACTION
        action = ""
        pkg = ""
        if "-a" in shell:
            action = shell[shell.index("-a") + 1]
        if "-p" in shell:
            pkg = shell[shell.index("-p") + 1]
        from qdisplay_core.constants import EXPORT_SETTINGS_ACTION, SETTINGS_EXPORT_REMOTE_NAME, app_files_dir
        from qdisplay_core.constants import IMPORT_SETTINGS_ACTION

        if action == EXPORT_SETTINGS_ACTION:
            # If the device already has an export payload queued under a staging key,
            # publish it to the canonical path; otherwise write a default document
            # only if one was registered as "export_payload".
            dest = f"{app_files_dir(pkg)}/{SETTINGS_EXPORT_REMOTE_NAME}"
            payload = d.files.get("__export_payload__") or d.files.get(dest)
            if payload is not None:
                d.files[dest] = payload
            return self._result(args, stdout=f"Broadcast completed: result=0\n", serial=serial)
        if action == IMPORT_SETTINGS_ACTION:
            return self._result(args, stdout="Broadcast completed: result=0\n", serial=serial)
        return self._result(args, stdout=f"Broadcast completed: result=0 ({action})\n", serial=serial)

    def _run_as(self, d: FakeDevice, shell, args, serial):
        # run-as PKG cat PATH
        if len(shell) >= 3 and shell[2] == "cat":
            path = shell[3]
            data = d.files.get(path) or d.files.get("shared_prefs/qdisplay.xml")
            if data is not None:
                text = data.decode("utf-8") if isinstance(data, (bytes, bytearray)) else data
                return self._result(args, stdout=text, serial=serial)
            return self._result(args, stderr="run-as: package not debuggable", rc=1, serial=serial)
        return self._result(args, stderr="run-as: denied", rc=1, serial=serial)

    @staticmethod
    def _remote_apk(pkg: str) -> str:
        # Real devices report /data/app/~~<random>/<pkg>-<random>/base.apk; the local
        # file backing it (``FakePackage.apk_on_device``) is what a pull returns.
        return f"/data/app/~~fake/{pkg}-1/base.apk"

    def _props(self, d: FakeDevice) -> dict[str, str]:
        base = {
            "ro.product.model": d.model.replace("_", " "),
            "ro.product.device": d.device,
            "ro.product.name": d.product,
            "ro.product.manufacturer": "Oculus",
            "ro.build.version.release": "12",
            "ro.build.version.sdk": "32",
            "ro.build.fingerprint": "oculus/hollywood/hollywood:12/32/1:user/release-keys",
            "ro.build.display.id": "SQ3A.220605.009.A1",
            "ro.build.version.incremental": "1",
        }
        base.update(d.props)
        return base

    def _dumpsys_package(self, d: FakeDevice, package: str) -> str:
        pkg = d.packages.get(package)
        if not pkg:
            return f"Unable to find package: {package}\n"
        return (
            f"  Package [{package}] (abcdef):\n"
            f"    versionCode={pkg.version_code} minSdk=29 targetSdk=32\n"
            f"    versionName={pkg.version_name}\n"
            f"    signatures=PackageSignatures{{abc [abc]}}\n"
            f"    signing v3:\n"
            f"      SHA-256 digest: {pkg.signing_sha256}\n"
        )

    def _require(self, serial, args):
        key = serial or self.default_serial
        if key is None or key not in self.devices:
            return None
        return self.devices[key]

    def calls_matching(self, *needle: str) -> list[tuple[str | None, tuple[str, ...]]]:
        return [c for c in self.calls if all(n in c[1] for n in needle)]
