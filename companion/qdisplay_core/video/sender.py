# Copyright 2026 QDisplay contributors
# SPDX-License-Identifier: Apache-2.0
"""Interface for the desktop video sender, plus a no-op stub.

A later implementation should:

* Listen on TCP :47800 (or ``SenderConfig.port``).
* Answer UDP discovery on :47801 and optionally advertise ``_qdmp._tcp``.
* Run ``adb reverse tcp:PORT tcp:PORT`` for the USB path, idempotently
  (:func:`qdisplay_core.video.reverse.ensure_adb_reverse`): the companion owns
  the tunnel, and a standalone sender may also set it, so repeating is safe.
* Accept one client at a time. A second client gets
  ``CONTROL {"type":"error","code":"busy"}`` and is closed (:class:`SessionGate`).
* Accept a QDMP HELLO, reply with CONFIG, then VIDEO_CONFIG + an IDR frame.
  Change CONFIG only at an IDR boundary and send the IDR immediately after
  (see :func:`qdisplay_core.video.protocol.validate_config_boundaries`).
* Use PTS in microseconds on a monotonic clock (the headset feeds it to
  MediaCodec as the presentation time; audio sync arrives with QDMP v2).
* Handle CONTROL ping/pong, keyframe requests, set_screen, theme, hud, bye.
* Leave INPUT (0x20) off in milestone 1.

The Monitor headset app is always the TCP *client*; this process is the
server. The canonical spec is ``docs/qdmp-protocol.md``. The
product sender is our GStreamer-based ``VideoSender``; the reference tool
``quest-monitor/tools/qdmp_sender.py`` stays a test/reference sender.
Until that encoder is wired up, :class:`VideoSenderStub` records
start/stop (and sets ``adb reverse`` when asked).
"""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import Callable, Protocol

from qdisplay_core.video.protocol import (
    DISCOVERY_UDP_PORT,
    ERROR_BUSY,
    TCP_PORT,
    error_message,
)
from qdisplay_core.video.reverse import ensure_adb_reverse


@dataclass
class SenderConfig:
    host: str = "0.0.0.0"
    port: int = TCP_PORT
    discovery_port: int = DISCOVERY_UDP_PORT
    codec: str = "auto"  # auto | h264 | hevc
    width: int = 1920
    height: int = 1080
    fps: int = 60
    bitrate_kbps: int = 20000
    source: str = "desktop"  # desktop | test | file
    adb_reverse: bool = False
    serial: str | None = None
    name: str = "QDisplay Companion"  # human-readable; no serials or account ids
    auth: str = "none"  # "none" in v1; PIN + TLS-PSK arrives in M3


class VideoSender(Protocol):
    """Desktop side of a QDMP session."""

    def start(self, config: SenderConfig) -> None:
        """Bind, optionally advertise, and accept one or more headset clients."""

    def stop(self) -> None:
        """Close the listen socket and any active sessions."""

    def is_running(self) -> bool:
        ...

    def send_control(self, message: dict) -> None:
        """Send a CONTROL JSON message to the active client (recenter, theme, …)."""

    def describe(self) -> str:
        """Human-readable status for the dashboard / CLI."""


class SessionGate:
    """One active client at a time; the second connection gets a ``busy`` error."""

    def __init__(self) -> None:
        self.active: str | None = None

    def try_acquire(self, peer: str) -> tuple[bool, bytes | None]:
        """Returns ``(True, None)`` if ``peer`` is now the active client, else ``(False, busy_message_bytes)``.

        The caller sends the bytes to the rejected client and closes it; the
        active session is untouched. (the v1 draft of docs/qdmp-protocol.md said a new HELLO
        replaces the old session; the lead's answer for M1 is one client + busy.)
        """
        if self.active is None or self.active == peer:
            self.active = peer
            return True, None
        return False, error_message(ERROR_BUSY, "another headset is already streaming")

    def release(self, peer: str) -> None:
        if self.active == peer:
            self.active = None


@dataclass
class VideoSenderStub:
    """Placeholder used until the product encoder is implemented."""

    started: bool = False
    config: SenderConfig | None = None
    controls: list[dict] = field(default_factory=list)
    log: Callable[[str], None] | None = None
    runner: object | None = None  # guarded adb runner, only needed for adb_reverse
    reverse_added: bool | None = None

    def start(self, config: SenderConfig) -> None:
        self.config = config
        self.started = True
        if config.adb_reverse and self.runner is not None:
            self.reverse_added = ensure_adb_reverse(self.runner, config.serial, config.port)
        if self.log:
            self.log(
                f"video sender stub started ({config.codec} {config.width}x{config.height}@"
                f"{config.fps}). This build does not encode frames. Use the reference tool "
                "quest-monitor/tools/qdmp_sender.py (reference), or plug the GStreamer VideoSender in here."
            )

    def stop(self) -> None:
        self.started = False
        if self.log:
            self.log("video sender stub stopped")

    def is_running(self) -> bool:
        return self.started

    def send_control(self, message: dict) -> None:
        self.controls.append(dict(message))

    def describe(self) -> str:
        if not self.started or not self.config:
            return "Video sender is a stub (not running). Desktop capture is not included in this build."
        c = self.config
        return (
            f"Video sender stub is 'running' on TCP {c.port} (no actual bind). "
            f"Requested {c.codec} {c.width}x{c.height}@{c.fps} {c.bitrate_kbps} kbps, source={c.source}. "
            "Hook a real implementation or run quest-monitor/tools/qdmp_sender.py."
        )
