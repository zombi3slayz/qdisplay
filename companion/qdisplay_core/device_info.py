# Copyright 2026 QDisplay contributors
# SPDX-License-Identifier: Apache-2.0
"""Pull model, OS build, battery, storage, and our app versions."""

from __future__ import annotations

import re
from dataclasses import asdict, dataclass, field

from qdisplay_core.adb.devices import ConnectedDevice, classify_headset
from qdisplay_core.apk.manager import InstalledPackage, parse_dumpsys_package
from qdisplay_core.constants import OUR_PACKAGES

_PROP_KEYS = (
    "ro.product.model",
    "ro.product.manufacturer",
    "ro.product.device",
    "ro.product.name",
    "ro.product.brand",
    "ro.build.version.release",
    "ro.build.version.sdk",
    "ro.build.fingerprint",
    "ro.build.display.id",
    "ro.build.version.incremental",
    "ro.oculus.device",
)


@dataclass
class StorageInfo:
    mount: str = ""
    size: str = ""
    used: str = ""
    available: str = ""
    use_percent: str = ""


@dataclass
class BatteryInfo:
    level: int | None = None
    status: str = ""
    temperature_c: float | None = None
    raw: dict[str, str] = field(default_factory=dict)


@dataclass
class DeviceInfo:
    serial: str
    model: str = ""
    manufacturer: str = ""
    device: str = ""
    kind: str = "unknown"
    kind_label: str = ""
    android_release: str = ""
    sdk: str = ""
    fingerprint: str = ""
    display_id: str = ""
    incremental: str = ""
    battery: BatteryInfo = field(default_factory=BatteryInfo)
    storage: list[StorageInfo] = field(default_factory=list)
    packages: dict[str, InstalledPackage] = field(default_factory=dict)
    props: dict[str, str] = field(default_factory=dict)

    def to_dict(self) -> dict:
        d = asdict(self)
        d["packages"] = {
            k: {"package": v.package, "version_code": v.version_code, "version_name": v.version_name, "installed": v.installed}
            for k, v in self.packages.items()
        }
        return d


def parse_getprop(text: str) -> dict[str, str]:
    """Parse ``getprop`` (``[key]: [value]``) or ``key=value`` lines."""
    props: dict[str, str] = {}
    bracket = re.compile(r"^\[([^\]]+)\]\s*:\s*\[(.*)\]\s*$")
    for line in text.splitlines():
        line = line.strip()
        m = bracket.match(line)
        if m:
            props[m.group(1)] = m.group(2)
            continue
        if "=" in line and not line.startswith("#"):
            k, _, v = line.partition("=")
            props[k.strip()] = v.strip()
    return props


def parse_battery(text: str) -> BatteryInfo:
    raw: dict[str, str] = {}
    for line in text.splitlines():
        if ":" in line:
            k, _, v = line.partition(":")
            raw[k.strip()] = v.strip()
    level = _maybe_int(raw.get("level"))
    temp = raw.get("temperature")
    temp_c = None
    if temp and temp.lstrip("-").isdigit():
        # Android reports tenths of a degree Celsius.
        temp_c = int(temp) / 10.0
    return BatteryInfo(level=level, status=raw.get("status", ""), temperature_c=temp_c, raw=raw)


def parse_df(text: str) -> list[StorageInfo]:
    rows: list[StorageInfo] = []
    for line in text.splitlines():
        parts = line.split()
        if len(parts) < 6 or parts[0] in {"Filesystem", "df:"}:
            continue
        # Filesystem Size Used Avail Use% Mounted on (may contain spaces)
        mount = " ".join(parts[5:])
        if mount not in ("/data", "/sdcard", "/storage/emulated/0", "/mnt/sdcard") and "emulated" not in mount:
            # Keep /data and the visible user storage; skip system partitions.
            if not mount.startswith("/storage") and mount != "/":
                continue
        rows.append(
            StorageInfo(
                mount=mount,
                size=parts[1],
                used=parts[2],
                available=parts[3],
                use_percent=parts[4],
            )
        )
    return rows


def collect_device_info(runner, serial: str, hint: ConnectedDevice | None = None) -> DeviceInfo:
    props = parse_getprop(_shell(runner, serial, ["getprop"]))
    # Also try the specific keys in case getprop is huge and we want them even if parse failed.
    if not props:
        props = {}
        for key in _PROP_KEYS:
            text = _shell(runner, serial, ["getprop", key]).strip()
            if text:
                props[key] = text
    model = props.get("ro.product.model") or (hint.model if hint else "")
    device = props.get("ro.product.device") or (hint.device if hint else "")
    product = props.get("ro.product.name") or (hint.product if hint else "")
    kind = classify_headset(
        model=model,
        product=product,
        device=device,
        extra=props.get("ro.oculus.device", ""),
    )
    info = DeviceInfo(
        serial=serial,
        model=model,
        manufacturer=props.get("ro.product.manufacturer", ""),
        device=device,
        kind=kind,
        android_release=props.get("ro.build.version.release", ""),
        sdk=props.get("ro.build.version.sdk", ""),
        fingerprint=props.get("ro.build.fingerprint", ""),
        display_id=props.get("ro.build.display.id", ""),
        incremental=props.get("ro.build.version.incremental", ""),
        props={k: props[k] for k in _PROP_KEYS if k in props},
    )
    info.kind_label = {
        "quest2": "Meta Quest 2",
        "quest3": "Meta Quest 3 (protected)",
        "quest3s": "Meta Quest 3S (protected)",
        "questpro": "Meta Quest Pro",
    }.get(kind, "Unknown device")
    info.battery = parse_battery(_shell(runner, serial, ["dumpsys", "battery"]))
    info.storage = parse_df(_shell(runner, serial, ["df", "-h"]))
    packages = {}
    for pkg in OUR_PACKAGES:
        text = _shell(runner, serial, ["dumpsys", "package", pkg], timeout=45)
        packages[pkg] = parse_dumpsys_package(text, pkg)
    info.packages = packages
    return info


def _shell(runner, serial: str, args: list[str], timeout: float = 30) -> str:
    result = runner.run(["shell", *args], serial=serial, timeout=timeout)
    return result.stdout


def _maybe_int(value: str | None) -> int | None:
    if value is None:
        return None
    try:
        return int(value.strip())
    except ValueError:
        return None
