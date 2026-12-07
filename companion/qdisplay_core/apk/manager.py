# Copyright 2026 QDisplay contributors
# SPDX-License-Identifier: Apache-2.0
"""Install, update, and roll back our APKs, with version checks and an archive."""

from __future__ import annotations

import re
import shutil
from dataclasses import dataclass
from pathlib import Path
from typing import Callable

from qdisplay_core.apk.axml import ApkIdentity, read_apk_identity
from qdisplay_core.apk.releases import ManifestError, Release, ReleasesManifest, verify_sha256
from qdisplay_core.constants import OUR_PACKAGES, PACKAGE_TO_KEY
from qdisplay_core.paths import apk_archive_dir, ensure_dir
from qdisplay_core.util import sha256_file

# dumpsys package lines look like:
#   versionCode=3 minSdk=29 targetSdk=32
#   versionName=0.3.0
_VC = re.compile(r"\bversionCode=(\d+)")
_VN = re.compile(r"\bversionName=(\S+)")
_PKG_HEADER = re.compile(r"Package\s+\[([^\]]+)\]")


@dataclass(frozen=True)
class InstalledPackage:
    package: str
    version_code: int
    version_name: str
    installed: bool

    def label(self) -> str:
        if not self.installed:
            return f"{self.package} (not installed)"
        return f"{self.package} {self.version_name or '?'} (versionCode {self.version_code})"


@dataclass(frozen=True)
class InstallPlan:
    apk: Path
    identity: ApkIdentity
    sha256: str
    installed: InstalledPackage | None
    action: str  # "install" | "update" | "downgrade" | "reinstall"
    adb_args: tuple[str, ...]
    notes: str = ""
    # How the APK was trusted: "manifest" | "sha256" | "archive" | "unverified" (override).
    verification: str = ""


