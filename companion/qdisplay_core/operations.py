# Copyright 2026 QDisplay contributors
# SPDX-License-Identifier: Apache-2.0
"""Append-only local operation history (never sent anywhere)."""

from __future__ import annotations

from datetime import datetime
from pathlib import Path

from qdisplay_core.paths import ensure_dir, operation_log_path


def log_operation(message: str, *, path: Path | None = None) -> None:
    dest = path or operation_log_path()
    ensure_dir(dest.parent)
    stamp = datetime.now().strftime("%Y-%m-%d %H:%M:%S")
    with dest.open("a", encoding="utf-8") as f:
        f.write(f"{stamp}  {message.rstrip()}\n")
