#!/usr/bin/env python3
# Copyright 2026 QDisplay contributors
# SPDX-License-Identifier: Apache-2.0
"""Fetch a QDisplay Team link gist and print a readable summary.

Saves the latest screenshot (decoded from screenshot.b64) and the other
session files into a folder.

Auth: the GitHub CLI (`gh`) if it is logged in, otherwise GITHUB_TOKEN.
The token is never stored or printed. Secret gists are readable by anyone
who has the URL, including this tool.

Example:
    python3 read_session.py https://gist.github.com/USER/ID
    python3 read_session.py ID --out ./session-copy
"""
from __future__ import annotations

import argparse
import base64
import json
import os
import re
import shutil
import ssl
import subprocess
import sys
import urllib.error
import urllib.request
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

API_VERSION = "2022-11-28"
USER_AGENT = "qdisplay-teamlink-reader"


def _scrub(text: str) -> str:
    for candidate in (
        os.environ.get("GITHUB_TOKEN") or "",
        os.environ.get("GH_TOKEN") or "",
    ):
        if candidate and len(candidate) >= 8:
            text = text.replace(candidate, "[redacted-token]")
    return text


def parse_gist_id(raw: str) -> str:
    text = raw.strip()
    # https://gist.github.com/user/id or https://gist.github.com/id
    m = re.search(r"gist\.github\.com/(?:[^/]+/)?([0-9a-f]+)", text, re.I)
    if m:
        return m.group(1)
    # api url
    m = re.search(r"api\.github\.com/gists/([0-9a-f]+)", text, re.I)
    if m:
        return m.group(1)
    if re.fullmatch(r"[0-9a-f]+", text, re.I):
        return text
    raise ValueError(f"not a gist id or URL: {raw}")


def which(cmd: str) -> str | None:
    """shutil.which, but never search the current directory on Windows. See teamlink.which."""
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
            os.environ[key] = old  # type: ignore[assignment]
        else:
            os.environ.pop(key, None)


def _gh_bin() -> str | None:
    """Find the GitHub CLI: PATH first, then common install spots (a GUI-launched or
    just-installed shell often lacks Homebrew's / the Windows installer's PATH entry)."""
    found = which("gh") or which("gh.exe")
    if found:
        return found
    cands: list[Path] = []
    if sys.platform == "darwin":
        cands = [Path("/opt/homebrew/bin/gh"), Path("/usr/local/bin/gh")]
    elif os.name == "nt":
        for base in (os.environ.get("ProgramFiles"), os.environ.get("LOCALAPPDATA")):
            if base:
                cands += [Path(base) / "GitHub CLI" / "gh.exe", Path(base) / "Programs" / "GitHub CLI" / "gh.exe"]
    for cand in cands:
        if cand.is_file():
            return str(cand)
    return None


def _no_window() -> dict[str, Any]:
    kw: dict[str, Any] = {"stdin": subprocess.DEVNULL}
    if os.name == "nt":
        kw["creationflags"] = subprocess.CREATE_NO_WINDOW
    return kw


def _token() -> str | None:
    tok = os.environ.get("GITHUB_TOKEN") or os.environ.get("GH_TOKEN")
    if tok:
        tok = tok.strip()
    return tok or None


def urlopen_checked(req: "urllib.request.Request", timeout: float = 60):
    """urllib.request.urlopen with a macOS fix: python.org builds of Python ship without
    CA certificates until 'Install Certificates.command' is run, which gives
    CERTIFICATE_VERIFY_FAILED. On macOS retry once with the system bundle."""
    try:
        return urllib.request.urlopen(req, timeout=timeout)
    except urllib.error.URLError as exc:
        reason = getattr(exc, "reason", None)
        if sys.platform == "darwin" and isinstance(reason, ssl.SSLCertVerificationError) \
                and os.path.isfile("/etc/ssl/cert.pem"):
            sys.stderr.write(
                "note: Python could not verify GitHub's certificate. Using /etc/ssl/cert.pem instead. "
                "To fix this permanently run 'Install Certificates.command' in /Applications/Python 3.x/.\n")
            ctx = ssl.create_default_context(cafile="/etc/ssl/cert.pem")
            return urllib.request.urlopen(req, timeout=timeout, context=ctx)
        raise


