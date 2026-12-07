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
* Handle CONTROL ping/pong, keyframe requests, keyframe_ack, set_bitrate hints,
  set_screen, theme, hud, bye.
* Advertise ``CONFIG.features: ["force_idr"]`` only when the encoder can force
  an IDR within 100 ms (not the stub, not an ffmpeg pipe).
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
    config_payload,
    error_message,
    force_idr_capability,
    parse_keyframe_ack,
    parse_set_bitrate,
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
    backend: str = "stub"  # stub | ffmpeg-pipe | gstreamer
    force_idr: bool | None = None  # None: derived from backend; never True for stub / ffmpeg-pipe

    def __post_init__(self) -> None:
        capable = force_idr_capability(self.backend)
        if self.force_idr is None:
            self.force_idr = capable
        elif self.force_idr and not capable:
            # A backend that cannot meet the 100 ms budget must not advertise it.
            self.force_idr = False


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
        active session is untouched. Call this only when the new client has
        sent HELLO: a probe TCP connect with no HELLO is not a second client.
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
    """Placeholder used until the product encoder is implemented.

    Cannot force an IDR within 100 ms, so CONFIG never advertises ``force_idr``
    (same rule as an ffmpeg-pipe sender). Inbound ``set_bitrate`` and
    ``keyframe_ack`` are recorded; a ``keyframe`` request is noted but not acked.
    """

    started: bool = False
    config: SenderConfig | None = None
    controls: list[dict] = field(default_factory=list)
    log: Callable[[str], None] | None = None
    runner: object | None = None  # guarded adb runner, only needed for adb_reverse
    reverse_added: bool | None = None
    keyframe_requests: list[str] = field(default_factory=list)
    keyframe_acks: list[tuple[str, int]] = field(default_factory=list)
    bitrate_hints: list[dict] = field(default_factory=list)
    session_id: str = "stub-session"

    def start(self, config: SenderConfig) -> None:
        # The stub encoder cannot force an IDR; pin the flag off even if a caller set it.
        if config.backend in ("", "gstreamer"):
            config.backend = "stub"
        config.force_idr = force_idr_capability(config.backend)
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

    def advertised_config(self) -> dict:
        """CONFIG JSON this stub would send. ``force_idr`` is never included."""
        c = self.config or SenderConfig()
        return config_payload(
            codec=c.codec if c.codec != "auto" else "h264",
            width=c.width,
            height=c.height,
            fps=c.fps,
            bitrate_kbps=c.bitrate_kbps,
            session=self.session_id,
            auth=c.auth,
            force_idr=bool(c.force_idr),
        )

    def handle_control(self, message: dict) -> dict | None:
        """Apply an inbound CONTROL from the headset. Unknown types are ignored.

        Returns an optional outbound CONTROL (for example a ``pong``). A
        ``keyframe`` request is recorded but not acked: this stub cannot force
        an IDR. A ``set_bitrate`` hint is clamped and stored on the config.
        """
        typ = message.get("type")
        if typ == "set_bitrate":
            hint = parse_set_bitrate(message)
            self.bitrate_hints.append(hint)
            if self.config is not None:
                self.config.bitrate_kbps = int(hint["kbps"])
            return None
        if typ == "keyframe_ack":
            self.keyframe_acks.append(parse_keyframe_ack(message))
            return None
        if typ == "keyframe":
            self.keyframe_requests.append(str(message.get("reason") or ""))
            return None
        if typ == "ping":
            return {"type": "pong", "t_us": message.get("t_us")}
        return None

    def describe(self) -> str:
        if not self.started or not self.config:
            return "Video sender is a stub (not running). Desktop capture is not included in this build."
        c = self.config
        return (
            f"Video sender stub is 'running' on TCP {c.port} (no actual bind). "
            f"Requested {c.codec} {c.width}x{c.height}@{c.fps} {c.bitrate_kbps} kbps, source={c.source}. "
            "Hook a real implementation or run quest-monitor/tools/qdmp_sender.py."
        )
