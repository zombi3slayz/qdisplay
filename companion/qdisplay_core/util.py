# Copyright 2026 QDisplay contributors
# SPDX-License-Identifier: Apache-2.0
"""Small shared helpers (hashing, process flags, time)."""

from __future__ import annotations

import hashlib
import os
import subprocess
from pathlib import Path
from typing import Any


def sha256_file(path: Path, chunk: int = 1024 * 1024) -> str:
    h = hashlib.sha256()
    with Path(path).open("rb") as f:
        while True:
            block = f.read(chunk)
            if not block:
                break
            h.update(block)
    return h.hexdigest()


def sha256_bytes(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


def popen_kwargs() -> dict[str, Any]:
    """Hide console windows on Windows; never inherit stdin."""
    kw: dict[str, Any] = {"stdin": subprocess.DEVNULL}
    if os.name == "nt":
        kw["creationflags"] = getattr(subprocess, "CREATE_NO_WINDOW", 0)
    return kw


def which(cmd: str) -> str | None:
    """``shutil.which`` that does not search the current directory on Windows."""
    import shutil

    if os.name != "nt":
        return shutil.which(cmd)
    key = "NoDefaultCurrentDirectoryInExePath"
    existed = key in os.environ
    old = os.environ.get(key)
    os.environ[key] = "1"
    try:
        return shutil.which(cmd)
    finally:
        if existed:
            if old is not None:
                os.environ[key] = old
        else:
            os.environ.pop(key, None)
