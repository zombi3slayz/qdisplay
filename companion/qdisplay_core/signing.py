# Copyright 2026 QDisplay contributors
# SPDX-License-Identifier: Apache-2.0
"""Compare signing certificates of our three APKs on the device.

The settings bridge (v0.4) requires all three packages to share one signing
key. Dev builds use the standard Android debug keystore. A mismatch means
the ContentProvider permission will be denied; we warn, we do not try to
"fix" it.
"""

from __future__ import annotations

import re
from dataclasses import dataclass

from qdisplay_core.constants import OUR_PACKAGES

_SHA256 = re.compile(r"(?:SHA-?256(?:\s*(?:digest|fingerprint)?)?\s*[:=]\s*)([0-9A-Fa-f:]{32,})", re.I)
_HEX = re.compile(r"\b([0-9A-Fa-f]{64})\b")


@dataclass
class SigningReport:
    certificates: dict[str, list[str]]
    mismatch: bool
    message: str


def parse_signing_digests(dumpsys_text: str) -> list[str]:
    """Extract SHA-256 certificate digests from ``dumpsys package`` output."""
    found: list[str] = []
    for m in _SHA256.finditer(dumpsys_text):
        found.append(_norm(m.group(1)))
    if not found:
        # Some dumpsys builds only print a bare 64-char hex near "Signatures:".
        block = dumpsys_text
        if "signatur" in dumpsys_text.lower():
            for m in _HEX.finditer(block):
                found.append(_norm(m.group(1)))
    # Unique, stable order.
    out: list[str] = []
    seen: set[str] = set()
    for d in found:
        if d and d not in seen:
            seen.add(d)
            out.append(d)
    return out


def _norm(value: str) -> str:
    return value.replace(":", "").replace(" ", "").lower()


def compare_installed_signatures(runner, serial: str, packages: tuple[str, ...] = OUR_PACKAGES) -> SigningReport:
    certs: dict[str, list[str]] = {}
    for pkg in packages:
        result = runner.run(["shell", "dumpsys", "package", pkg], serial=serial, timeout=45)
        if not result.ok or "Unable to find package" in (result.stdout or ""):
            certs[pkg] = []
            continue
        certs[pkg] = parse_signing_digests(result.stdout)
    present = {pkg: digests for pkg, digests in certs.items() if digests}
    sets = [tuple(digests) for digests in present.values()]
    mismatch = len(set(sets)) > 1 if sets else False
    if mismatch:
        message = (
            "Signing certificates differ across installed QDisplay apps. "
            "The settings bridge needs the same key on all three (dev builds "
            "use the standard debug keystore). Reinstall the mismatched APKs "
            "with one key; uninstalling wipes that app's private data, so back "
            "up settings first."
        )
    elif not present:
        message = "No signing certificates were found (packages missing, or dumpsys did not list digests)."
    else:
        message = "Installed QDisplay apps share a signing certificate (or only one is installed)."
    return SigningReport(certificates=certs, mismatch=mismatch, message=message)
