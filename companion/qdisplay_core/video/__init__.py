# Copyright 2026 QDisplay contributors
# SPDX-License-Identifier: Apache-2.0
"""Desktop video sender interface (QDMP).

The product encoder is not implemented here. This package documents the
wire format already used by the Monitor app and ships a stub plus framing
helpers so a later implementation (or the reference tool
``quest-monitor/tools/qdmp_sender.py``) can plug in cleanly.

The canonical spec is ``docs/qdmp-protocol.md`` (the repo's copy of QDMP,
synced from the Monitor tree until Monitor moves to ``apps/monitor`` in M2);
see also the "Video sender" section of ``companion/qdisplay_core/README.md``.
"""

from qdisplay_core.video.protocol import (
    CONFIG,
    CONTROL,
    DISCOVERY_UDP_PORT,
    FLAG_DISCONTINUITY,
    FLAG_KEYFRAME,
    HELLO,
    INPUT,
    HEADER_STRUCT,
    MDNS_TYPE,
    MIN_VERSION,
    TCP_PORT,
    VERSION,
    VIDEO_CONFIG,
    VIDEO_FRAME,
    pack_message,
    unpack_header,
)
from qdisplay_core.video.sender import SenderConfig, VideoSender, VideoSenderStub

__all__ = [
    "CONFIG",
    "CONTROL",
    "DISCOVERY_UDP_PORT",
    "FLAG_DISCONTINUITY",
    "FLAG_KEYFRAME",
    "HELLO",
    "INPUT",
    "HEADER_STRUCT",
    "MDNS_TYPE",
    "MIN_VERSION",
    "SenderConfig",
    "TCP_PORT",
    "VERSION",
    "VIDEO_CONFIG",
    "VIDEO_FRAME",
    "VideoSender",
    "VideoSenderStub",
    "pack_message",
    "unpack_header",
]