def fetch_gist(gist_id: str) -> dict[str, Any]:
    gh = _gh_bin()
    if gh:
        try:
            proc = subprocess.run(
                [gh, "api", f"gists/{gist_id}"],
                stdout=subprocess.PIPE,
                stderr=subprocess.PIPE,
                timeout=60,
                env={**os.environ, "GH_PROMPT_DISABLED": "1"},
                **_no_window(),
            )
        except subprocess.TimeoutExpired as exc:
            raise RuntimeError("gh api timed out") from exc
        except FileNotFoundError:
            gh = None
        else:
            if proc.returncode == 0:
                return json.loads(proc.stdout.decode("utf-8"))
            err = _scrub(proc.stderr.decode("utf-8", "replace").strip())
            # Fall through to token / anonymous if gh is not authenticated.
            if "401" not in err and "403" not in err and "not logged" not in err.lower():
                raise RuntimeError(err or "gh api failed")
    token = _token()
    url = f"https://api.github.com/gists/{gist_id}"
    headers = {
        "Accept": "application/vnd.github+json",
        "X-GitHub-Api-Version": API_VERSION,
        "User-Agent": USER_AGENT,
    }
    if token:
        headers["Authorization"] = "Bearer " + token
    req = urllib.request.Request(url, headers=headers, method="GET")
    try:
        with urlopen_checked(req, 60) as resp:
            raw = resp.read()
    except urllib.error.HTTPError as exc:
        detail = _scrub(exc.read().decode("utf-8", "replace")[:400])
        raise RuntimeError(f"GitHub API {exc.code}: {detail}") from None
    except urllib.error.URLError as exc:
        raise RuntimeError(f"GitHub API network error: {exc.reason}") from None
    return json.loads(raw.decode("utf-8"))


def file_content(gist: dict[str, Any], name: str) -> str | None:
    files = gist.get("files") or {}
    info = files.get(name)
    if not info:
        return None
    content = info.get("content")
    if content is None or info.get("truncated"):
        raw_url = info.get("raw_url")
        if not raw_url:
            return content
        return _fetch_raw(raw_url)
    return content


def _fetch_raw(url: str) -> str:
    headers = {"User-Agent": USER_AGENT, "Accept": "text/plain"}
    token = _token()
    if token:
        headers["Authorization"] = "Bearer " + token
    req = urllib.request.Request(url, headers=headers, method="GET")
    with urlopen_checked(req, 60) as resp:
        return resp.read().decode("utf-8", "replace")


def decode_screenshot(b64_text: str | None) -> bytes | None:
    if not b64_text:
        return None
    cleaned = re.sub(r"\s+", "", b64_text)
    if not cleaned:
        return None
    try:
        data = base64.b64decode(cleaned, validate=False)
    except Exception:
        return None
    if not data.startswith(b"\x89PNG\r\n\x1a\n"):
        return None
    return data


def load_json(text: str | None) -> Any:
    if not text:
        return None
    try:
        return json.loads(text)
    except json.JSONDecodeError:
        return None


