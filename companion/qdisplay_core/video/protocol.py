# Copyright 2026 QDisplay contributors
# SPDX-License-Identifier: Apache-2.0
"""QDMP v1 framing constants and helpers.

The canonical spec is ``docs/qdmp-protocol.md`` (the repo's copy of QDMP,
synced from the Monitor tree until Monitor moves to ``apps/monitor`` in M2);
this module only mirrors the wire constants. It matches
``io.github.zombi3slayz.qdisplay.monitor.Proto`` and the reference sender
``quest-monitor/tools/qdmp_sender.py`` (big-endian header, magic ``QD``).
"""

from __future__ import annotations

import json
import struct
from typing import Any, NamedTuple

VERSION = 1
MIN_VERSION = 1
TCP_PORT = 47800
DISCOVERY_UDP_PORT = 47801
MDNS_TYPE = "_qdmp._tcp.local."

HEADER_LEN = 16
MAX_PAYLOAD = 16 * 1024 * 1024
MAGIC = b"QD"

HELLO = 0x01
CONFIG = 0x02
CONTROL = 0x03
VIDEO_CONFIG = 0x10
VIDEO_FRAME = 0x11
INPUT = 0x20  # off in milestone 1 (HELLO input_backchannel=false, CONFIG input=false)
# 0x30-0x3F: audio, QDMP v2, on the same socket. Skip unknown types by length.
AUDIO_FIRST = 0x30
AUDIO_LAST = 0x3F

# CONTROL {"type":"error","code":...}: the closed set from docs/qdmp-protocol.md.
ERROR_VERSION = "version"
ERROR_BUSY = "busy"
ERROR_UNSUPPORTED_CODEC = "unsupported_codec"
ERROR_AUTH_REQUIRED = "auth_required"
ERROR_BAD_MESSAGE = "bad_message"
ERROR_CODES = (
    ERROR_VERSION,
    ERROR_BUSY,
    ERROR_UNSUPPORTED_CODEC,
    ERROR_AUTH_REQUIRED,
    ERROR_BAD_MESSAGE,
)

# CONFIG.features: advertise force_idr only when the encoder can force an IDR within 100 ms.
FEATURE_FORCE_IDR = "force_idr"

# Backends that cannot meet that budget (the current stub, and an ffmpeg pipe).
_NO_FORCE_IDR_BACKENDS = frozenset({"stub", "ffmpeg-pipe", "ffmpeg"})
_FORCE_IDR_BACKENDS = frozenset({"gstreamer"})

BITRATE_MIN_KBPS = 1000
BITRATE_MAX_KBPS = 50_000

FLAG_KEYFRAME = 0x01
FLAG_DISCONTINUITY = 0x02

# magic (2s) type (B) flags (B) length (I) pts microseconds (q) — all big-endian
HEADER_STRUCT = struct.Struct(">2sBBIq")
assert HEADER_STRUCT.size == HEADER_LEN


class QdmpHeader(NamedTuple):
    type: int
    flags: int
    length: int
    pts_us: int


def pack_message(mtype: int, payload: bytes, flags: int = 0, pts_us: int = 0) -> bytes:
    if len(payload) > MAX_PAYLOAD:
        raise ValueError(f"QDMP payload too large: {len(payload)} > {MAX_PAYLOAD}")
    return HEADER_STRUCT.pack(MAGIC, mtype, flags, len(payload), pts_us) + payload


class QdmpError(ValueError):
    """A protocol violation. ``code`` is one of :data:`ERROR_CODES` (usually ``bad_message``)."""

    def __init__(self, message: str, code: str = ERROR_BAD_MESSAGE) -> None:
        super().__init__(message)
        self.code = code


def unpack_header(data: bytes) -> QdmpHeader:
    if len(data) < HEADER_LEN:
        raise QdmpError("QDMP header is truncated", ERROR_BAD_MESSAGE)
    magic, mtype, flags, length, pts = HEADER_STRUCT.unpack(data[:HEADER_LEN])
    if magic != MAGIC:
        raise QdmpError(f"bad QDMP magic {magic!r}", ERROR_BAD_MESSAGE)
    if length < 0 or length > MAX_PAYLOAD:
        raise QdmpError(f"bad QDMP length {length}", ERROR_BAD_MESSAGE)
    return QdmpHeader(mtype, flags, length, pts)


def is_audio_type(mtype: int) -> bool:
    return AUDIO_FIRST <= mtype <= AUDIO_LAST


