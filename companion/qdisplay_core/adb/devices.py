# Copyright 2026 QDisplay contributors
# SPDX-License-Identifier: Apache-2.0
"""Parse ``adb devices -l`` and classify Quest headsets."""

from __future__ import annotations

import re
from dataclasses import dataclass, field
from enum import Enum
from typing import Iterable

from qdisplay_core.adb.runner import AdbError, AdbRunner

# Product / model / device tokens we recognize. Matching is case-insensitive
# and accepts spaces, underscores, or no separator ("Quest_2", "quest 2").
_QUEST2_TOKENS = ("quest 2", "quest2", "hollywood")
_QUEST3_TOKENS = ("quest 3", "quest3", "eureka")
_QUEST3S_TOKENS = ("quest 3s", "quest3s", "quest 3 s")
_QUESTPRO_TOKENS = ("quest pro", "questpro", "seacliff")

# Quest 3 family stays out of experimental operations until validation on
# Quest 2 is complete. Identification is best-effort from adb properties.
PROTECTED_KINDS = frozenset({"quest3", "quest3s"})


class DeviceState(str, Enum):
    DEVICE = "device"  # authorized and online
    UNAUTHORIZED = "unauthorized"
    OFFLINE = "offline"
    UNKNOWN = "unknown"

    @property
    def usable(self) -> bool:
        return self is DeviceState.DEVICE


def _norm(text: str) -> str:
    return re.sub(r"[\s_\-]+", " ", text.strip().lower())


def classify_headset(
    *,
    model: str = "",
    product: str = "",
    device: str = "",
    extra: str = "",
) -> str:
    """Return a kind: quest2, quest3, quest3s, questpro, unknown, or other.

    ``quest3s`` is checked before ``quest3`` so "Quest 3S" is not folded into
    Quest 3.
    """
    blob = _norm(" ".join((model, product, device, extra)))
    if not blob:
        return "unknown"
    if any(tok in blob for tok in _QUEST3S_TOKENS) or re.search(r"quest 3s\b", blob):
        return "quest3s"
    # Avoid matching "quest 3" inside "quest 3s" (already handled) or "quest 2".
    if any(tok in blob for tok in _QUESTPRO_TOKENS):
        return "questpro"
    if re.search(r"\bquest 3\b", blob) or any(tok in blob for tok in ("eureka", "quest3")):
        # "quest3" as a compact token, but not quest3s (already returned).
        if "quest3s" in blob.replace(" ", ""):
            return "quest3s"
        return "quest3"
    if any(tok in blob for tok in _QUEST2_TOKENS) or re.search(r"\bquest 2\b", blob):
        return "quest2"
    if "quest" in blob:
        return "unknown"
    return "other"


def is_protected_kind(kind: str) -> bool:
    return kind in PROTECTED_KINDS


@dataclass
class ConnectedDevice:
    serial: str
    state: DeviceState
    product: str = ""
    model: str = ""
    device: str = ""
    usb: str = ""
    transport_id: str = ""
    kind: str = "unknown"
    extras: dict[str, str] = field(default_factory=dict)

    @property
    def usable(self) -> bool:
        return self.state.usable

    @property
    def protected(self) -> bool:
        return is_protected_kind(self.kind)

    @property
    def display_name(self) -> str:
        if self.model:
            return self.model.replace("_", " ")
        if self.product:
            return self.product
        return self.serial

    @property
    def kind_label(self) -> str:
        return {
            "quest2": "Meta Quest 2",
            "quest3": "Meta Quest 3 (protected)",
            "quest3s": "Meta Quest 3S (protected)",
            "questpro": "Meta Quest Pro",
            "unknown": "Unknown Android device",
            "other": "Non-Quest Android device",
        }.get(self.kind, self.kind)


_DEVICES_HEADER = re.compile(r"^list of devices attached\s*$", re.I)
_KV = re.compile(r"(\S+):(\S+)")


def parse_devices(text: str) -> list[ConnectedDevice]:
    """Parse the output of ``adb devices -l``."""
    devices: list[ConnectedDevice] = []
    for raw in text.splitlines():
        line = raw.strip()
        if not line or _DEVICES_HEADER.match(line) or line.startswith("*"):
            continue
        parts = line.split()
        if len(parts) < 2:
            continue
        serial, state_s = parts[0], parts[1]
        try:
            state = DeviceState(state_s)
        except ValueError:
            state = DeviceState.UNKNOWN
        extras: dict[str, str] = {}
        for m in _KV.finditer(line):
            extras[m.group(1)] = m.group(2)
        model = extras.get("model", "").replace("_", " ")
        product = extras.get("product", "")
        dev = extras.get("device", "")
        kind = classify_headset(model=model, product=product, device=dev)
        devices.append(
            ConnectedDevice(
                serial=serial,
                state=state,
                product=product,
                model=model,
                device=dev,
                usb=extras.get("usb", ""),
                transport_id=extras.get("transport_id", ""),
                kind=kind,
                extras=extras,
            )
        )
    return devices


def list_devices(runner: AdbRunner) -> list[ConnectedDevice]:
    result = runner.run(["devices", "-l"], timeout=20)
    if not result.ok:
        raise AdbError((result.stderr or result.stdout or "adb devices failed").strip())
    return parse_devices(result.stdout)


def require_usable(
    devices: Iterable[ConnectedDevice],
    serial: str | None = None,
    *,
    allow_protected: bool = False,
    mutating: bool = False,
) -> ConnectedDevice:
    """Pick one usable device, or raise a clear error.

    When several authorized headsets are attached, ``serial`` is required.
    Mutating operations on a protected (Quest 3 family) headset are refused
    unless ``allow_protected`` is true.
    """
    devices = list(devices)
    if serial:
        matches = [d for d in devices if d.serial == serial]
        if not matches:
            known = ", ".join(d.serial for d in devices) or "(none)"
            raise AdbError(f"no device with serial {serial!r} (attached: {known})")
        dev = matches[0]
    else:
        usable = [d for d in devices if d.usable]
        if len(usable) == 1:
            dev = usable[0]
        elif len(usable) == 0:
            _raise_empty(devices)
        else:
            listing = ", ".join(f"{d.serial} ({d.display_name}, {d.state.value})" for d in usable)
            raise AdbError(
                "multiple authorized devices are attached; pass --serial to choose one: "
                + listing
            )
    if not dev.usable:
        raise AdbError(_state_message(dev))
    if mutating and dev.protected and not allow_protected:
        raise AdbError(
            f"{dev.display_name} ({dev.serial}) is a protected Quest 3-family headset. "
            "Experimental installs, recovery, and other changes are disabled until "
            "Quest 2 validation is complete. Read-only commands still work."
        )
    return dev


def _raise_empty(devices: list[ConnectedDevice]) -> None:
    if not devices:
        raise AdbError(
            "no ADB devices attached. Plug in the Quest with a data cable, put it on, "
            "and accept 'Allow USB debugging'."
        )
    bits = []
    for d in devices:
        bits.append(f"{d.serial} is {d.state.value}" + (f" ({_state_message(d)})" if not d.usable else ""))
    raise AdbError("no authorized, online device: " + "; ".join(bits))


def _state_message(dev: ConnectedDevice) -> str:
    if dev.state is DeviceState.UNAUTHORIZED:
        return (
            f"{dev.serial} is unauthorized. Put the headset on and accept "
            "'Allow USB debugging' (Always allow from this computer)."
        )
    if dev.state is DeviceState.OFFLINE:
        return f"{dev.serial} is offline. Unplug, wait a moment, and reconnect the data cable."
    return f"{dev.serial} is {dev.state.value}, not ready."