def fmt_time(value: str | None) -> str:
    if not value:
        return "?"
    text = value.strip()
    dt = None
    for candidate in (text, text.replace("Z", "+00:00")):
        try:
            dt = datetime.fromisoformat(candidate)
            break
        except ValueError:
            continue
    if dt is None:
        return text
    if dt.tzinfo is None:
        dt = dt.replace(tzinfo=timezone.utc)
    utc = dt.astimezone(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")
    # The machine's own zone: no tzdata package needed (Windows has no system tz database).
    local = dt.astimezone()
    off = local.strftime("%z")
    tag = ", ".join(x for x in (local.tzname() or "", f"UTC{off[:3]}:{off[3:]}" if len(off) == 5 else "") if x)
    local_s = local.strftime("%Y-%m-%d %I:%M:%S %p") + (f" ({tag})" if tag else "")
    return f"{local_s}  /  {utc}"


def print_summary(gist: dict[str, Any], saved_dir: Path, screenshot_path: Path | None) -> None:
    status = load_json(file_content(gist, "status.json")) or {}
    meta = load_json(file_content(gist, "meta.json")) or {}
    events = file_content(gist, "events.log") or ""
    crash = file_content(gist, "crash.txt") or ""
    note = (file_content(gist, "screenshot.note.txt") or "").strip()
    html_url = gist.get("html_url") or ""
    updated = gist.get("updated_at") or meta.get("updated_utc")

    inp = status.get("input") if isinstance(status, dict) else None
    if not isinstance(inp, dict):
        inp = {}
    device = status.get("device") if isinstance(status, dict) else None
    if isinstance(device, dict):
        device_s = device.get("model") or json.dumps(device, sort_keys=True)
    else:
        device_s = device or "?"

    gamepads = status.get("connected_gamepads") if isinstance(status, dict) else None
    if isinstance(gamepads, list):
        gp = ", ".join(
            (g.get("name") if isinstance(g, dict) else str(g)) for g in gamepads
        ) or "(none)"
    else:
        gp = str(gamepads) if gamepads else "(none)"

    errors = status.get("errors") if isinstance(status, dict) else None
    last_inputs = status.get("last_inputs") if isinstance(status, dict) else None

    print("=== QDisplay Team link session ===")
    if html_url:
        print(f"Gist: {html_url}")
    print(f"Updated: {fmt_time(updated)}")
    if meta.get("mock"):
        print("Note: this gist was produced with --mock (sample data).")
    if meta.get("ended"):
        print("Session has ended.")
    print()
    if status.get("error") and len(status) <= 2:
        print(f"Status error: {status.get('error')}")
    else:
        print(f"App:     {status.get('app_version', '?')}")
        print(f"Device:  {device_s}")
        print(f"Screen:  {status.get('screen', '?')}")
        print(f"Focused: {status.get('focused_element', '?')}")
        print(f"Theme:   {status.get('theme', '?')}")
        print(f"Input:   {inp.get('active_source', '?')}")
        print(f"Gamepads:{(' ' + gp) if gp else ' (none)'}")
        print(f"Headset: {fmt_time(status.get('ts'))}")
    print()
    print("Last inputs:")
    if not last_inputs:
        print("  (none)")
    elif isinstance(last_inputs, list):
        for item in last_inputs[-20:]:
            if isinstance(item, dict):
                print(
                    "  - "
                    f"{item.get('ts', '?')}  {item.get('source', '?')}  "
                    f"{item.get('device_name', '')}  "
                    f"{item.get('keycode_or_gesture', '?')}  {item.get('action', '?')}"
                )
            else:
                print(f"  - {item}")
    else:
        print(f"  {last_inputs}")
    print()
    print("Errors:")
    if not errors:
        print("  (none)")
    elif isinstance(errors, list):
        for err in errors:
            if isinstance(err, dict):
                print(f"  - {err.get('ts', '?')}  {err.get('level', 'error')}: {err.get('message', err)}")
            else:
                print(f"  - {err}")
    else:
        print(f"  {errors}")
    print()
    crash_s = crash.strip()
    if not crash_s or crash_s == "(none)":
        print("Crash file: (none)")
    else:
        print("Crash file:")
        for line in crash_s.splitlines()[:40]:
            print(f"  {line}")
    ev = events.strip()
    if ev and ev != "(empty)":
        print()
        print("Events (last 15 lines):")
        for line in ev.splitlines()[-15:]:
            print(f"  {line}")
    print()
    if note:
        print(f"Screenshot note: {note}")
    if screenshot_path:
        print(f"Screenshot saved: {screenshot_path}")
    else:
        print("Screenshot saved: (none)")
    print(f"Files saved under: {saved_dir}")


def save_files(gist: dict[str, Any], out_dir: Path) -> Path | None:
    out_dir.mkdir(parents=True, exist_ok=True)
    names = [
        "SUMMARY.md",
        "status.json",
        "meta.json",
        "recent.jsonl",
        "events.log",
        "crash.txt",
        "screenshot.b64",
        "screenshot.note.txt",
    ]
    for name in names:
        content = file_content(gist, name)
        if content is None:
            continue
        with open(out_dir / name, "w", encoding="utf-8", newline="\n") as fh:
            fh.write(content)
    b64 = file_content(gist, "screenshot.b64")
    png = decode_screenshot(b64)
    if png:
        path = out_dir / "screenshot.png"
        path.write_bytes(png)
        return path
    return None


def parse_args(argv: list[str] | None = None) -> argparse.Namespace:
    p = argparse.ArgumentParser(
        description="Fetch a QDisplay Team link gist, print a summary, and save files (including the screenshot)."
    )
    p.add_argument("gist", help="Gist id or https://gist.github.com/... URL")
    p.add_argument(
        "--out",
        metavar="DIR",
        help="Folder to write the session files (default: ./teamlink-session-<id>)",
    )
    return p.parse_args(argv)


def main(argv: list[str] | None = None) -> int:
    for stream in (sys.stdout, sys.stderr):
        try:
            stream.reconfigure(encoding="utf-8", errors="replace")
        except Exception:
            pass
    args = parse_args(argv)
    try:
        gist_id = parse_gist_id(args.gist)
    except ValueError as exc:
        print(f"error: {exc}", file=sys.stderr)
        return 2
    try:
        gist = fetch_gist(gist_id)
    except Exception as exc:
        print(f"error: {_scrub(str(exc))}", file=sys.stderr)
        return 1
    out_dir = Path(args.out).expanduser() if args.out else Path(f"./teamlink-session-{gist_id[:12]}")
    try:
        screenshot = save_files(gist, out_dir)
    except Exception as exc:
        print(f"error: could not save files: {_scrub(str(exc))}", file=sys.stderr)
        return 1
    print_summary(gist, out_dir, screenshot)
    return 0


if __name__ == "__main__":
    sys.exit(main())
