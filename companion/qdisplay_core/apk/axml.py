# Copyright 2026 QDisplay contributors
# SPDX-License-Identifier: Apache-2.0
"""Read package name, versionCode, and versionName from an APK.

A tiny parser for the binary AndroidManifest.xml inside the APK (ZIP).
Falls back to ``aapt`` / ``aapt2 dump badging`` when a binary is on PATH
or ``QDISPLAY_AAPT`` is set. No third-party XML/APK libraries required.
"""

from __future__ import annotations

import os
import struct
import subprocess
import zipfile
from dataclasses import dataclass
from pathlib import Path

from qdisplay_core.util import popen_kwargs, which

# Res chunk types
RES_STRING_POOL = 0x0001
RES_XML = 0x0003
RES_XML_RESOURCE_MAP = 0x0180
RES_XML_START_ELEMENT = 0x0102

# Typed value data types
TYPE_NULL = 0x00
TYPE_REFERENCE = 0x01
TYPE_STRING = 0x03
TYPE_INT_DEC = 0x10
TYPE_INT_HEX = 0x11

# Well-known attribute resource IDs from android.R.attr
ATTR_VERSION_CODE = 0x0101021B
ATTR_VERSION_NAME = 0x0101021C
ATTR_PACKAGE = None  # not an android.R.attr; it is a bare "package" string


@dataclass(frozen=True)
class ApkIdentity:
    package: str
    version_code: int
    version_name: str
    source: str  # "axml" | "aapt"

    def label(self) -> str:
        ver = self.version_name or "?"
        return f"{self.package} {ver} (versionCode {self.version_code})"


class AxmlError(ValueError):
    """The APK or its manifest could not be parsed."""


def read_apk_identity(path: str | Path, *, aapt_bin: str | None = None) -> ApkIdentity:
    path = Path(path)
    if not path.is_file():
        raise AxmlError(f"APK not found: {path}")
    try:
        return _from_axml(path)
    except AxmlError:
        identity = _from_aapt(path, aapt_bin)
        if identity:
            return identity
        raise


def _from_axml(path: Path) -> ApkIdentity:
    try:
        with zipfile.ZipFile(path) as zf:
            data = zf.read("AndroidManifest.xml")
    except (zipfile.BadZipFile, KeyError, OSError) as exc:
        raise AxmlError(f"cannot read AndroidManifest.xml from {path}: {exc}") from exc
    return parse_manifest_identity(data)


