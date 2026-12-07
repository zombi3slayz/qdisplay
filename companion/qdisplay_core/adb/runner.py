# Copyright 2026 QDisplay contributors
# SPDX-License-Identifier: Apache-2.0
"""ADB process runner abstraction.

The real runner shells out to adb. Tests inject :class:`FakeAdbRunner`
(defined under ``tests/``) so no device is ever touched from this tree.
"""

from __future__ import annotations

import subprocess
from dataclasses import dataclass
from pathlib import Path
from typing import Protocol, Sequence

from qdisplay_core.util import popen_kwargs


class AdbError(RuntimeError):
    """adb failed, was missing, or returned a non-zero status."""


@dataclass(frozen=True)
class AdbResult:
    args: tuple[str, ...]
    returncode: int
    stdout: str
    stderr: str

    @property
    def ok(self) -> bool:
        return self.returncode == 0

    def text(self) -> str:
        return self.stdout


class AdbRunner(Protocol):
    def run(
        self,
        args: Sequence[str],
        *,
        serial: str | None = None,
        timeout: float = 60,
        check: bool = False,
    ) -> AdbResult:
        """Run ``adb [-s SERIAL] *args``. stdout/stderr are text (locale/UTF-8)."""
        ...

    def adb_path(self) -> str:
        ...


class RealAdbRunner:
    def __init__(self, binary: str | Path):
        self._binary = str(binary)

    def adb_path(self) -> str:
        return self._binary

    def run(
        self,
        args: Sequence[str],
        *,
        serial: str | None = None,
        timeout: float = 60,
        check: bool = False,
    ) -> AdbResult:
        cmd = [self._binary]
        if serial:
            cmd.extend(["-s", serial])
        cmd.extend(str(a) for a in args)
        try:
            proc = subprocess.run(
                cmd,
                capture_output=True,
                timeout=timeout,
                **popen_kwargs(),
            )
        except FileNotFoundError as exc:
            raise AdbError(f"adb binary not found: {self._binary}") from exc
        except subprocess.TimeoutExpired as exc:
            raise AdbError(f"adb timed out after {timeout}s: {' '.join(cmd)}") from exc
        stdout = _decode(proc.stdout)
        stderr = _decode(proc.stderr)
        result = AdbResult(tuple(cmd), proc.returncode, stdout, stderr)
        if check and not result.ok:
            raise AdbError(self._format_error(result))
        return result

    @staticmethod
    def _format_error(result: AdbResult) -> str:
        detail = (result.stderr or result.stdout).strip() or f"exit {result.returncode}"
        return f"adb failed ({result.returncode}): {detail}"


class GuardedRunner:
    """Wrap any runner so every command passes an allow-list ``guard`` first.

    The dashboard and the CLI always hand the core a GuardedRunner (real or
    fake adb underneath), so the core cannot issue a command outside
    :mod:`qdisplay_core.guard`.
    """

    def __init__(self, inner: AdbRunner, guard=None):
        if guard is None:
            from qdisplay_core.guard import guard as default_guard

            guard = default_guard
        self._inner = inner
        self._guard = guard

    def adb_path(self) -> str:
        return self._inner.adb_path()

    def run(self, args, *, serial=None, timeout: float = 60, check: bool = False) -> AdbResult:
        self._guard([str(a) for a in args])
        return self._inner.run(args, serial=serial, timeout=timeout, check=check)

    def __getattr__(self, name):  # expose fake-device helpers in tests
        return getattr(self._inner, name)


def _decode(data: bytes) -> str:
    return data.decode("utf-8", errors="replace").replace("\r\n", "\n")


def combine_output(result: AdbResult) -> str:
    return "\n".join(s for s in (result.stdout, result.stderr) if s)