class ApkManager:
    """Pure logic + adb commands. The runner is injected."""

    def __init__(
        self,
        runner,
        *,
        archive_dir: Path | None = None,
        aapt_bin: str | None = None,
        log: Callable[[str], None] | None = None,
    ):
        self.runner = runner
        self.archive_dir = Path(archive_dir) if archive_dir else apk_archive_dir()
        self.aapt_bin = aapt_bin
        self._log = log or (lambda _m: None)

    # ------------------------------------------------------------------ inspect
    def read_apk(self, apk: Path) -> ApkIdentity:
        return read_apk_identity(apk, aapt_bin=self.aapt_bin)

    def installed(self, serial: str, package: str) -> InstalledPackage:
        result = self.runner.run(
            ["shell", "dumpsys", "package", package],
            serial=serial,
            timeout=45,
        )
        text = result.stdout or ""
        if not result.ok or "Unable to find package" in text or not _PKG_HEADER.search(text):
            # Some firmwares print nothing useful and still exit 0.
            if "Unable to find package" in text or package not in text:
                return InstalledPackage(package, 0, "", False)
        return parse_dumpsys_package(text, package)

    def installed_ours(self, serial: str) -> dict[str, InstalledPackage]:
        return {pkg: self.installed(serial, pkg) for pkg in OUR_PACKAGES}

    # ------------------------------------------------------------------ plan / install
    def plan(
        self,
        apk: Path,
        *,
        serial: str,
        expected_sha256: str | None = None,
        allow_downgrade: bool = False,
        package_allowlist: tuple[str, ...] | None = OUR_PACKAGES,
        manifest: ReleasesManifest | None = None,
        allow_unverified: bool = False,
        verification_label: str | None = None,
    ) -> InstallPlan:
        """Work out what ``adb install`` would do, and refuse anything untrusted.

        Policy (``qdisplay-releases-v1``): the APK must be one of our three
        packages, and either (a) its SHA-256 and versionCode match an entry in
        the supplied manifest, or (b) the caller passes a known-good SHA-256.
        ``allow_unverified=True`` ("install without manifest") is the only way
        past a missing manifest or missing manifest entry; it never overrides
        a SHA-256 mismatch against an entry that does exist.
        """
        apk = Path(apk)
        identity = self.read_apk(apk)
        if package_allowlist is not None and identity.package not in package_allowlist:
            raise ManifestError(
                f"{apk.name} is {identity.package}, which is not one of our apps "
                f"({', '.join(package_allowlist)}). Refusing to install it."
            )
        digest = sha256_file(apk)
        verification = self._verify(apk, identity, digest, manifest, expected_sha256, allow_unverified)
        if verification_label:
            verification = verification_label
        current = self.installed(serial, identity.package)
        notes = []
        if verification == "unverified":
            notes.append(
                "Installed WITHOUT a releases manifest (override). The APK's SHA-256 and "
                "versionCode were not checked against a published release."
            )
        if not current.installed:
            action = "install"
            args = ("install", "-r", str(apk))
        elif current.version_code < identity.version_code:
            action = "update"
            args = ("install", "-r", str(apk))
        elif current.version_code == identity.version_code:
            action = "reinstall"
            args = ("install", "-r", str(apk))
            notes.append(
                "The same versionCode is already installed. adb install -r will replace the APK "
                "if the signing key matches."
            )
        else:
            action = "downgrade"
            if not allow_downgrade:
                raise ManifestError(
                    f"{identity.package} on the device is versionCode {current.version_code} "
                    f"({current.version_name}), which is newer than the APK's "
                    f"{identity.version_code} ({identity.version_name}). "
                    "Pass allow_downgrade to try `adb install -r -d`. Downgrade can fail if the "
                    "signing keys differ, or if the package is marked as a downgrade-ineligible "
                    "update; in that case uninstall first (this wipes app data)."
                )
            args = ("install", "-r", "-d", str(apk))
            notes.append(
                "Downgrade uses `adb install -r -d`. It is refused by some packages and always "
                "fails across different signing keys. Uninstall + install works but clears data; "
                "back up settings first."
            )
        return InstallPlan(
            apk=apk,
            identity=identity,
            sha256=digest,
            installed=current,
            action=action,
            adb_args=args,
            notes=" ".join(notes),
            verification=verification,
        )

    @staticmethod
    def _verify(apk, identity, digest, manifest, expected_sha256, allow_unverified) -> str:
        if expected_sha256 and digest != expected_sha256.strip().lower():
            raise ManifestError(
                f"SHA-256 mismatch for {apk.name}: expected {expected_sha256.strip().lower()}, got {digest}."
            )
        if manifest is not None:
            rel = manifest.find(identity.package, version_code=identity.version_code)
            if rel is None:
                if allow_unverified:
                    return "unverified"
                raise ManifestError(
                    f"{apk.name} ({identity.package} versionCode {identity.version_code}) is not listed "
                    f"in the releases manifest {manifest.path}. Refusing to install it."
                )
            if rel.sha256.lower() != digest:
                raise ManifestError(
                    f"SHA-256 mismatch for {apk.name}: the manifest lists {rel.sha256.lower()}, got {digest}. "
                    "The file is not the published build."
                )
            if rel.version_name and identity.version_name and rel.version_name != identity.version_name:
                raise ManifestError(
                    f"{apk.name} versionName is {identity.version_name}, manifest says {rel.version_name}"
                )
            return "manifest"
        if expected_sha256:
            return "sha256"
        if allow_unverified:
            return "unverified"
        raise ManifestError(
            f"No releases manifest or expected SHA-256 for {apk.name}; refusing to install an unverified "
            "APK. Provide a manifest (qdisplay-releases-v1) or enable the 'install without manifest' "
            "override."
        )

    def install(
        self,
        apk: Path,
        *,
        serial: str,
        expected_sha256: str | None = None,
        allow_downgrade: bool = False,
        archive: bool = True,
        manifest: ReleasesManifest | None = None,
        allow_unverified: bool = False,
        verification_label: str | None = None,
    ) -> InstallPlan:
        plan = self.plan(
            apk,
            serial=serial,
            expected_sha256=expected_sha256,
            allow_downgrade=allow_downgrade,
            manifest=manifest,
            allow_unverified=allow_unverified,
            verification_label=verification_label,
        )
        if archive and plan.installed and plan.installed.installed:
            # Best effort: we cannot pull the currently installed APK without
            # `pm path` + adb pull. Do that so rollback has a copy of "what was there".
            self._archive_from_device(serial, plan.identity.package, plan.installed)
        if archive:
            self.archive_apk(apk, plan.identity, plan.sha256)
        self._log(f"{plan.action} {plan.identity.label()} on {serial}")
        result = self.runner.run(list(plan.adb_args), serial=serial, timeout=180)
        text = (result.stdout + "\n" + result.stderr).strip()
        if not result.ok or not _install_ok(text):
            raise ManifestError(f"adb install failed: {text or f'exit {result.returncode}'}")
        return plan

    def install_from_manifest(
        self,
        manifest: ReleasesManifest,
        package: str,
        *,
        serial: str,
        version_code: int | None = None,
        allow_downgrade: bool = False,
    ) -> InstallPlan:
        release = (
            manifest.find(package, version_code=version_code)
            if version_code is not None
            else manifest.latest(package)
        )
        if release is None:
            raise ManifestError(f"no release for {package} in {manifest.path}")
        apk = release.path_relative_to(manifest.path.parent)
        if not apk.is_file():
            raise ManifestError(f"APK listed in the manifest is missing: {apk}")
        verify_sha256(apk, release.sha256)
        identity = self.read_apk(apk)
        if identity.package != release.package:
            raise ManifestError(
                f"{apk.name} is package {identity.package}, manifest says {release.package}"
            )
        if identity.version_code != release.version_code:
            raise ManifestError(
                f"{apk.name} versionCode is {identity.version_code}, manifest says {release.version_code}"
            )
        return self.install(
            apk,
            serial=serial,
            expected_sha256=release.sha256,
            allow_downgrade=allow_downgrade,
            manifest=manifest,
        )

    def rollback(
        self,
        package: str,
        *,
        serial: str,
        version_code: int | None = None,
    ) -> InstallPlan:
        """Install a previously archived APK (downgrade flags included)."""
        current = self.installed(serial, package)
        entry = self.latest_archive(package, before=current.version_code if current.installed else None)
        if version_code is not None:
            entry = self.archive_for(package, version_code)
        if entry is None:
            raise ManifestError(
                f"no archived APK for {package}"
                + (f" older than versionCode {current.version_code}" if current.installed else "")
            )
        apk, identity, digest = entry
        return self.install(
            apk, serial=serial, expected_sha256=digest, allow_downgrade=True, verification_label="archive"
        )

    # ------------------------------------------------------------------ archive
    def archive_apk(self, apk: Path, identity: ApkIdentity, digest: str | None = None) -> Path:
        digest = digest or sha256_file(apk)
        dest_dir = ensure_dir(self.archive_dir / identity.package)
        dest = dest_dir / f"{identity.version_code}-{identity.version_name or 'unknown'}-{digest[:12]}.apk"
        if dest.resolve() != Path(apk).resolve():
            shutil.copy2(apk, dest)
        meta = dest.with_suffix(".sha256")
        meta.write_text(f"{digest}  {dest.name}\n", encoding="utf-8")
        self._log(f"archived {dest.name}")
        return dest

    def latest_archive(
        self, package: str, before: int | None = None
    ) -> tuple[Path, ApkIdentity, str] | None:
        entries = self.list_archives(package)
        if before is not None:
            entries = [e for e in entries if e[1].version_code < before]
        return entries[0] if entries else None

    def archive_for(self, package: str, version_code: int) -> tuple[Path, ApkIdentity, str] | None:
        for entry in self.list_archives(package):
            if entry[1].version_code == version_code:
                return entry
        return None

    def list_archives(self, package: str) -> list[tuple[Path, ApkIdentity, str]]:
        folder = self.archive_dir / package
        if not folder.is_dir():
            return []
        out: list[tuple[Path, ApkIdentity, str]] = []
        for apk in sorted(folder.glob("*.apk")):
            try:
                identity = self.read_apk(apk)
                digest = sha256_file(apk)
                sidecar = apk.with_suffix(".sha256")
                if sidecar.is_file():
                    expected = sidecar.read_text(encoding="utf-8").split()[0].strip().lower()
                    if expected and expected != digest:
                        self._log(f"warning: archive {apk.name} no longer matches its .sha256 sidecar")
                        continue
                out.append((apk, identity, digest))
            except Exception as exc:  # pragma: no cover - defensive
                self._log(f"skipping unreadable archive {apk.name}: {exc}")
        out.sort(key=lambda e: e[1].version_code, reverse=True)
        return out

    def _archive_from_device(self, serial: str, package: str, installed: InstalledPackage) -> Path | None:
        result = self.runner.run(["shell", "pm", "path", package], serial=serial, timeout=30)
        # output: package:/data/app/.../base.apk
        path = None
        for line in result.stdout.splitlines():
            line = line.strip()
            if line.startswith("package:"):
                path = line.split(":", 1)[1]
                break
        if not path:
            return None
        dest_dir = ensure_dir(self.archive_dir / package / "from-device")
        dest = dest_dir / f"{installed.version_code}-{installed.version_name or 'unknown'}.apk"
        pull = self.runner.run(["pull", path, str(dest)], serial=serial, timeout=120)
        if not pull.ok or not dest.is_file():
            self._log(f"could not archive the installed APK for {package}: {(pull.stderr or pull.stdout).strip()}")
            return None
        try:
            identity = self.read_apk(dest)
        except Exception:
            identity = None
        digest = sha256_file(dest)
        if identity:
            return self.archive_apk(dest, identity, digest)
        dest.with_suffix(".sha256").write_text(f"{digest}  {dest.name}\n", encoding="utf-8")
        return dest

    def uninstall(self, serial: str, package: str) -> str:
        if package not in OUR_PACKAGES:
            raise ManifestError(f"refusing to uninstall {package}: not one of our packages")
        result = self.runner.run(["uninstall", package], serial=serial, timeout=60)
        text = (result.stdout + "\n" + result.stderr).strip()
        if not result.ok and "DELETE_FAILED_INTERNAL_ERROR" not in text and "Unknown package" not in text:
            # Unknown package is treated as already gone.
            if "not found" not in text.lower() and "unknown package" not in text.lower():
                raise ManifestError(f"adb uninstall failed: {text or f'exit {result.returncode}'}")
        return text


def _install_ok(text: str) -> bool:
    lower = text.lower()
    if "success" in lower:
        return True
    # Some adb builds print only "Performing Streamed Install" then Success on stdout.
    return False


def parse_dumpsys_package(text: str, package: str) -> InstalledPackage:
    """Extract versionCode / versionName for ``package`` from dumpsys package output."""
    if "Unable to find package" in text:
        return InstalledPackage(package, 0, "", False)
    # Prefer the block that starts with Package [name]
    block = text
    m = re.search(rf"Package\s+\[{re.escape(package)}\][\s\S]*?(?=\nPackage\s+\[|\Z)", text)
    if m:
        block = m.group(0)
    elif package not in text:
        return InstalledPackage(package, 0, "", False)
    vc_m = _VC.search(block)
    vn_m = _VN.search(block)
    if not vc_m and not vn_m:
        return InstalledPackage(package, 0, "", False)
    vc = int(vc_m.group(1)) if vc_m else 0
    vn = vn_m.group(1).strip() if vn_m else ""
    if vn.endswith(","):
        vn = vn[:-1]
    return InstalledPackage(package, vc, vn, True)
