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

# CONTROL {"type":"error","code":...}: the small, closed set from docs/qdmp-protocol.md.
ERROR_VERSION = "version"
ERROR_BUSY = "busy"
ERROR_CODEC = "codec"
ERROR_INTERNAL = "internal"
ERROR_CODES = (ERROR_VERSION, ERROR_BUSY, ERROR_CODEC, ERROR_INTERNAL)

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


def unpack_header(data: bytes) -> QdmpHeader:
    if len(data) < HEADER_LEN:
        raise ValueError("QDMP header is truncated")
    magic, mtype, flags, length, pts = HEADER_STRUCT.unpack(data[:HEADER_LEN])
    if magic != MAGIC:
        raise ValueError(f"bad QDMP magic {magic!r}")
    if length < 0 or length > MAX_PAYLOAD:
        raise ValueError(f"bad QDMP length {length}")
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