def parse_manifest_identity(data: bytes) -> ApkIdentity:
    if len(data) < 8:
        raise AxmlError("manifest is too small")
    # The file is either a raw string-pool+xml or wrapped in a RES_XML chunk.
    strings: list[str] = []
    res_ids: list[int] = []
    package = ""
    version_code = 0
    version_name = ""

    offset = 0
    # Skip an outer RES_XML wrapper if present, but still walk every chunk.
    while offset + 8 <= len(data):
        typ, header_size, size = _chunk_head(data, offset)
        if size < 8 or offset + size > len(data):
            break
        if typ == RES_XML and size >= header_size:
            # Wrapper chunk: walk its contents, not past it.
            offset += header_size
            continue
        if typ == RES_STRING_POOL:
            strings = _parse_string_pool(data[offset : offset + size], header_size)
        elif typ == RES_XML_RESOURCE_MAP:
            body = data[offset + header_size : offset + size]
            res_ids = list(struct.unpack("<" + "I" * (len(body) // 4), body[: len(body) // 4 * 4]))
        elif typ == RES_XML_START_ELEMENT:
            attrs = _parse_start_element(data[offset : offset + size], header_size, strings, res_ids)
            # The <manifest> element carries package / versionCode / versionName.
            if attrs.get("_name") == "manifest" or "package" in attrs or "versionCode" in attrs:
                package = str(attrs.get("package") or package)
                vc = attrs.get("versionCode")
                if isinstance(vc, int):
                    version_code = vc
                elif isinstance(vc, str) and vc.isdigit():
                    version_code = int(vc)
                vn = attrs.get("versionName")
                if vn is not None:
                    version_name = str(vn)
                if package:
                    break
        offset += size if size else 8

    if not package:
        raise AxmlError("no package attribute in AndroidManifest.xml")
    return ApkIdentity(package, version_code, version_name, "axml")


def _chunk_head(data: bytes, offset: int) -> tuple[int, int, int]:
    typ, header_size, size = struct.unpack_from("<HHI", data, offset)
    return typ, header_size, size


def _parse_string_pool(chunk: bytes, header_size: int) -> list[str]:
    if len(chunk) < 28:
        raise AxmlError("string pool header is truncated")
    string_count, style_count, flags, strings_start, _styles_start = struct.unpack_from("<IIIII", chunk, 8)
    utf8 = bool(flags & (1 << 8))
    offsets_off = header_size
    # Some writers put the 5 fields at 8 and set header_size to 0x1C (28).
    if offsets_off < 28:
        offsets_off = 28
    strings: list[str] = []
    for i in range(string_count):
        pos = offsets_off + i * 4
        if pos + 4 > len(chunk):
            break
        (rel,) = struct.unpack_from("<I", chunk, pos)
        abs_off = strings_start + rel
        if utf8:
            strings.append(_read_utf8(chunk, abs_off))
        else:
            strings.append(_read_utf16(chunk, abs_off))
    return strings


def _u8_len(data: bytes, off: int) -> tuple[int, int]:
    if off >= len(data):
        return 0, off
    b = data[off]
    if b & 0x80:
        if off + 1 >= len(data):
            return b & 0x7F, off + 1
        return ((b & 0x7F) << 8) | data[off + 1], off + 2
    return b, off + 1


def _read_utf8(data: bytes, off: int) -> str:
    # char count, then byte count, then bytes, then 0.
    _nchars, off = _u8_len(data, off)
    nbytes, off = _u8_len(data, off)
    end = min(off + nbytes, len(data))
    return data[off:end].decode("utf-8", errors="replace")


def _read_utf16(data: bytes, off: int) -> str:
    if off + 2 > len(data):
        return ""
    (nchars,) = struct.unpack_from("<H", data, off)
    off += 2
    if nchars & 0x8000:
        if off + 2 > len(data):
            return ""
        (hi,) = struct.unpack_from("<H", data, off)
        nchars = ((nchars & 0x7FFF) << 16) | hi
        off += 2
    end = off + nchars * 2
    raw = data[off : min(end, len(data))]
    return raw.decode("utf-16-le", errors="replace")


def _str(strings: list[str], index: int) -> str:
    if index < 0 or index >= len(strings) or index == 0xFFFFFFFF:
        return ""
    return strings[index]


def _parse_start_element(
    chunk: bytes, header_size: int, strings: list[str], res_ids: list[int]
) -> dict[str, object]:
    # After the chunk header: lineNumber (u32), comment (u32), then:
    # ns, name, attrStart, attrSize, attrCount, idIndex, classIndex, styleIndex
    # The extended header is typically 16 bytes (line+comment) plus 20? The
    # comment/line sit inside header_size, which is usually 0x10.
    body = 8 if header_size < 8 else header_size
    # Some files have header_size == 16 (includes line + comment).
    if body + 20 > len(chunk):
        return {}
    ns_i, name_i, attr_start, attr_size, attr_count, _id, _cls, _style = struct.unpack_from(
        "<IIHHHHHH", chunk, body
    )
    out: dict[str, object] = {"_name": _str(strings, name_i), "_ns": _str(strings, ns_i)}
    # attrStart is relative to the start of ResXMLTree_attrExt (``body``).
    base = body + attr_start
    if attr_size < 20:
        attr_size = 20
    for i in range(attr_count):
        off = base + i * attr_size
        if off + 20 > len(chunk):
            break
        # ns, name, rawValue, (size|type), data
        _ans, aname, raw, typed, data_field = struct.unpack_from("<IIIII", chunk, off)
        data_type = (typed >> 24) & 0xFF
        value = _decode_value(data_type, data_field, raw, strings)
        key = _attr_name(aname, strings, res_ids)
        if key:
            out[key] = value
    return out


def _attr_name(index: int, strings: list[str], res_ids: list[int]) -> str:
    name = _str(strings, index)
    if name:
        return name
    if 0 <= index < len(res_ids):
        rid = res_ids[index]
        if rid == ATTR_VERSION_CODE:
            return "versionCode"
        if rid == ATTR_VERSION_NAME:
            return "versionName"
    return name


def _decode_value(data_type: int, data_field: int, raw: int, strings: list[str]) -> object:
    if data_type == TYPE_STRING:
        idx = raw if raw != 0xFFFFFFFF else data_field
        return _str(strings, idx)
    if data_type in (TYPE_INT_DEC, TYPE_INT_HEX, TYPE_REFERENCE, TYPE_NULL):
        # versionCode is typically TYPE_INT_DEC
        if data_type == TYPE_NULL and data_field == 0 and raw != 0xFFFFFFFF:
            return _str(strings, raw)
        return data_field
    if raw != 0xFFFFFFFF:
        s = _str(strings, raw)
        if s:
            return s
    return data_field


def _from_aapt(path: Path, aapt_bin: str | None) -> ApkIdentity | None:
    binary = aapt_bin or os.environ.get("QDISPLAY_AAPT") or which("aapt2") or which("aapt")
    if not binary:
        return None
    try:
        # aapt2 dump badging FILE   OR   aapt dump badging FILE
        proc = subprocess.run(
            [binary, "dump", "badging", str(path)],
            capture_output=True,
            timeout=30,
            **popen_kwargs(),
        )
    except (OSError, subprocess.TimeoutExpired):
        return None
    text = (proc.stdout or b"").decode("utf-8", errors="replace")
    return parse_badging(text, source="aapt")


def parse_badging(text: str, source: str = "aapt") -> ApkIdentity | None:
    # package: name='...' versionCode='3' versionName='0.3.0' ...
    for line in text.splitlines():
        if not line.startswith("package:"):
            continue
        def _g(key: str) -> str:
            m_start = line.find(key + "='")
            if m_start < 0:
                m_start = line.find(key + '="')
                if m_start < 0:
                    return ""
                quote = '"'
            else:
                quote = "'"
            start = m_start + len(key) + 2
            end = line.find(quote, start)
            return line[start:end] if end > start else ""

        name = _g("name")
        if not name:
            return None
        vc_s = _g("versionCode")
        try:
            vc = int(vc_s)
        except ValueError:
            vc = 0
        return ApkIdentity(name, vc, _g("versionName"), source)
    return None
