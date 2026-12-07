# Copyright 2026 QDisplay contributors
# SPDX-License-Identifier: Apache-2.0
"""``adb reverse`` for the USB path, idempotent.

The companion owns the tunnel; a standalone sender (for example the reference
``qdmp_sender.py --adb-reverse``) may also set it. Because both can, setting
it must be safe to repeat: we check ``adb reverse --list`` first and only add
the mapping when it is missing.
"""

from __future__ import annotations

import re

from qdisplay_core.video.protocol import TCP_PORT


def list_reverse(runner, serial: str | None) -> set[tuple[str, str]]:
    """Active reverse mappings as ``{(remote, local)}``, e.g. ``("tcp:47800", "tcp:47800")``."""
    result = runner.run(["reverse", "--list"], serial=serial, timeout=20)
    pairs: set[tuple[str, str]] = set()
    for line in (result.stdout or "").splitlines():
        found = re.findall(r"tcp:\d+", line)
        if len(found) >= 2:
            pairs.add((found[-2], found[-1]))
    return pairs


def ensure_adb_reverse(runner, serial: str | None, port: int = TCP_PORT) -> bool:
    """Make sure ``tcp:PORT -> tcp:PORT`` is reversed. Returns True if we added it, False if it already existed."""
    spec = f"tcp:{port}"
    if (spec, spec) in list_reverse(runner, serial):
        return False
    result = runner.run(["reverse", spec, spec], serial=serial, timeout=20)
    if not result.ok:
        raise RuntimeError(f"adb reverse {spec} failed: {(result.stderr or result.stdout).strip()}")
    return True


def remove_adb_reverse(runner, serial: str | None, port: int = TCP_PORT) -> None:
    runner.run(["reverse", "--remove", f"tcp:{port}"], serial=serial, timeout=20)