def pts_us_from_monotonic_ns(ns: int) -> int:
    """PTS is microseconds on the sender's monotonic clock (also the MediaCodec presentation time)."""
    return int(ns // 1000)


def control_message(payload: dict[str, Any], pts_us: int = 0) -> bytes:
    return pack_message(CONTROL, json.dumps(payload, separators=(",", ":")).encode("utf-8"), pts_us=pts_us)


def error_message(code: str, message: str, pts_us: int = 0) -> bytes:
    """A CONTROL error. ``code`` must be one of :data:`ERROR_CODES`."""
    if code not in ERROR_CODES:
        raise ValueError(f"unknown QDMP error code {code!r}; use one of {ERROR_CODES}")
    return control_message({"type": "error", "code": code, "message": message}, pts_us)


def force_idr_capability(backend: str) -> bool:
    """Whether this encoder backend may advertise ``force_idr`` in CONFIG.features.

    Only backends that can force an IDR within 100 ms qualify. The VideoSender
    stub and an ffmpeg-pipe path (including ``qdmp_sender.py``) must return
    False; the product GStreamer sender returns True.
    """
    name = (backend or "").strip().lower()
    if name in _NO_FORCE_IDR_BACKENDS:
        return False
    return name in _FORCE_IDR_BACKENDS


def config_features(*, force_idr: bool) -> list[str]:
    """CONFIG.features: include ``force_idr`` only when the encoder can honour it."""
    return [FEATURE_FORCE_IDR] if force_idr else []


def config_payload(
    *,
    codec: str = "h264",
    width: int = 1920,
    height: int = 1080,
    fps: int = 60,
    bitrate_kbps: int = 20000,
    session: str = "",
    input_enabled: bool = False,
    auth: str = "none",
    version: int = VERSION,
    force_idr: bool = False,
    color: dict[str, Any] | None = None,
) -> dict[str, Any]:
    """Build a CONFIG object. ``features`` is omitted when nothing is advertised (stub / ffmpeg-pipe)."""
    payload: dict[str, Any] = {
        "type": "config",
        "version": version,
        "codec": codec,
        "width": width,
        "height": height,
        "fps": fps,
        "bitrate_kbps": bitrate_kbps,
        "session": session,
        "input": bool(input_enabled),
        "auth": auth,
    }
    if color:
        payload["color"] = color
    features = config_features(force_idr=force_idr)
    if features:
        payload["features"] = features
    return payload


def parse_control(payload: bytes) -> dict[str, Any]:
    """Parse a CONTROL JSON payload. Unparseable JSON is ``bad_message``."""
    try:
        obj = json.loads(payload.decode("utf-8"))
    except (UnicodeDecodeError, json.JSONDecodeError) as exc:
        raise QdmpError(f"unparseable CONTROL JSON: {exc}", ERROR_BAD_MESSAGE) from exc
    if not isinstance(obj, dict) or not isinstance(obj.get("type"), str):
        raise QdmpError("CONTROL is not a JSON object with a type", ERROR_BAD_MESSAGE)
    return obj


def keyframe_ack_message(reason: str, pts_us: int) -> bytes:
    """CONTROL keyframe_ack (headset → PC after a requested IDR, or optional PC → headset)."""
    return control_message({"type": "keyframe_ack", "reason": reason, "pts_us": int(pts_us)}, pts_us=int(pts_us))


def parse_keyframe_ack(msg: dict[str, Any]) -> tuple[str, int]:
    if msg.get("type") != "keyframe_ack":
        raise ValueError(f"expected keyframe_ack, got {msg.get('type')!r}")
    return str(msg.get("reason") or ""), int(msg["pts_us"])


def apply_bitrate_hint(
    requested_kbps: int,
    *,
    dropped: int | None = None,
    min_kbps: int = BITRATE_MIN_KBPS,
    max_kbps: int = BITRATE_MAX_KBPS,
) -> dict[str, int | None]:
    """Clamp a headset ``set_bitrate`` hint to a safe range.

    The product sender should apply ``kbps`` to the encoder; the stub and an
    ffmpeg-pipe path record it (the pipe cannot always reconfigure mid-stream).
    """
    requested = int(requested_kbps)
    kbps = max(int(min_kbps), min(int(max_kbps), requested))
    return {"kbps": kbps, "requested_kbps": requested, "dropped": dropped}


def parse_set_bitrate(
    msg: dict[str, Any],
    *,
    min_kbps: int = BITRATE_MIN_KBPS,
    max_kbps: int = BITRATE_MAX_KBPS,
) -> dict[str, int | None]:
    if msg.get("type") != "set_bitrate":
        raise ValueError(f"expected set_bitrate, got {msg.get('type')!r}")
    dropped = msg.get("dropped")
    if dropped is not None:
        dropped = int(dropped)
    return apply_bitrate_hint(int(msg["kbps"]), dropped=dropped, min_kbps=min_kbps, max_kbps=max_kbps)


def announce_payload(name: str, port: int = TCP_PORT, codecs: tuple[str, ...] = ("h264",), auth: str = "none") -> dict:
    """UDP discovery reply. ``name`` is human readable and must not contain serials or account ids."""
    return {
        "proto": "qdmp",
        "type": "announce",
        "version": VERSION,
        "min_version": MIN_VERSION,
        "name": name,
        "port": port,
        "codecs": list(codecs),
        "auth": auth,
    }


def mdns_txt(name: str, port: int = TCP_PORT, codecs: tuple[str, ...] = ("h264",), auth: str = "none") -> dict[str, str]:
    """TXT record for ``_qdmp._tcp``: version, port, name, codecs, auth."""
    return {
        "version": str(VERSION),
        "port": str(port),
        "name": name,
        "codecs": ",".join(codecs),
        "auth": auth,
    }


def validate_config_boundaries(messages: list[tuple[int, int]]) -> list[str]:
    """Check the rule "CONFIG changes only at an IDR boundary, followed immediately by an IDR".

    ``messages`` is the sender's output as ``(type, flags)`` pairs. After every
    CONFIG the next video messages must be an optional VIDEO_CONFIG and then a
    VIDEO_FRAME with the KEYFRAME flag; no delta frame may come between.
    Returns a list of problems (empty means the stream obeys the rule).
    """
    problems: list[str] = []
    i = 0
    while i < len(messages):
        mtype, _flags = messages[i]
        if mtype == CONFIG:
            j = i + 1
            while j < len(messages) and messages[j][0] not in (VIDEO_CONFIG, VIDEO_FRAME):
                j += 1  # CONTROL messages may interleave
            if j < len(messages) and messages[j][0] == VIDEO_CONFIG:
                j += 1
                while j < len(messages) and messages[j][0] not in (VIDEO_FRAME,):
                    j += 1
            if j >= len(messages):
                problems.append(f"CONFIG at #{i} is not followed by an IDR")
            elif not messages[j][1] & FLAG_KEYFRAME:
                problems.append(f"CONFIG at #{i} is followed by a delta frame at #{j}, not an IDR")
        i += 1
    return problems
