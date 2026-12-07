# Copyright 2026 QDisplay contributors
# SPDX-License-Identifier: Apache-2.0
"""Helpers for the qdisplay_core tests (stdlib unittest only)."""

from __future__ import annotations

import json
import os
import shutil
import struct
import sys
import tempfile
import unittest
import zipfile
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parent))  # companion/ -> qdisplay_core

from qdisplay_core.adb.runner import GuardedRunner  # noqa: E402
from qdisplay_core.constants import (  # noqa: E402
    HOME_PACKAGE,
    SETTINGS_FORMAT,
)
from qdisplay_core.fake import FakeAdbRunner, FakeDevice, FakePackage  # noqa: E402

FIXTURES = HERE / "fixtures"


def _pool(strings: list[str]) -> bytes:
    data = b""
    offsets = []
    for s in strings:
        offsets.append(len(data))
        data += struct.pack("<H", len(s)) + s.encode("utf-16-le") + b"\x00\x00"
    while len(data) % 4:
        data += b"\x00"
    header = 28
    strings_start = header + 4 * len(strings)
    size = strings_start + len(data)
    out = struct.pack("<HHIIIIII", 0x0001, header, size, len(strings), 0, 0, strings_start, 0)
    out += b"".join(struct.pack("<I", o) for o in offsets)
    return out + data


def build_manifest(package: str, version_code: int, version_name: str) -> bytes:
    strings = ["manifest", "package", "versionCode", "versionName", package, version_name]
    pool = _pool(strings)
    NONE = 0xFFFFFFFF

    def attr(name_i, raw, typ, data):
        return struct.pack("<IIIII", NONE, name_i, raw, 8 | (typ << 24), data)

    attrs = attr(1, 4, 0x03, 4) + attr(2, NONE, 0x10, version_code) + attr(3, 5, 0x03, 5)
    body = struct.pack("<IIHHHHHH", NONE, 0, 20, 20, 3, 0, 0, 0) + attrs
    start = struct.pack("<HHIII", 0x0102, 16, 16 + len(body), 1, NONE) + body
    total = 8 + len(pool) + len(start)
    return struct.pack("<HHI", 0x0003, 8, total) + pool + start


def build_apk(path: Path, package: str = HOME_PACKAGE, version_code: int = 3,
              version_name: str = "0.3.0", extra: bytes = b"") -> Path:
    """A minimal but valid APK (zip with a binary AndroidManifest.xml)."""
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    with zipfile.ZipFile(path, "w") as zf:
        zf.writestr("AndroidManifest.xml", build_manifest(package, version_code, version_name))
        zf.writestr("classes.dex", b"dex\n" + extra)
    return path


def sample_apk() -> Path:
    """A tiny home APK (package + versionCode 3). Built on demand: ``*.apk`` is gitignored."""
    fixture = FIXTURES / "sample-home.apk"
    if fixture.is_file():
        return fixture
    return build_apk(Path(tempfile.gettempdir()) / "qdisplay-tests-sample-home.apk", HOME_PACKAGE, 3, "0.3.0")


SAMPLE_APK = sample_apk()


def write_manifest(path: Path, entries: list[tuple[str, str, Path, int, str]]) -> Path:
    """Write a qdisplay-releases-v1 file. entries: (key, package, apk, versionCode, versionName)."""
    from qdisplay_core.util import sha256_file

    apps: dict = {}
    for key, package, apk, vc, vn in entries:
        app = apps.setdefault(key, {"package": package, "releases": []})
        app["releases"].append(
            {"versionCode": vc, "versionName": vn, "file": Path(apk).name, "sha256": sha256_file(apk), "channel": "debug"}
        )
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps({"format": "qdisplay-releases-v1", "apps": apps}), encoding="utf-8")
    return path


def quest2(serial: str = "Q2DEV0001") -> FakeDevice:
    return FakeDevice(
        serial=serial,
        model="Quest_2",
        product="hollywood",
        device="hollywood",
        packages={HOME_PACKAGE: FakePackage(3, "0.3.0", apk_on_device=SAMPLE_APK)},
        pids={HOME_PACKAGE: "4242"},
    )


def guarded(*devices: FakeDevice) -> GuardedRunner:
    """A fake adb behind the real allow-list guard (like the dashboard and CLI)."""
    return GuardedRunner(FakeAdbRunner(list(devices)))


def settings_doc(**extra) -> dict:
    doc = {"_format": SETTINGS_FORMAT, "_appVersion": "0.3.0", "display.theme": "Dark", "display.accent": "Blue"}
    doc.update(extra)
    return doc


def write_json(path: Path, obj: dict) -> Path:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(obj, indent=2) + "\n", encoding="utf-8")
    return path


class TempCase(unittest.TestCase):
    """A temp dir (``self.tmp``) and QDISPLAY_HOME pointing at ``self.tmp / 'QDisplay'``."""

    def setUp(self):
        self.tmp = Path(tempfile.mkdtemp(prefix="qdcore-"))
        self.home = self.tmp / "QDisplay"
        self._old_home = os.environ.get("QDISPLAY_HOME")
        os.environ["QDISPLAY_HOME"] = str(self.home)
        self.addCleanup(self._restore_env)
        self.addCleanup(shutil.rmtree, self.tmp, True)

    def _restore_env(self):
        if self._old_home is None:
            os.environ.pop("QDISPLAY_HOME", None)
        else:
            os.environ["QDISPLAY_HOME"] = self._old_home
