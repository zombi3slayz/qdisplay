# Copyright 2026 QDisplay contributors
# SPDX-License-Identifier: Apache-2.0
"""Releases manifest (JSON) and SHA-256 verification."""

from __future__ import annotations

import json
from dataclasses import dataclass, field
from pathlib import Path

from qdisplay_core.constants import APP_KEYS, PACKAGE_TO_KEY, RELEASES_FORMAT
from qdisplay_core.util import sha256_file


class ManifestError(ValueError):
    """The releases manifest is missing, malformed, or does not match an APK."""


@dataclass(frozen=True)
class Release:
    package: str
    app_key: str
    version_code: int
    version_name: str
    file: str
    sha256: str
    channel: str = "debug"
    notes: str = ""

    def path_relative_to(self, manifest_dir: Path) -> Path:
        return (manifest_dir / self.file).resolve()


@dataclass
class ReleasesManifest:
    path: Path
    apps: dict[str, list[Release]] = field(default_factory=dict)
    format: str = RELEASES_FORMAT

    def all_releases(self) -> list[Release]:
        out: list[Release] = []
        for rels in self.apps.values():
            out.extend(rels)
        return out

    def for_package(self, package: str) -> list[Release]:
        key = PACKAGE_TO_KEY.get(package, package)
        return list(self.apps.get(key) or self.apps.get(package) or [])

    def find(self, package: str, version_code: int | None = None, sha256: str | None = None) -> Release | None:
        rels = self.for_package(package)
        if sha256:
            sha = sha256.lower()
            rels = [r for r in rels if r.sha256.lower() == sha]
        if version_code is not None:
            rels = [r for r in rels if r.version_code == version_code]
        if not rels:
            return None
        # Highest versionCode wins when several match.
        return max(rels, key=lambda r: r.version_code)

    def latest(self, package: str, channel: str | None = None) -> Release | None:
        rels = self.for_package(package)
        if channel:
            rels = [r for r in rels if r.channel == channel]
        if not rels:
            return None
        return max(rels, key=lambda r: (r.version_code, r.version_name))


def load_releases(path: str | Path) -> ReleasesManifest:
    path = Path(path)
    try:
        raw = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError) as exc:
        raise ManifestError(f"cannot read releases manifest {path}: {exc}") from exc
    if not isinstance(raw, dict):
        raise ManifestError("releases manifest must be a JSON object")
    fmt = raw.get("format") or raw.get("_format") or ""
    if fmt and fmt != RELEASES_FORMAT:
        raise ManifestError(f"unsupported releases format {fmt!r} (expected {RELEASES_FORMAT})")
    apps_raw = raw.get("apps") or {}
    if not isinstance(apps_raw, dict):
        raise ManifestError("'apps' must be an object")
    apps: dict[str, list[Release]] = {}
    for key, body in apps_raw.items():
        package = (body.get("package") if isinstance(body, dict) else None) or APP_KEYS.get(key, key)
        items = body.get("releases") if isinstance(body, dict) else body
        if not isinstance(items, list):
            raise ManifestError(f"apps.{key}.releases must be a list")
        releases: list[Release] = []
        for i, item in enumerate(items):
            if not isinstance(item, dict):
                raise ManifestError(f"apps.{key}.releases[{i}] must be an object")
            try:
                vc = int(item["versionCode"])
            except (KeyError, TypeError, ValueError) as exc:
                raise ManifestError(f"apps.{key}.releases[{i}] needs integer versionCode") from exc
            sha = str(item.get("sha256") or "").strip().lower()
            if len(sha) != 64 or any(c not in "0123456789abcdef" for c in sha):
                raise ManifestError(f"apps.{key}.releases[{i}] has an invalid sha256")
            file_name = str(item.get("file") or "").strip()
            if not file_name:
                raise ManifestError(f"apps.{key}.releases[{i}] is missing 'file'")
            releases.append(
                Release(
                    package=str(item.get("package") or package),
                    app_key=key,
                    version_code=vc,
                    version_name=str(item.get("versionName") or ""),
                    file=file_name,
                    sha256=sha,
                    channel=str(item.get("channel") or "debug"),
                    notes=str(item.get("notes") or ""),
                )
            )
        apps[key] = releases
    return ReleasesManifest(path=path, apps=apps, format=fmt or RELEASES_FORMAT)


def verify_sha256(apk: Path, expected: str) -> str:
    """Return the digest. Raise ManifestError if it does not match."""
    actual = sha256_file(apk)
    exp = expected.strip().lower()
    if actual != exp:
        raise ManifestError(
            f"SHA-256 mismatch for {apk.name}: expected {exp}, got {actual}. "
            "The file may be corrupt or was not the one listed in the manifest."
        )
    return actual


def example_document() -> dict:
    return {
        "format": RELEASES_FORMAT,
        "apps": {
            "home": {
                "package": APP_KEYS["home"],
                "releases": [
                    {
                        "versionCode": 3,
                        "versionName": "0.3.0",
                        "file": "qdisplay-0.3.0-debug.apk",
                        "sha256": "0" * 64,
                        "channel": "debug",
                    }
                ],
            },
            "monitor": {"package": APP_KEYS["monitor"], "releases": []},
            "qui": {"package": APP_KEYS["qui"], "releases": []},
        },
    }


def resolve_manifest(
    explicit: str | Path | None = None,
    apk: str | Path | None = None,
    default: str | Path | None = None,
) -> ReleasesManifest | None:
    """Find the releases manifest for an APK: explicit path, then ``releases.json``
    beside the APK, then ``default`` (``~/QDisplay/releases.json`` unless the caller passes
    its own data dir). ``None`` if there is none.

    An explicit path that is missing or malformed is an error (never silently
    skipped); the implicit locations are only used when they exist.
    """
    from qdisplay_core.paths import default_releases_path

    if explicit:
        return load_releases(explicit)
    candidates = []
    if apk:
        candidates.append(Path(apk).parent / "releases.json")
    candidates.append(Path(default) if default else default_releases_path())
    for c in candidates:
        if c.is_file():
            return load_releases(c)
    return None
