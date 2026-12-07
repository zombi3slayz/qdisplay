#!/usr/bin/env python3
# Copyright 2026 QDisplay contributors
# SPDX-License-Identifier: Apache-2.0
"""End-to-end test of the desktop companion using --mock (no headset needed).

    python3 companion/app/tests/test_companion_mock.py

Standard library only. Set QD_TEST_GIST=1 to also run a real secret-gist
share (needs a logged-in `gh`); the test gist is deleted afterwards.
"""
from __future__ import annotations

import faulthandler
import http.client
import json
import os
import signal
import ssl
import subprocess
import sys
import tempfile
import threading
import time
import unittest
import urllib.error
import urllib.request
from pathlib import Path
from unittest import mock

APP_DIR = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(APP_DIR))
import qdisplay_companion as qc  # noqa: E402

tl = qc.tl
sys.path.insert(0, str(APP_DIR.parent / "teamlink"))
import read_session as rs  # noqa: E402

# Valid (tiny) APKs for the manifest-aware install policy.
sys.path.insert(0, str(APP_DIR.parent / "tests"))
from qdisplay_core.fake import FakePackage
from testutil import build_apk, write_manifest  # noqa: E402

HOME_PKG = "io.github.zombi3slayz.qdisplay"

# Watchdog: if anything ever hangs, print every thread's stack and exit instead of blocking CI.
faulthandler.dump_traceback_later(int(os.environ.get("QD_TEST_WATCHDOG", "420")), exit=True)
HTTP_TIMEOUT = 30


def wait_for(fn, timeout=12.0, step=0.1):
    end = time.time() + timeout
    while time.time() < end:
        val = fn()
        if val:
            return val
        time.sleep(step)
    return None


class Client:
    def __init__(self, base: str, token: str, port: int) -> None:
        self.base, self.token, self.port = base, token, port

    def call(self, method, path, body=None, headers=None, raw=None, token=True):
        h = dict(headers or {})
        if token:
            h["X-QD-Token"] = self.token
        data = raw
        if body is not None:
            data = json.dumps(body).encode()
            h["Content-Type"] = "application/json"
        req = urllib.request.Request(self.base + path, data=data, method=method, headers=h)
        try:
            with urllib.request.urlopen(req, timeout=HTTP_TIMEOUT) as r:
                return r.status, r.headers, r.read()
        except urllib.error.HTTPError as e:
            return e.code, e.headers, e.read()

    def json(self, method, path, body=None, **kw):
        status, _h, data = self.call(method, path, body, **kw)
        return status, json.loads(data.decode())


class GuardTests(unittest.TestCase):
    def test_guard_is_the_shared_core_guard(self):
        from qdisplay_core import guard as core_guard
        self.assertIs(qc.guard, core_guard.guard)
        self.assertIs(qc.Unsafe, core_guard.Unsafe)

    def test_allowed(self):
        for args in (
            ["devices", "-l"], ["install", "-r", "/tmp/a.apk"], ["uninstall", qc.PACKAGE],
            ["shell", "getprop"], ["shell", "dumpsys", "battery"], ["tcpip", "5555"],
            ["connect", "192.168.1.5:5555"], ["pair", "192.168.1.5:37000", "123456"],
            ["shell", "am", "start", "-n", "io.github.zombi3slayz.qdisplay.monitor/.LaunchActivity",
             "-a", "io.github.zombi3slayz.qdisplay.MONITOR",
             "--es", "display.screen_size", "Large", "--es", "display.distance", "1.5 m",
             "--es", "display.curvature", "Flat", "--es", "display.theme", "Dark",
             "--es", "monitor.source", "PC wireless", "--es", "source", "wireless"],
            ["shell", "am", "broadcast", "-p", qc.PACKAGE, "-a", "io.github.zombi3slayz.qdisplay.TEAMLINK_ON"],
            ["exec-out", "screencap", "-p"], qc.logcat_args(False), qc.logcat_args(True),
            qc.pull_args(qc.tl.STATUS_REMOTE, None),
            qc.pull_args(qc.tl.EVENTS_REMOTE, 65536),
            # legacy three-argv form is still accepted
            ["exec-out", "sh", "-c", f"cat -- '{qc.tl.STATUS_REMOTE}' 2>/dev/null || true"],
        ):
            qc.guard(args)

    def test_hostnames_not_caught_by_deny_list(self):
        # review fix: _DENY applies to shell/exec-out only, so these hostnames are fine
        qc.guard(["connect", "root.local:5555"])
        qc.guard(["connect", "flash-pc.lan:5555"])
        qc.guard(["pair", "recovery.example:37000", "123456"])
        self.assertTrue(qc.valid_addr("root.local:5555"))

    def test_address_and_digit_strictness(self):
        for bad in ("192.168.1.5", "192.168.1.5:0", "192.168.1.5:65536", "192.168.1.5:٥٥٥٥", "host:", ":5555",
                    "-x:5555", "ex\u00e4mple.com:5555", "a b:5555", ""):
            self.assertFalse(qc.valid_addr(bad), bad)
        self.assertTrue(qc.valid_addr("192.168.1.5:1"))
        self.assertTrue(qc.valid_addr("192.168.1.5:65535"))
        for args in (["pair", "1.2.3.4:5", "١٢٣٤٥٦"], ["tcpip", "٥٥٥٥"], ["connect", "192.168.1.5"],
                     ["logcat", "-T", "٢٠٠"]):
            with self.assertRaises(qc.Unsafe, msg=str(args)):
                qc.guard(args)

    def test_input_helpers(self):
        self.assertEqual(qc.to_int("12", "x", 0, 0, 100), 12)
        self.assertEqual(qc.to_int(None, "x", 7), 7)
        for bad in ("abc", "-1", "٣", "1.5", True, [], {}, "1" * 30, 10**9):
            with self.assertRaises(qc.ApiError, msg=repr(bad)):
                qc.to_int(bad, "x", 0, 0, 100)
        self.assertIs(qc.to_bool("false", "b"), False)
        self.assertIs(qc.to_bool("False", "b", True), False)
        self.assertIs(qc.to_bool("true", "b"), True)
        self.assertIs(qc.to_bool(None, "b", True), True)
        with self.assertRaises(qc.ApiError):
            qc.to_bool("maybe", "b")
        with self.assertRaises(qc.ApiError):
            qc.to_float("nan", "f", 1.0, 0, 10)
        with self.assertRaises(qc.ApiError):
            qc.to_float("99", "f", 1.0, 0, 10)

    def test_blocked(self):
        for args in (
            ["reboot", "bootloader"], ["reboot"], ["reboot", "recovery"], ["fastboot", "flash"],
            ["shell", "reboot", "bootloader"], ["shell", "settings", "put", "global", "x", "1"],
            ["shell", "su", "-c", "id"], ["shell", "rm", "-rf", "/sdcard"], ["shell", "setprop", "a", "b"],
            ["uninstall", "com.oculus.vrshell"], ["install", "/tmp/a.apk"], ["install", "-r", "/tmp/a.zip"],
            ["sideload", "x.zip"], ["root"], ["remount"], ["shell", "pm", "clear", "com.oculus.vrshell"],
            ["shell", "pm", "uninstall", qc.PACKAGE], ["tcpip", "22"], ["connect", "-x"],
            ["pair", "1.2.3.4:5", "abc"], ["logcat", "-f", "/sdcard/x"], ["exec-out", "cat", "/etc/passwd"],
            [], ["push", "a", "/sdcard/b"], ["pull", "/sdcard/b"], ["shell", "flash"], ["shell", "dd", "if=/dev/zero"],
            ["shell", "am", "start", "-a", "io.github.zombi3slayz.qdisplay.MONITOR"],
            ["shell", "am", "start", "-n", "io.github.zombi3slayz.qdisplay/.MonitorActivity"],
        ):
            with self.assertRaises(qc.Unsafe, msg=str(args)):
                qc.guard(args)


class MockApp(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.tmp = tempfile.TemporaryDirectory()
        cls.home = Path(cls.tmp.name) / "QDisplay"
        cls.apks = Path(cls.tmp.name) / "apks"
        cls.apks.mkdir()
        # Installs are manifest-aware now: real (tiny) APKs plus a releases.json beside them.
        old = build_apk(cls.apks / "qdisplay-old.apk", HOME_PKG, 3, "0.3.0")
        time.sleep(0.05)
        new = build_apk(cls.apks / "qdisplay-new.apk", HOME_PKG, 4, "0.4.0")
        write_manifest(cls.apks / "releases.json", [("home", HOME_PKG, old, 3, "0.3.0"), ("home", HOME_PKG, new, 4, "0.4.0")])
        (cls.apks / "notes.txt").write_text("x")
        cls.app = qc.App(qc.MockBackend(), cls.home, screen_interval=1.0, live_interval=0.4)
        cls.srv = qc.make_server(cls.app, 0)
        cls.port = cls.srv.server_address[1]
        cls.thread = threading.Thread(target=cls.srv.serve_forever, kwargs={"poll_interval": 0.1}, daemon=True)
        cls.thread.start()
        cls.app.start_workers()
        cls.c = Client(f"http://127.0.0.1:{cls.port}", cls.app.token, cls.port)

    @classmethod
    def tearDownClass(cls):
        cls.app.shutdown()
        time.sleep(0.5)
        cls.srv.server_close()
        cls.tmp.cleanup()

    # --- static + security ---
    def test_00_static_and_security(self):
        self.assertEqual(self.srv.server_address[0], "127.0.0.1")
        st, hdr, body = self.c.call("GET", "/", token=False)
        self.assertEqual(st, 200)
        html = body.decode()
        self.assertIn("<title>QDisplay Companion</title>", html)
        self.assertIn(self.app.token, html)
        self.assertNotIn("__QD_TOKEN__", html)
        for panel in ("tab-device", "tab-install", "tab-live", "tab-screen", "tab-teamlink", "tab-session"):
            self.assertIn(panel, html)
        self.assertNotIn("http://cdn", html.lower())
        self.assertNotIn("https://", html.replace("https://github", ""))
        self.assertEqual(self.c.call("GET", "/app.css", token=False)[0], 200)
        self.assertIn(b"data-theme=\"light\"", self.c.call("GET", "/app.css", token=False)[2])
        self.assertEqual(self.c.call("GET", "/app.js", token=False)[0], 200)
        self.assertEqual(self.c.call("GET", "/favicon.ico", token=False)[0], 204)
        self.assertEqual(self.c.call("GET", "/../qdisplay_companion.py", token=False)[0], 404)
        self.assertEqual(self.c.call("GET", "/nope.html", token=False)[0], 404)
        # token required
        self.assertEqual(self.c.call("GET", "/api/state", token=False)[0], 403)
        self.assertEqual(self.c.call("POST", "/api/quit", body={}, token=False)[0], 403)
        self.assertEqual(self.c.call("GET", f"/api/state?t={self.app.token}", token=False)[0], 200)
        # DNS-rebinding style Host header is refused
        conn = http.client.HTTPConnection("127.0.0.1", self.port, timeout=5)
        conn.putrequest("GET", "/", skip_host=True)
        conn.putheader("Host", "evil.example")
        conn.endheaders()
        self.assertEqual(conn.getresponse().status, 403)
        self.assertEqual(self.c.json("GET", "/api/nope")[0], 404)
        self.assertEqual(self.c.json("POST", "/api/_x", {})[0], 404)

    def test_01_device_and_state(self):
        sel = wait_for(lambda: self.c.json("GET", "/api/state")[1].get("selected"))
        self.assertTrue(sel, "mock device should auto-select")
        _, s = self.c.json("GET", "/api/state")
        self.assertTrue(s["mock"])
        self.assertEqual(s["devices"][0]["model"], "Quest 2")
        self.assertTrue(s["devices"][0]["hint"].startswith("…"))
        self.assertNotIn("MOCKQ2DEV0001", json.dumps(s))  # serial never exposed
        self.assertIn("path", s["adb"])
        st, d = self.c.json("GET", "/api/devices")
        self.assertTrue(d["ok"] and len(d["devices"]) == 1)
        st, d = self.c.json("GET", "/api/device")
        self.assertEqual(d["info"]["model"], "Quest 2")
        self.assertIn("level", d["info"]["battery"])
        self.assertTrue(d["info"]["app"]["installed"])
        self.assertEqual(self.c.json("GET", "/api/wifi/ip")[1]["ip"], "192.168.1.50")
        st, r = self.c.json("POST", "/api/select", {"key": "deadbeef"})
        self.assertEqual(st, 404)
        st, r = self.c.json("POST", "/api/select", {"key": s["selected"]})
        self.assertEqual(st, 200)
        self.assertEqual(self.c.json("POST", "/api/adb", {"path": "/custom/adb"})[0], 200)

    def test_02_wifi(self):
        self.assertTrue(self.c.json("POST", "/api/wifi/tcpip", {"port": 5555})[1]["ok"])
        self.assertEqual(self.c.json("POST", "/api/wifi/tcpip", {"port": 22})[0], 400)
        self.assertTrue(self.c.json("POST", "/api/wifi/connect", {"addr": "192.168.1.50"})[1]["ok"])
        self.assertEqual(self.c.json("POST", "/api/wifi/connect", {"addr": "-x; reboot"})[0], 400)
        self.assertTrue(self.c.json("POST", "/api/wifi/disconnect", {"addr": "192.168.1.50:5555"})[1]["ok"])
        self.assertTrue(self.c.json("POST", "/api/wifi/pair", {"addr": "192.168.1.50:37123", "code": "123456"})[1]["ok"])
        self.assertEqual(self.c.json("POST", "/api/wifi/pair", {"addr": "192.168.1.50:37123", "code": "12"})[0], 400)
        calls = self.app.backend.calls
        self.assertIn("tcpip 5555", calls)
        self.assertIn("connect 192.168.1.50:5555", calls)

    def test_03_install_panel(self):
        st, r = self.c.json("GET", f"/api/apks?folder={self.apks}")
        self.assertEqual([a["name"] for a in r["apks"]], ["qdisplay-new.apk", "qdisplay-old.apk"])
        st, r = self.c.json("POST", "/api/install", {"latest_in": str(self.apks)})
        self.assertTrue(r["ok"], r)
        self.assertEqual(r["file"], "qdisplay-new.apk")
        # v3 over v4 is a downgrade: refused unless asked for (then `adb install -r -d`)
        st, r = self.c.json("POST", "/api/install", {"path": str(self.apks / "qdisplay-old.apk")})
        self.assertEqual(st, 422, r)
        st, r = self.c.json("POST", "/api/install", {"path": str(self.apks / "qdisplay-old.apk"), "allow_downgrade": True})
        self.assertTrue(r["ok"], r)
        self.assertEqual((r["action"], r["verification"]), ("downgrade", "manifest"))
        self.assertEqual(self.c.json("POST", "/api/install", {"path": str(self.apks / "notes.txt")})[0], 400)
        (self.apks / "fake.apk").write_bytes(b"not a zip")
        self.assertEqual(self.c.json("POST", "/api/install", {"path": str(self.apks / "fake.apk")})[0], 400)
        (self.apks / "fake.apk").unlink()  # it would otherwise be the "newest" APK below
        uploaded = (self.apks / "qdisplay-new.apk").read_bytes()
        # an upload has no manifest beside it: refused unless the explicit override header is sent
        st, r = self.c.json("POST", "/api/install_upload", raw=uploaded,
                            headers={"X-Filename": "../evil name.apk", "Content-Type": "application/octet-stream"})
        self.assertEqual(st, 422, r)
        st, r = self.c.json("POST", "/api/install_upload", raw=uploaded,
                            headers={"X-Filename": "../evil name.apk", "X-Allow-Unverified": "1",
                                     "Content-Type": "application/octet-stream"})
        self.assertEqual(st, 200, r)
        self.assertEqual(r["verification"], "unverified")
        self.assertTrue((self.home / "uploads" / "evil_name.apk").is_file())
        self.assertTrue(self.c.json("POST", "/api/launch")[1]["ok"])
        # only the home APK is installed in this test: Monitor must not be started
        st, r = self.c.json("POST", "/api/monitor")
        self.assertEqual(st, 200, r)
        self.assertFalse(r["ok"])
        self.assertEqual(r["code"], "monitor_not_installed")
        self.assertTrue(r["install"])
        self.assertIn("not installed", r["message"].lower())
        self.assertTrue(self.c.json("POST", "/api/force_stop")[1]["ok"])
        # destructive actions need confirm
        self.assertEqual(self.c.json("POST", "/api/uninstall", {})[0], 428)
        self.assertEqual(self.c.json("POST", "/api/uninstall", {"confirm": "yes"})[0], 428)
        self.assertEqual(self.c.json("POST", "/api/cleardata", {})[0], 428)
        self.assertTrue(self.app.backend.installed)
        self.assertTrue(self.c.json("POST", "/api/cleardata", {"confirm": "clear data io.github.zombi3slayz.qdisplay"})[1]["ok"])
        self.assertTrue(self.c.json("POST", "/api/uninstall", {"confirm": "uninstall io.github.zombi3slayz.qdisplay"})[1]["ok"])
        self.assertFalse(self.app.backend.installed)
        _, info = self.c.json("GET", "/api/device")
        self.assertFalse(info["info"]["app"]["installed"])
        # reinstall so the later tests have an app
        self.assertTrue(self.c.json("POST", "/api/install", {"latest_in": str(self.apks)})[1]["ok"])
        self.assertTrue(self.app.backend.installed)

    def test_04_live_panel(self):
        def live():
            st, r = self.c.json("GET", "/api/live")
            return r if r.get("status") else None
        r = wait_for(live)
        self.assertTrue(r, "status should arrive")
        s = r["status"]
        for k in ("schema", "ts", "screen", "focused_element", "input", "last_inputs", "errors", "connected_gamepads"):
            self.assertIn(k, s)
        self.assertFalse(r["stale"])
        self.assertTrue(self.c.json("POST", "/api/live/snapshot")[1]["ok"])
        self.assertTrue(self.c.json("POST", "/api/live/toggle", {"enabled": False})[1]["ok"])
        self.assertFalse(self.app.backend.teamlink_on)
        self.assertTrue(self.c.json("POST", "/api/live/toggle", {"enabled": True})[1]["ok"])
        self.assertTrue(self.app.backend.teamlink_on)
        # logcat: filtered by default, then all
        r = wait_for(lambda: (lambda j: j if j["lines"] else None)(self.c.json("GET", "/api/logcat?since=0")[1]))
        self.assertTrue(r)
        text = "\n".join(l for _, l in r["lines"])
        self.assertIn("QDisplay", text)
        self.assertNotIn("ActivityManager", text)
        self.assertTrue(self.c.json("POST", "/api/logcat/mode", {"all": True, "enabled": True})[1]["all"])
        r = wait_for(lambda: (lambda j: j if "ActivityManager" in json.dumps(j["lines"]) else None)(
            self.c.json("GET", "/api/logcat?since=0")[1]))
        self.assertTrue(r, "all-tags mode shows other tags")
        self.assertTrue(self.c.json("POST", "/api/logcat/mode", {"all": False, "enabled": True})[1]["ok"])
        self.assertTrue(self.c.json("POST", "/api/logcat/clear")[1]["ok"])
        # crash injection (mock only)
        self.assertTrue(self.c.json("POST", "/api/mock/crash")[1]["ok"])
        r = wait_for(lambda: (lambda j: j if "mock crash" in (j.get("crash") or "") else None)(self.c.json("GET", "/api/live")[1]))
        self.assertTrue(r)

    def test_05_screen_panel(self):
        st, r = self.c.json("POST", "/api/screen/capture")
        self.assertTrue(r["ok"])
        wait_for(lambda: self.app.shot.get("png"))
        st, hdr, body = self.c.call("GET", "/api/screenshot?fresh=1")
        self.assertEqual(st, 200)
        self.assertEqual(hdr["Content-Type"], "image/png")
        self.assertTrue(body.startswith(b"\x89PNG"))
        st, hdr, body = self.c.call("GET", f"/api/screenshot?t={self.app.token}", token=False)
        self.assertEqual(st, 200)
        st, r = self.c.json("POST", "/api/scrcpy")
        self.assertIn(st, (200, 404))  # 404 when scrcpy is not installed here
        self.assertTrue(self.c.json("POST", "/api/scrcpy", {"stop": True})[1]["ok"])
        _, s = self.c.json("GET", "/api/state")
        self.assertIn("available", s["scrcpy"])

    def test_06_teamlink_panel(self):
        st, r = self.c.json("GET", "/api/teamlink")
        self.assertFalse(r["teamlink"]["running"])
        self.assertEqual(self.c.json("POST", "/api/teamlink/start", {"mode": "bogus"})[0], 409)
        st, r = self.c.json("POST", "/api/teamlink/start", {"mode": "local", "interval": 2, "screens": True})
        self.assertEqual(st, 200, r)
        self.assertEqual(self.c.json("POST", "/api/teamlink/start", {"mode": "local"})[0], 409)
        ok = wait_for(lambda: self.c.json("GET", "/api/teamlink")[1]["teamlink"]["ticks"] >= 2, timeout=20)
        self.assertTrue(ok, "teamlink thread should upload twice")
        st, r = self.c.json("POST", "/api/teamlink/stop", {"wait": 20})
        self.assertFalse(wait_for(lambda: self.c.json("GET", "/api/teamlink")[1]["teamlink"]["running"], timeout=1) or False)
        out = Path(r["teamlink"]["out_dir"])
        self.assertTrue((out / "SUMMARY.md").is_file())
        self.assertIn("End of session", (out / "SUMMARY.md").read_text())
        self.assertEqual(self.c.json("POST", "/api/teamlink/delete", {})[0], 404)
        self.assertEqual(self.c.json("POST", "/api/teamlink/delete", {"gist_id": "abcdef0123456789"})[0], 428)

    @unittest.skipUnless(os.environ.get("QD_TEST_GIST") == "1", "set QD_TEST_GIST=1 for the real-gist share test")
    def test_07_real_gist(self):
        st, r = self.c.json("POST", "/api/teamlink/start", {"mode": "gist", "interval": 2, "screens": True})
        self.assertEqual(st, 200, r)
        url = wait_for(lambda: self.c.json("GET", "/api/teamlink")[1]["teamlink"]["gist_url"], timeout=40)
        self.assertTrue(url and url.startswith("https://gist.github.com/"))
        gid = self.c.json("GET", "/api/teamlink")[1]["teamlink"]["gist_id"]
        wait_for(lambda: self.c.json("GET", "/api/teamlink")[1]["teamlink"]["ticks"] >= 2, timeout=40)
        self.c.json("POST", "/api/teamlink/stop", {"wait": 40})
        st, r = self.c.json("POST", "/api/teamlink/delete", {"gist_id": gid, "confirm": f"delete gist {gid}"})
        self.assertTrue(r["ok"], r)

    def test_08_session_endpoints(self):
        st, r = self.c.json("GET", "/api/sessions")
        self.assertIn(self.app.session.name, r["sessions"])
        st, hdr, body = self.c.call("GET", "/api/session")
        self.assertIn("# QDisplay companion session", body.decode())
        for name in ("status.jsonl", "status.json", "logcat.txt", "events.log", "crash.txt", "session.md", "session.json"):
            st, hdr, body = self.c.call("GET", f"/api/file?name={name}&tail=20")
            self.assertEqual(st, 200, name)
        self.assertEqual(self.c.json("GET", "/api/file?name=../../etc/passwd")[0], 400)

    def _raw(self, method, path, headers=None, body=None):
        conn = http.client.HTTPConnection("127.0.0.1", self.port, timeout=10)
        conn.putrequest(method, path)
        for k, v in (headers or {}).items():
            conn.putheader(k, v)
        conn.endheaders(body)
        r = conn.getresponse()
        data = r.read()
        conn.close()
        return r.status, r, data

    def test_09_bad_input_is_400_not_500(self):
        tok = {"X-QD-Token": self.app.token}
        # non-ASCII token must be a clean 403, not a TypeError / 500
        st, _, _ = self._raw("GET", "/api/state", {"X-QD-Token": "t\u00e9st"})
        self.assertEqual(st, 403)
        self.assertEqual(self._raw("GET", "/api/state", {"X-QD-Token": ""})[0], 403)
        for path in ("/api/logcat?since=abc", "/api/logcat?since=-5", "/api/logcat?since=%D9%A3",
                     "/api/file?name=events.log&tail=zz", "/api/file?name=events.log&tail=0",
                     "/api/file?name=events.log&tail=99999999"):
            self.assertEqual(self.c.json("GET", path)[0], 400, path)
        self.assertEqual(self.c.json("POST", "/api/wifi/tcpip", {"port": "x"})[0], 400)
        self.assertEqual(self.c.json("POST", "/api/wifi/tcpip", {"port": [1]})[0], 400)
        self.assertEqual(self.c.json("POST", "/api/teamlink/stop", {"wait": -1})[0], 400)
        self.assertEqual(self.c.json("POST", "/api/teamlink/stop", {"wait": "nan"})[0], 400)
        self.assertEqual(self.c.json("POST", "/api/teamlink/start", {"mode": "local", "interval": "fast"})[0], 400)
        self.assertEqual(self.c.json("POST", "/api/teamlink/start", {"mode": "local", "screens": "maybe"})[0], 400)
        # Content-Length: negative / junk, non-UTF-8 body, non-object body, NUL in a path
        for cl in ("-5", "abc", "99999999999"):
            st, _, _ = self._raw("POST", "/api/launch", {**tok, "Content-Length": cl})
            self.assertEqual(st, 400, cl)
        st, _, data = self._raw("POST", "/api/launch", {**tok, "Content-Length": "3"}, b"\xff\xfe\xfd")
        self.assertEqual(st, 400)
        self.assertEqual(self.c.json("POST", "/api/launch", raw=b"[1,2]", headers={"Content-Type": "application/json"})[0], 400)
        self.assertEqual(self.c.json("POST", "/api/install", {"path": "/tmp/a\u0000b.apk"})[0], 400)
        # chunked bodies are refused clearly
        st, _, data = self._raw("POST", "/api/launch", {**tok, "Transfer-Encoding": "chunked"}, b"0\r\n\r\n")
        self.assertEqual(st, 411)
        self.assertIn(b"chunked", data)

    def test_10_strict_booleans(self):
        self.assertEqual(self.c.json("POST", "/api/live/toggle", {"enabled": "false"})[1]["enabled"], False)
        self.assertFalse(self.app.live_enabled)
        self.assertEqual(self.c.json("POST", "/api/live/toggle", {"enabled": "true"})[1]["enabled"], True)
        self.assertEqual(self.c.json("POST", "/api/live/toggle", {"enabled": "maybe"})[0], 400)
        self.assertFalse(self.c.json("POST", "/api/logcat/mode", {"all": "false", "enabled": True})[1]["all"])
        self.assertEqual(self.c.json("POST", "/api/logcat/mode", {"all": "perhaps"})[0], 400)
        # "stop": "false" must NOT stop/launch-path-confuse scrcpy
        st, r = self.c.json("POST", "/api/scrcpy", {"stop": "false"})
        self.assertIn(st, (200, 404))

    def test_11_folder_errors_and_sessions_list(self):
        if hasattr(os, "geteuid") and os.geteuid() != 0:
            locked = Path(self.tmp.name) / "locked"
            locked.mkdir()
            locked.chmod(0)
            try:
                self.assertEqual(self.c.json("GET", f"/api/apks?folder={locked}")[0], 400)
            finally:
                locked.chmod(0o700)
        self.assertEqual(self.c.json("GET", "/api/apks?folder=/definitely/not/here")[1]["apks"], [])
        names = self.c.json("GET", "/api/sessions")[1]["sessions"]
        self.assertNotIn("latest", names)
        self.assertNotIn("latest.txt", names)
        self.assertIn(self.app.session.name, names)

    def test_12_headers(self):
        for path, tok in (("/", False), ("/app.js", False), ("/api/state", True), ("/nope", False)):
            st, hdr, _ = self.c.call("GET", path, token=tok)
            self.assertEqual(hdr["X-Frame-Options"], "DENY", path)
            csp = hdr["Content-Security-Policy"]
            self.assertIn("default-src 'none'", csp)
            self.assertIn("frame-ancestors 'none'", csp)
            self.assertNotIn("unsafe-inline", csp)
            self.assertEqual(hdr["Cache-Control"], "no-store")
        html = self.c.call("GET", "/", token=False)[2].decode()
        self.assertNotIn(" style=", html)  # compatible with style-src 'self'
        self.assertEqual(qc.Handler.timeout, 30)

    def test_13_upload_validation(self):
        updir = self.home / "uploads"
        before = set(p.name for p in updir.glob("*")) if updir.exists() else set()
        # not a zip: rejected before anything is written
        st, r = self.c.json("POST", "/api/install_upload", raw=b"MZ not an apk at all",
                            headers={"X-Filename": "bad.apk", "Content-Type": "application/octet-stream"})
        self.assertEqual(st, 400, r)
        self.assertFalse((updir / "bad.apk").exists())
        self.assertFalse((updir / "bad.apk.part").exists())
        self.assertEqual(self.c.json("POST", "/api/install_upload", raw=b"PKxx",
                                     headers={"X-Filename": "x.txt"})[0], 400)
        self.assertEqual(self.c.json("POST", "/api/install_upload", raw=b"",
                                     headers={"X-Filename": "x.apk"})[0], 400)
        st, _, data = self._raw("POST", "/api/install_upload",
                                {"X-QD-Token": self.app.token, "X-Filename": "c.apk", "Transfer-Encoding": "chunked"},
                                b"4\r\nPKxx\r\n0\r\n\r\n")
        self.assertEqual(st, 411)
        self.assertIn(b"chunked", data)
        # the uploads folder is capped
        for i in range(12):
            apk = build_apk(Path(self.tmp.name) / "up" / f"u{i:02d}.apk", HOME_PKG, 4, "0.4.0", extra=bytes([i]) * 10)
            st, r = self.c.json("POST", "/api/install_upload", raw=apk.read_bytes(),
                                headers={"X-Filename": f"u{i:02d}.apk", "X-Allow-Unverified": "1"})
            self.assertEqual(st, 200, r)
            os.utime(updir / f"u{i:02d}.apk", (time.time() + i, time.time() + i))
        self.assertLessEqual(len(list(updir.glob("*.apk"))), 8)
        self.assertEqual(list(updir.glob("*.part")), [])
        self.assertTrue((updir / "u11.apk").exists())

    def test_14_mock_runs_the_guard(self):
        be = self.app.backend
        for fn in (lambda: be.install("s", "/tmp/not-an-apk.zip"),
                   lambda: be.connect("-x"), lambda: be.tcpip("s", 22),
                   lambda: be.pull("s", "/etc/passwd")):
            with self.assertRaises(qc.Unsafe):
                fn()
        self.assertEqual(self.c.json("POST", "/api/install", {"path": str(self.apks / "qdisplay-new.apk")})[0], 200)

    @unittest.skipIf(os.name == "nt", "uses a shell-script fake adb")
    def test_15_adb_path_is_validated(self):
        fake = Path(self.tmp.name) / "notadb"
        fake.write_text("#!/bin/sh\necho hello\n")
        fake.chmod(0o755)
        good = Path(self.tmp.name) / "adb"
        good.write_text("#!/bin/sh\necho 'Android Debug Bridge version 1.0.41'\nexit 0\n")
        good.chmod(0o755)
        app = qc.App(qc.RealBackend(None), Path(self.tmp.name) / "h2")
        try:
            with self.assertRaises(qc.ApiError):
                app.post_adb({"path": str(fake)})
            self.assertIsNone(app.backend.adb_path)
            with self.assertRaises(qc.ApiError):
                app.post_adb({"path": str(Path(self.tmp.name) / "missing")})
            app.stop.set()  # keep workers out of this throwaway app
            self.assertTrue(app.post_adb({"path": str(good)})["ok"])
            self.assertEqual(app.backend.adb_path, str(good))
        finally:
            app.session.close()

    def test_16_static_whitelist(self):
        for bad in ("/..\\app.js", "/C:\\Windows\\x.js", "/%5C..%5Capp.js", "/\\\\srv\\share\\x.js", "/../app.js",
                    "/web/app.js", "/app.js/", "/.hidden.js", "/qdisplay_companion.py", "/app.js%00.css", "/a%20b.js",
                    "/C:app.js", "/index.html?x=/../.."):
            st = self.c.call("GET", bad, token=False)[0]
            if bad.startswith("/index.html?"):
                self.assertEqual(st, 200)
            else:
                self.assertEqual(st, 404, bad)
        self.assertEqual(self.c.call("GET", "/app.js", token=False)[0], 200)
        self.assertEqual(self.c.call("GET", "/index.html", token=False)[0], 200)
        # the same check, without the HTTP layer
        for good in ("index.html", "app.css", "app.js", "x_y-1.svg"):
            self.assertTrue(qc.STATIC_NAME.fullmatch(good), good)
        for bad in ("a\\b.js", "C:x.js", "..", "a/b.js", "a.py", "a.js "):
            self.assertFalse(qc.STATIC_NAME.fullmatch(bad), bad)

    @unittest.skipIf(os.name == "nt", "POSIX permissions")
    def test_17_private_folders_and_lf(self):
        for d in (self.home, self.home / "sessions", self.app.session.dir, self.app.session.dir / "screenshots",
                  self.home / "uploads"):
            self.assertEqual(d.stat().st_mode & 0o777, 0o700, str(d))
        for name in ("logcat.txt", "events.log", "status.jsonl", "crash.txt"):
            self.assertNotIn(b"\r", (self.app.session.dir / name).read_bytes(), name)
        self.assertNotIn(b"\r", (self.home / "sessions" / "latest.txt").read_bytes())

    def test_18_paths_and_names(self):
        quoted = f'"{self.apks / "qdisplay-new.apk"}"'  # Explorer "Copy as path"
        self.assertEqual(self.c.json("POST", "/api/install", {"path": quoted})[0], 200)
        self.assertEqual(self.c.json("GET", "/api/apks?folder=" + urllib.request.quote(f'"{self.apks}"'))[1]["exists"], True)
        for dev in ("NUL.apk", "con.apk", "COM1.apk", "lpt9.apk"):
            st, r = self.c.json("POST", "/api/install_upload", raw=(self.apks / "qdisplay-new.apk").read_bytes(),
                                headers={"X-Filename": dev, "X-Allow-Unverified": "1"})
            self.assertEqual(st, 200, r)
            self.assertEqual(r["file"], "upload-" + dev)
            self.assertTrue((self.home / "uploads" / ("upload-" + dev)).is_file())

    def test_99_files_after_shutdown(self):
        # runs last (alphabetical): quit through the API, then verify the folder
        st, r = self.c.json("POST", "/api/quit")
        self.assertTrue(r["ok"])
        wait_for(lambda: self.app.stop.is_set())
        time.sleep(1.0)
        d = self.app.session.dir
        self.assertEqual(d.parent, self.home / "sessions")
        for name in ("status.jsonl", "logcat.txt", "events.log", "crash.txt", "session.md", "status.json"):
            self.assertTrue((d / name).is_file(), name)
        rows = [json.loads(l) for l in (d / "status.jsonl").read_text().splitlines() if l.strip()]
        self.assertGreater(len(rows), 2)
        self.assertTrue(all("host_ts" in r for r in rows))
        self.assertTrue(any(r["status"] and r["status"]["schema"] == 1 for r in rows))
        log = (d / "logcat.txt").read_text()
        self.assertIn("QDisplay", log)
        self.assertIn("ActivityManager", log)  # the all-tags window is recorded too
        ev = (d / "events.log").read_text()
        for needle in ("[companion]", "[headset]", "Sent TEAMLINK_ON", "CRASH reported", "adb install -r", "adb uninstall",
                       "Team link share started", "Sent TEAMLINK_OFF", "session ended"):
            self.assertIn(needle, ev, needle)
        self.assertIn("mock crash", (d / "crash.txt").read_text())
        png = (d / "screenshots" / "latest.png").read_bytes()
        self.assertTrue(png.startswith(b"\x89PNG"))
        md = (d / "session.md").read_text()
        for needle in ("# QDisplay companion session", "## Device", "## Live app state", "## Last inputs",
                       "## Errors", "## Crash", "(session ended)", "MOCK"):
            self.assertIn(needle, md, needle)
        self.assertNotIn("MOCKQ2DEV0001", md + ev + log)
        sessions = self.home / "sessions"
        self.assertEqual((sessions / "latest.txt").read_text().strip(), d.name)
        if os.name != "nt":
            self.assertTrue((sessions / "latest").is_symlink())
            self.assertEqual((sessions / "latest").resolve(), d.resolve())
            self.assertEqual(os.readlink(sessions / "latest"), d.name)
        # --summary prints it
        out = subprocess.run([sys.executable, str(APP_DIR / "qdisplay_companion.py"), "--summary", "--home", str(self.home)],
                             capture_output=True, text=True, timeout=30)
        self.assertEqual(out.returncode, 0, out.stderr)
        self.assertIn("# QDisplay companion session", out.stdout)


class CoreApi(unittest.TestCase):
    """The shared core behind the dashboard: install policy, archive/rollback, settings, recovery, logs."""

    @classmethod
    def setUpClass(cls):
        cls.tmp = tempfile.TemporaryDirectory()
        cls.root = Path(cls.tmp.name)
        cls.home = cls.root / "QDisplay"
        cls.apks = cls.root / "apks"
        cls.v3 = build_apk(cls.apks / "home-3.apk", HOME_PKG, 3, "0.3.0")
        cls.v4 = build_apk(cls.apks / "home-4.apk", HOME_PKG, 4, "0.4.0")
        cls.manifest = write_manifest(cls.apks / "releases.json",
                                      [("home", HOME_PKG, cls.v3, 3, "0.3.0"), ("home", HOME_PKG, cls.v4, 4, "0.4.0")])
        cls.app = qc.App(qc.MockBackend(), cls.home, screen_interval=60, live_interval=60, no_screens=True)
        cls.app.refresh_devices()
        cls.srv = qc.make_server(cls.app, 0)
        cls.thread = threading.Thread(target=cls.srv.serve_forever, kwargs={"poll_interval": 0.1}, daemon=True)
        cls.thread.start()
        cls.c = Client(f"http://127.0.0.1:{cls.srv.server_address[1]}", cls.app.token, cls.srv.server_address[1])

    @classmethod
    def tearDownClass(cls):
        cls.app.shutdown()
        time.sleep(0.2)
        cls.srv.server_close()
        cls.tmp.cleanup()

    def post(self, path, body=None, **kw):
        return self.c.json("POST", path, body or {}, **kw)

    def test_01_install_refuses_without_manifest_and_override_is_explicit(self):
        loose = build_apk(self.root / "loose" / "x.apk", HOME_PKG, 5, "0.5.0")  # no releases.json beside it
        st, r = self.post("/api/install", {"path": str(loose)})
        self.assertEqual(st, 422, r)
        self.assertIn("manifest", r["error"].lower())
        self.assertEqual(self.post("/api/install", {"path": str(loose), "allow_unverified": "false"})[0], 422)
        st, r = self.post("/api/install", {"path": str(loose), "allow_unverified": True})
        self.assertEqual((st, r["verification"]), (200, "unverified"), r)
        self.assertIn("WITHOUT", r["notes"])

    def test_02_manifest_sha_and_package_checks(self):
        # a file that does not match the manifest entry of the same name is refused, override or not
        tampered = build_apk(self.apks / "t" / "home-4.apk", HOME_PKG, 4, "0.4.0", extra=b"tampered")
        write_manifest(tampered.parent / "releases.json", [("home", HOME_PKG, self.v4, 4, "0.4.0")])
        for body in ({"path": str(tampered)}, {"path": str(tampered), "allow_unverified": True}):
            st, r = self.post("/api/install", body)
            self.assertEqual(st, 422, r)
            self.assertIn("SHA-256", r["error"])
        evil = build_apk(self.root / "evil" / "evil.apk", "com.example.evil", 1, "1")
        st, r = self.post("/api/install", {"path": str(evil), "allow_unverified": True})
        self.assertEqual(st, 422, r)
        self.assertIn("not one of our apps", r["error"])

    def test_03_update_archive_and_rollback(self):
        st, r = self.post("/api/update", {"manifest": str(self.manifest), "app": "home", "version_code": 3,
                                          "allow_downgrade": True})
        self.assertEqual((st, r["verification"], r["versionCode"]), (200, "manifest", 3), r)
        st, r = self.post("/api/update", {"manifest": str(self.manifest), "app": "home"})  # latest
        self.assertEqual((st, r["action"], r["versionCode"]), (200, "update", 4), r)
        apps = self.c.json("GET", "/api/apps")[1]
        self.assertTrue({a["versionCode"] for a in apps["archive"]} >= {3, 4})
        home = next(p for p in apps["packages"] if p["app"] == "home")
        self.assertEqual((home["installed"], home["versionCode"]), (True, 4))
        self.assertIn("mismatch", apps["signing"])
        # rollback is a downgrade: needs a confirm
        self.assertEqual(self.post("/api/rollback", {"app": "home"})[0], 428)
        st, r = self.post("/api/rollback", {"app": "home", "confirm": f"rollback {HOME_PKG}"})
        self.assertEqual((st, r["action"], r["verification"], r["versionCode"]), (200, "downgrade", "archive", 3), r)
        self.assertEqual(self.post("/api/update", {"app": "home"})[0], 422)  # no default manifest at ~/QDisplay/releases.json
        self.assertTrue((self.home / "apk-archive" / HOME_PKG).is_dir())

    def test_04_settings_backup_never_keeps_secrets_and_restore_needs_the_headset(self):
        st, r = self.post("/api/settings/backup", {})
        self.assertEqual(st, 200, r)
        saved = Path(r["file"])
        self.assertEqual(saved.parent, self.home / "settings-backups")
        text = saved.read_text()
        self.assertIn("display.theme", text)
        self.assertNotIn("mock-secret-must-never-be-saved", text)
        self.assertNotIn("pairing", text)
        self.assertGreaterEqual(r["stripped_secret_keys"], 1)
        listing = self.c.json("GET", "/api/settings/backups")[1]
        self.assertIn(saved.name, [f["name"] for f in listing["files"]])
        # a file with a secret in it is cleaned before it is staged on the headset
        mine = self.root / "mine.json"
        mine.write_text(json.dumps({"_format": core_format(), "display.theme": "Light", "api_key": "xyz-secret"}))
        st, r = self.post("/api/settings/restore", {"file": str(mine)})
        self.assertEqual(st, 200, r)
        self.assertTrue(r["confirm_on_headset"])
        self.assertIn("confirm", r["message"].lower())
        staged = self.app.backend._dev.files["/sdcard/Android/data/io.github.zombi3slayz.qdisplay/files/import/settings.json"]
        self.assertNotIn(b"xyz-secret", staged)
        self.assertIn(b"Light", staged)
        self.assertEqual(self.post("/api/settings/restore", {"file": str(self.root / "missing.json")})[0], 400)
        self.assertEqual(self.post("/api/settings/backup", {"package": "com.oculus.vrshell"})[0], 400)
        self.assertFalse((self.home / "tmp").exists())

    def test_05_logs_pull_goes_under_the_data_dir(self):
        st, r = self.post("/api/logs/pull", {})
        self.assertEqual(st, 200, r)
        self.assertEqual(Path(r["folder"]).parent, self.home / "device-logs")
        self.assertIn("logcat-filtered.txt", r["files"])

    def test_06_adb_reverse_is_idempotent_and_wifi_disconnect_defaults_to_5555(self):
        self.assertTrue(self.post("/api/stream/reverse", {})[1]["added"])
        self.assertFalse(self.post("/api/stream/reverse", {})[1]["added"])
        self.assertEqual(self.app.backend._dev.reverse, {"tcp:47800": "tcp:47800"})
        self.assertTrue(self.post("/api/stream/reverse", {"remove": True})[1]["ok"])
        self.assertEqual(self.app.backend._dev.reverse, {})
        st, r = self.post("/api/wifi/disconnect", {"addr": "192.168.1.50"})  # bare IP -> :5555
        self.assertEqual(st, 200, r)
        self.assertIn("disconnect 192.168.1.50:5555", self.app.backend.calls)
        self.assertEqual(self.post("/api/wifi/disconnect", {"addr": "bad addr"})[0], 400)
        self.assertEqual(self.c.json("GET", "/api/stream")[1]["tcp_port"], 47800)

    def test_07_other_apps_uninstall_needs_its_own_confirm(self):
        mon = "io.github.zombi3slayz.qdisplay.monitor"
        self.assertEqual(self.post("/api/uninstall", {"app": "monitor"})[0], 428)
        self.assertEqual(self.post("/api/uninstall", {"app": "monitor", "confirm": f"uninstall {HOME_PKG}"})[0], 428)
        self.assertEqual(self.post("/api/uninstall", {"app": "monitor", "confirm": f"uninstall {mon}"})[0], 200)
        self.assertEqual(self.post("/api/uninstall", {"package": "com.oculus.vrshell", "confirm": "x"})[0], 400)

    def test_08_recovery_needs_the_phrase_and_stays_conservative(self):
        self.assertEqual(self.post("/api/recover", {})[0], 428)
        self.assertEqual(self.post("/api/recover", {"confirm": "recover"})[0], 428)
        self.assertTrue(self.app.backend.installed)
        st, r = self.post("/api/recover", {"confirm": "RECOVER"})
        self.assertEqual(st, 200, r)
        self.assertTrue(r["ok"], r)
        self.assertFalse(self.app.backend.installed)
        titles = " | ".join(s["title"] for s in r["steps"])
        self.assertIn("uninstall", titles)
        self.assertNotIn("set-home", titles)
        # nothing outside our packages was touched, and the fake only ever saw guarded commands
        for _serial, args in self.app.backend.fake.calls:
            if args[:1] == ("uninstall",):
                self.assertIn(args[1], (HOME_PKG, HOME_PKG + ".qui", HOME_PKG + ".monitor"))
            qc.guard(list(args))

    def test_09_data_dirs_follow_the_sessions_convention(self):
        self.assertTrue((self.home / "sessions").is_dir())
        self.assertTrue((self.home / "apk-archive").is_dir())
        self.assertTrue((self.home / "settings-backups").is_dir())
        self.assertTrue((self.home / "device-logs").is_dir())
        self.assertTrue((self.home / "operations.log").is_file())
        self.assertFalse((self.home / "companion").exists())
        st = self.c.json("GET", "/api/state")[1]
        self.assertFalse(st["allow_protected"])
        self.assertEqual(st["devices"][0]["kind"], "quest2")
        self.assertFalse(st["devices"][0]["protected"])


def core_format() -> str:
    from qdisplay_core.constants import SETTINGS_FORMAT
    return SETTINGS_FORMAT


class MonitorLaunchApi(unittest.TestCase):
    """POST /api/monitor: explicit LaunchActivity when installed, else install hook."""

    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.home = Path(self.tmp.name) / "QDisplay"
        self.app = qc.App(qc.MockBackend(), self.home, screen_interval=60, live_interval=60, no_screens=True)
        self.addCleanup(self.app.session.close)
        self.app.refresh_devices()
        self.srv = qc.make_server(self.app, 0)
        self.thread = threading.Thread(target=self.srv.serve_forever, kwargs={"poll_interval": 0.1}, daemon=True)
        self.thread.start()
        self.addCleanup(self.srv.shutdown)
        self.addCleanup(self.srv.server_close)
        self.c = Client(f"http://127.0.0.1:{self.srv.server_address[1]}", self.app.token, self.srv.server_address[1])

    def test_not_installed_returns_install_hook_and_does_not_start_the_placeholder(self):
        st, r = self.c.json("POST", "/api/monitor")
        self.assertEqual(st, 200, r)
        self.assertEqual((r["ok"], r["code"], r["app"], r["install"]),
                         (False, "monitor_not_installed", "monitor", True), r)
        self.assertIn("io.github.zombi3slayz.qdisplay.monitor", r["package"])
        self.assertFalse(self.app.backend._dev.last_am_start)
        self.assertNotIn("MonitorActivity", r.get("message", "") + r.get("error", ""))

    def test_installed_starts_launch_activity_with_display_extras(self):
        mon = HOME_PKG + ".monitor"
        self.app.backend._dev.packages[mon] = FakePackage(1, "0.1.0")
        st, r = self.c.json("POST", "/api/monitor")
        self.assertEqual(st, 200, r)
        self.assertTrue(r["ok"], r)
        self.assertEqual(r["component"], mon + "/.LaunchActivity")
        self.assertEqual(r["extras"]["source"], "wireless")
        self.assertEqual(r["extras"]["display.screen_size"], "Large")
        argv = self.app.backend._dev.last_am_start
        self.assertIn((mon + "/.LaunchActivity"), argv)
        self.assertNotIn("MonitorActivity", " ".join(argv))
        self.assertEqual(self.app.backend.screen, "monitor")
        self.assertIn("monitor", self.app.backend.calls)

    def test_install_hook_uses_the_manifest_aware_monitor_update(self):
        apks = Path(self.tmp.name) / "apks"
        mon_apk = build_apk(apks / "monitor.apk", HOME_PKG + ".monitor", 2, "0.2.0")
        manifest = write_manifest(apks / "releases.json",
                                  [("monitor", HOME_PKG + ".monitor", mon_apk, 2, "0.2.0")])
        st, r = self.c.json("POST", "/api/monitor")
        self.assertEqual(r["code"], "monitor_not_installed")
        st, r = self.c.json("POST", "/api/update", {"app": "monitor", "manifest": str(manifest)})
        self.assertEqual((st, r.get("verification"), r.get("package")), (200, "manifest", HOME_PKG + ".monitor"), r)
        st, r = self.c.json("POST", "/api/monitor")
        self.assertTrue(r["ok"], r)
        self.assertEqual(r["component"], HOME_PKG + ".monitor/.LaunchActivity")


class UiWiring(unittest.TestCase):

    def test_every_element_the_script_uses_exists(self):
        import re
        js = (APP_DIR / "web" / "app.js").read_text()
        html = (APP_DIR / "web" / "index.html").read_text()
        refs = set(re.findall(r'\$\("([A-Za-z0-9_-]+)"\)', js))
        ids = set(re.findall(r'id="([A-Za-z0-9_-]+)"', html))
        self.assertEqual(sorted(refs - ids), [])
        for tab in re.findall(r'data-tab="([a-z]+)"', html):
            self.assertIn(f'id="tab-{tab}"', html)
        for needle in ("opt-unver", "opt-down", "rc-phrase", "tab-maint", "protected-note"):
            self.assertIn(needle, html)
        self.assertNotIn("PySide", html + js)
        self.assertFalse((APP_DIR / "gui.py").exists())


class ProtectedHeadset(unittest.TestCase):
    """A Quest 3 / 3S is protected: changes are refused unless --allow-protected."""

    def make(self, allow):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        app = qc.App(qc.MockBackend(kind="quest3"), Path(tmp.name) / "QDisplay", no_screens=True,
                     allow_protected=allow)
        self.addCleanup(app.session.close)
        app.refresh_devices()
        return app, Path(tmp.name)

    def test_changes_refused_by_default(self):
        app, root = self.make(False)
        d = app.public_devices()[0]
        self.assertEqual((d["kind"], d["protected"]), ("quest3", True))
        apk = build_apk(root / "a" / "home.apk", HOME_PKG, 9, "0.9.0")
        write_manifest(apk.parent / "releases.json", [("home", HOME_PKG, apk, 9, "0.9.0")])
        for fn in (lambda: app.post_install({"path": str(apk)}),
                   lambda: app.post_uninstall({"confirm": f"uninstall {HOME_PKG}"}),
                   lambda: app.post_cleardata({"confirm": f"clear data {HOME_PKG}"}),
                   lambda: app.post_recover({"confirm": "RECOVER"}),
                   lambda: app.post_update({"app": "home"}),
                   lambda: app.post_rollback({"confirm": f"rollback {HOME_PKG}"}),
                   lambda: app.post_settings_restore({"file": str(apk)}),
                   app.backend.launch if False else (lambda: app.post_launch({})),
                   lambda: app.post_force_stop({})):
            with self.assertRaises(qc.ApiError) as cm:
                fn()
            self.assertEqual(cm.exception.status, 403)
            self.assertIn("--allow-protected", str(cm.exception))
        self.assertTrue(app.backend.installed)  # untouched
        self.assertTrue(app.post_settings_backup({})["ok"])  # reading / backing up is fine

    def test_allow_protected_flag_lifts_the_refusal(self):
        app, root = self.make(True)
        apk = build_apk(root / "a" / "home.apk", HOME_PKG, 9, "0.9.0")
        write_manifest(apk.parent / "releases.json", [("home", HOME_PKG, apk, 9, "0.9.0")])
        self.assertTrue(app.post_install({"path": str(apk)})["ok"])
        self.assertEqual(qc.parse_args(["--allow-protected", "--mock"]).allow_protected, True)
        self.assertEqual(qc.parse_args(["--mock"]).allow_protected, False)


class PlatformFixes(unittest.TestCase):
    """Windows / macOS review items that can be checked on any OS."""

    def test_adb_lookup_order_and_env(self):
        with tempfile.TemporaryDirectory() as tmp:
            good = Path(tmp) / "good-adb"
            good.write_text("#!/bin/sh\n")
            other = Path(tmp) / "other-adb"
            other.write_text("#!/bin/sh\n")
            with mock.patch.dict(os.environ, {"QDISPLAY_ADB": str(good)}):
                self.assertEqual(tl.find_adb(), str(good))            # env var
                self.assertEqual(tl.find_adb(str(other)), str(other))  # --adb beats the env var
                self.assertEqual(tl.find_adb(tmp), None)               # a dir without adb inside: error
            with mock.patch.dict(os.environ, {"QDISPLAY_ADB": str(Path(tmp) / "nope")}), \
                    mock.patch.object(tl.shutil, "which", return_value="/usr/bin/adb"):
                self.assertEqual(tl.find_adb(), "/usr/bin/adb")        # bad env falls through to PATH

    def _find_scenarios(self):
        """(platform, environment, existing files, adb on PATH) -> expected source, for teamlink and core."""
        home = "/home/u"
        side = Path(home) / ".local/share/SideQuest/resources/app.asar.unpacked/build/platform-tools/adb"
        sdk = Path(home) / "Android/Sdk/platform-tools/adb"
        pth = Path("/usr/bin/adb")
        env = {"HOME": home, "ANDROID_HOME": home + "/Android/Sdk"}
        return [
            ("linux", env, {side, pth, sdk}, str(pth), "sidequest", side),
            ("linux", env, {pth, sdk}, str(pth), "path", pth),
            ("linux", env, {sdk}, None, "sdk", sdk),
            ("linux", env, set(), None, None, None),
        ]

    def test_find_adb_order_sidequest_before_path_before_sdk(self):
        for plat, env, files, on_path, source, expect in self._find_scenarios():
            with mock.patch.dict(os.environ, env, clear=True), mock.patch.object(tl, "_platform", return_value=plat), \
                    mock.patch.object(tl, "which", return_value=on_path), \
                    mock.patch.object(Path, "is_file", lambda p: p in files), \
                    mock.patch.object(Path, "home", return_value=Path(env["HOME"])):
                got = tl.find_adb()
            self.assertEqual(got, str(expect) if expect else None, (plat, files, on_path))

    def test_find_adb_matches_the_shared_core(self):
        from qdisplay_core.adb.find import find_adb as core_find
        for plat, env, files, on_path, source, expect in self._find_scenarios():
            with mock.patch.dict(os.environ, env, clear=True), mock.patch.object(tl, "_platform", return_value=plat), \
                    mock.patch.object(tl, "which", return_value=on_path), \
                    mock.patch.object(Path, "is_file", lambda p: p in files), \
                    mock.patch.object(Path, "home", return_value=Path(env["HOME"])):
                theirs = tl.find_adb()
            loc = core_find(None, environ=env, plat=plat, is_file=lambda p: p in files, path_adb=on_path)
            self.assertEqual(str(loc.path) if loc else None, theirs, (plat, files, on_path))
            self.assertEqual(loc.source if loc else None, source)
        # overrides win in both, in the same order: --adb, then $QDISPLAY_ADB, then SideQuest
        with tempfile.TemporaryDirectory() as tmp:
            a, b = Path(tmp) / "a-adb", Path(tmp) / "b-adb"
            a.write_text("#!/bin/sh\n")
            b.write_text("#!/bin/sh\n")
            with mock.patch.dict(os.environ, {"QDISPLAY_ADB": str(b)}):
                self.assertEqual(tl.find_adb(str(a)), str(a))
                self.assertEqual(core_find(str(a)).path, a)
                self.assertEqual(tl.find_adb(), str(b))
                self.assertEqual(core_find(None).path, b)

    def test_write_local_is_atomic_and_retries_a_locked_file(self):
        with tempfile.TemporaryDirectory() as tmp:
            target = Path(tmp) / "SUMMARY.md"
            target.write_text("old\n")
            real_replace, calls = os.replace, {"n": 0}

            def locked_twice(src, dst):
                calls["n"] += 1
                if calls["n"] <= 2:  # Windows: a viewer holds the file open
                    raise PermissionError("[WinError 32] file in use")
                return real_replace(src, dst)

            with mock.patch.object(tl.os, "replace", locked_twice), mock.patch.object(tl.time, "sleep"):
                tl.atomic_write_bytes(target, b"new\n")
            self.assertEqual(calls["n"], 3)
            self.assertEqual(target.read_text(), "new\n")
            self.assertEqual(list(Path(tmp).glob("*.tmp")), [])

            # permanently locked: the old content survives intact, no temp file is left, and it is an OSError
            with mock.patch.object(tl.os, "replace", side_effect=PermissionError("locked")), \
                    mock.patch.object(tl.time, "sleep"):
                with self.assertRaises(PermissionError):
                    tl.atomic_write_bytes(target, b"newer\n")
            self.assertEqual(target.read_text(), "new\n")
            self.assertEqual(list(Path(tmp).glob("*.tmp")), [])

    def test_write_local_never_exposes_a_half_written_file(self):
        with tempfile.TemporaryDirectory() as tmp:
            out = Path(tmp) / "o"
            seen = []
            real_replace = os.replace

            def spy(src, dst):
                seen.append((Path(src).name, Path(dst).name, Path(src).read_bytes()))
                return real_replace(src, dst)

            snap = {"events": "e\n", "status": {"screen": "home"}, "status_error": None, "crash": "",
                    "png": b"\x89PNG\r\n\x1a\n" + b"0" * 32, "screen_note": "n"}
            ctx = {"recent": [], "tick": 1}
            with mock.patch.object(tl.os, "replace", spy):
                tl.write_local(out, snap, ctx, "summary\n", {"a": 1}, final=True)
            names = {dst for _src, dst, _data in seen}
            self.assertTrue({"SUMMARY.md", "meta.json", "status.json", "latest.png", "ENDED.txt", "0001.png"} <= names)
            self.assertTrue(all(src == dst + ".tmp" for src, dst, _ in seen))
            self.assertEqual((out / "latest.png").read_bytes(), snap["png"])
            self.assertEqual(list(out.rglob("*.tmp")), [])

    def test_adb_candidates_per_platform(self):
        with mock.patch.dict(os.environ, {"APPDATA": "/Users/x/AppData/Roaming", "LOCALAPPDATA": "/Users/x/AppData/Local"}):
            with mock.patch.object(tl, "_platform", return_value="windows"):
                c = [str(x).replace("\\", "/") for x in tl.adb_candidates()]
                self.assertEqual(c[0], "/Users/x/AppData/Roaming/SideQuest/platform-tools/adb.exe")  # first
                self.assertTrue(c[-1].endswith("QDisplay/platform-tools/adb.exe"))                     # last resort
            with mock.patch.object(tl, "_platform", return_value="macos"):
                c = [str(x) for x in tl.adb_candidates()]
                self.assertIn("/Applications/SideQuest.app/Contents/Resources/app.asar.unpacked/build/platform-tools/adb", c)
                self.assertNotIn("/Applications/SideQuest.app/Contents/resources/app.asar.unpacked/build/platform-tools/adb", c)
                self.assertIn("/opt/homebrew/bin/adb", c)
                self.assertIn("/usr/local/bin/adb", c)
                self.assertTrue(any(x.endswith("Library/Android/sdk/platform-tools/adb") for x in c))
                self.assertTrue(c[-1].endswith("QDisplay/platform-tools/adb"))
            with mock.patch.object(tl, "_platform", return_value="linux"):
                self.assertTrue(str(tl.adb_candidates()[-1]).endswith("QDisplay/platform-tools/adb"))

    def test_local_time_label_needs_no_tzdata(self):
        import builtins
        real_import = builtins.__import__

        def no_zoneinfo(name, *a, **k):
            if name.startswith("zoneinfo"):
                raise ImportError("no tzdata here")
            return real_import(name, *a, **k)

        with mock.patch.object(builtins, "__import__", no_zoneinfo):
            utc, local = tl.display_times()
            self.assertTrue(utc.endswith("Z"))
            self.assertNotIn("unavailable", local)
            self.assertRegex(local, r"^\d{4}-\d{2}-\d{2} \d{2}:\d{2}:\d{2} [AP]M")
            self.assertIn("/", rs.fmt_time("2026-12-07T06:13:55Z"))
            self.assertNotIn("unavailable", rs.fmt_time("2026-12-07T06:13:55Z"))

    def test_gh_found_in_homebrew_dirs(self):
        for mod in (tl, rs):
            with mock.patch.object(mod.shutil, "which", return_value=None), \
                    mock.patch.object(sys, "platform", "darwin"), mock.patch.object(mod.os, "name", "posix"), \
                    mock.patch.object(Path, "is_file", lambda self: str(self) == "/opt/homebrew/bin/gh"):
                self.assertEqual(mod._gh_bin(), "/opt/homebrew/bin/gh")
            with mock.patch.object(mod.shutil, "which", return_value=None), \
                    mock.patch.object(sys, "platform", "darwin"), mock.patch.object(mod.os, "name", "posix"), \
                    mock.patch.object(Path, "is_file", lambda self: str(self) == "/usr/local/bin/gh"):
                self.assertEqual(mod._gh_bin(), "/usr/local/bin/gh")
            with mock.patch.object(mod.shutil, "which", return_value=None), \
                    mock.patch.object(sys, "platform", "linux"), mock.patch.object(Path, "is_file", lambda self: True):
                self.assertIsNone(mod._gh_bin())  # no macOS probing elsewhere

    def test_urlopen_retries_with_system_bundle_on_macos(self):
        for mod in (tl, rs):
            req = urllib.request.Request("https://api.github.com/gists")
            cert_err = urllib.error.URLError(ssl.SSLCertVerificationError(1, "CERTIFICATE_VERIFY_FAILED"))
            calls = []

            def fake_urlopen(r, timeout=None, context=None):
                calls.append(context)
                if context is None:
                    raise cert_err
                return "OK"

            with mock.patch.object(sys, "platform", "darwin"), \
                    mock.patch.object(mod.os.path, "isfile", return_value=True), \
                    mock.patch.object(mod.ssl, "create_default_context", return_value="CTX") as cdc, \
                    mock.patch.object(mod.urllib.request, "urlopen", fake_urlopen), \
                    mock.patch.object(sys, "stderr", new=__import__("io").StringIO()) as err:
                self.assertEqual(mod.urlopen_checked(req), "OK")
                cdc.assert_called_once_with(cafile="/etc/ssl/cert.pem")
                self.assertEqual(calls, [None, "CTX"])
                self.assertIn("Install Certificates.command", err.getvalue())
            # other platforms: the error propagates untouched
            with mock.patch.object(sys, "platform", "linux"), mock.patch.object(mod.urllib.request, "urlopen", fake_urlopen):
                with self.assertRaises(urllib.error.URLError):
                    mod.urlopen_checked(req)

    @unittest.skipIf(os.name == "nt", "uses sleep(1)")
    def test_logcat_close_reaps_process(self):
        proc = subprocess.Popen(["sleep", "30"], stdout=subprocess.PIPE)
        src = qc.LogcatSource(proc=proc)
        src.close()
        self.assertIsNotNone(proc.returncode)  # wait() was called: no zombie

    def test_open_browser_uses_open_and_reaps_on_macos(self):
        with mock.patch.object(sys, "platform", "darwin"), mock.patch.object(qc.subprocess, "run") as run, \
                mock.patch.object(qc.subprocess, "Popen") as popen:
            self.assertTrue(qc.open_browser("http://127.0.0.1:1/"))
            self.assertEqual(run.call_args[0][0], ["open", "http://127.0.0.1:1/"])
            popen.assert_not_called()

    def test_popen_flags(self):
        kw = tl.popen_kwargs()
        self.assertIs(kw["stdin"], subprocess.DEVNULL)
        self.assertNotIn("stdin", tl.popen_kwargs(with_stdin=True))
        if os.name == "nt":
            self.assertEqual(kw["creationflags"], subprocess.CREATE_NO_WINDOW)
        else:
            self.assertNotIn("creationflags", kw)

    def test_busy_port_is_a_clear_error_and_server_is_loopback(self):
        with tempfile.TemporaryDirectory() as tmp:
            a = qc.App(qc.MockBackend(), Path(tmp) / "a")
            b = qc.App(qc.MockBackend(), Path(tmp) / "b")
            s1 = qc.make_server(a, 0)
            try:
                self.assertEqual(s1.server_address[0], "127.0.0.1")
                with self.assertRaises(OSError) as cm:
                    qc.make_server(b, s1.server_address[1])
                self.assertIn("--port 0", str(cm.exception))
            finally:
                s1.server_close()
                a.session.close()
                b.session.close()

    def test_locked_local_file_does_not_kill_teamlink(self):
        real = tl.write_local
        state = {"n": 0}

        def flaky(*a, **k):
            state["n"] += 1
            if state["n"] == 1:
                raise PermissionError("[WinError 32] file in use")
            return real(*a, **k)

        with tempfile.TemporaryDirectory() as tmp, mock.patch.object(tl, "write_local", flaky), \
                mock.patch.object(sys, "stdout", new=__import__("io").StringIO()), \
                mock.patch.object(sys, "stderr", new=__import__("io").StringIO()) as err:
            code = tl.main(["--mock", "--ticks", "3", "--interval", "0.05", "--out", str(Path(tmp) / "o")])
            self.assertEqual(code, 0)
            self.assertIn("could not write a local file", err.getvalue())
            self.assertGreaterEqual(state["n"], 3)
            self.assertTrue((Path(tmp) / "o" / "SUMMARY.md").is_file())

    def test_teamlink_files_use_lf(self):
        with tempfile.TemporaryDirectory() as tmp, mock.patch.object(sys, "stdout", new=__import__("io").StringIO()):
            tl.main(["--mock", "--ticks", "1", "--out", str(Path(tmp) / "o")])
            for f in (Path(tmp) / "o").glob("*.*"):
                if f.suffix in (".md", ".json", ".jsonl", ".log", ".txt"):
                    self.assertNotIn(b"\r", f.read_bytes(), f.name)



    def test_which_skips_cwd_on_windows(self):
        # On Windows the helper must set NoDefaultCurrentDirectoryInExePath around
        # shutil.which, then restore whatever was there (or unset it).
        seen = {}

        def fake_which(cmd):
            seen["flag"] = os.environ.get("NoDefaultCurrentDirectoryInExePath")
            seen["cmd"] = cmd
            return "C:\\tools\\" + cmd

        os.environ.pop("NoDefaultCurrentDirectoryInExePath", None)
        try:
            with mock.patch.object(tl.os, "name", "nt"), mock.patch.object(tl.shutil, "which", side_effect=fake_which):
                self.assertEqual(tl.which("adb.exe"), "C:\\tools\\adb.exe")
            self.assertEqual(seen["flag"], "1")
            self.assertNotIn("NoDefaultCurrentDirectoryInExePath", os.environ)
            # an existing value is restored
            os.environ["NoDefaultCurrentDirectoryInExePath"] = "already"
            with mock.patch.object(tl.os, "name", "nt"), mock.patch.object(tl.shutil, "which", return_value="x"):
                self.assertEqual(tl.which("gh.exe"), "x")
            self.assertEqual(os.environ["NoDefaultCurrentDirectoryInExePath"], "already")
        finally:
            os.environ.pop("NoDefaultCurrentDirectoryInExePath", None)
        # Linux/macOS: which is shutil.which, and the flag is left alone
        if os.name != "nt":
            self.assertEqual(tl.which("python3") or tl.which("python"),
                             __import__("shutil").which("python3") or __import__("shutil").which("python"))
        # read_session has the same helper
        os.environ.pop("NoDefaultCurrentDirectoryInExePath", None)
        with mock.patch.object(rs.os, "name", "nt"), mock.patch.object(rs.shutil, "which", side_effect=fake_which):
            self.assertTrue(rs.which("gh.exe").endswith("gh.exe"))
        self.assertNotIn("NoDefaultCurrentDirectoryInExePath", os.environ)

    def test_pull_remote_is_one_exec_out_arg(self):
        args = tl.pull_remote_argv(tl.STATUS_REMOTE)
        self.assertEqual(args[0], "exec-out")
        self.assertEqual(len(args), 2, args)
        self.assertTrue(args[1].startswith("sh -c '") and args[1].endswith("'"), args[1])
        self.assertIn(tl.STATUS_REMOTE, args[1])
        qc.guard(args)
        qc.guard(tl.pull_remote_argv(tl.EVENTS_REMOTE, 65536))
        qc.guard(tl.pull_remote_argv(tl.CRASH_REMOTE))
        self.assertEqual(qc.pull_args(tl.STATUS_REMOTE, None), tl.pull_remote_argv(tl.STATUS_REMOTE))
        self.assertEqual(qc.pull_args(tl.EVENTS_REMOTE, 64), tl.pull_remote_argv(tl.EVENTS_REMOTE, 64))
        self.assertIn("tail -c 64", tl.pull_remote_argv(tl.EVENTS_REMOTE, 64)[1])
        with self.assertRaises(ValueError):
            tl.pull_remote_argv("/sdcard/foo'; rm -rf /")
        with self.assertRaises(ValueError):
            tl.pull_remote_argv("/sdcard/../status.json")
        with self.assertRaises(ValueError):
            tl.pull_remote_argv("status.json; reboot")

    def test_downloads_dir_uses_windows_known_folder(self):
        # Not Windows here: the ctypes lookup must be skipped.
        if os.name != "nt":
            self.assertIsNone(qc.windows_downloads_dir())
        redirected = Path("/Users/x/OneDrive/Downloads")
        with mock.patch.object(qc, "windows_downloads_dir", return_value=redirected):
            self.assertEqual(qc.user_downloads_dir(), redirected)
        with mock.patch.object(qc, "windows_downloads_dir", return_value=None):
            self.assertEqual(qc.user_downloads_dir(), Path.home() / "Downloads")
        # default_apk_folder: artifacts, then home/apks, then the (possibly redirected) Downloads.
        # Patch REPO_ROOT so the real checkout's artifacts/ folder cannot win.
        with tempfile.TemporaryDirectory() as tmp:
            tmp = Path(tmp)
            fake_root = tmp / "repo"
            downloads = tmp / "OneDrive" / "Downloads"
            downloads.mkdir(parents=True)
            home = tmp / "QDisplay"
            home.mkdir()
            with mock.patch.object(qc, "REPO_ROOT", fake_root),                     mock.patch.object(qc, "user_downloads_dir", return_value=downloads):
                app = qc.App(qc.MockBackend(), home)
                try:
                    self.assertEqual(app.default_apk_folder(), downloads)  # no artifacts, no apks
                    (home / "apks").mkdir()
                    self.assertEqual(app.default_apk_folder(), home / "apks")
                    (fake_root / "artifacts").mkdir(parents=True)
                    self.assertEqual(app.default_apk_folder(), fake_root / "artifacts")
                finally:
                    app.session.close()

    def test_console_close_handler(self):
        # Off Windows this is a no-op (SIGHUP/SIGTERM already cover close/logout).
        if os.name != "nt":
            self.assertFalse(tl.install_console_close_handler())
        self.assertTrue(tl.console_ctrl_handled(2))   # CTRL_CLOSE_EVENT
        self.assertTrue(tl.console_ctrl_handled(5))   # CTRL_LOGOFF_EVENT
        self.assertTrue(tl.console_ctrl_handled(6))   # CTRL_SHUTDOWN_EVENT
        self.assertFalse(tl.console_ctrl_handled(0))  # Ctrl+C
        self.assertFalse(tl.console_ctrl_handled(1))  # Ctrl+Break
        # Installing on a fake Windows kernel32: hook is registered and kept alive,
        # close events fire the callback, Ctrl+C is left to the signal handlers.
        # (ctypes.WINFUNCTYPE exists only on Windows; the hook's Python function is
        # stored next to the ctypes callback so we can call it here.)
        fired: list[int] = []
        fake_kernel = mock.Mock()
        fake_kernel.SetConsoleCtrlHandler.return_value = 1
        fake_windll = mock.Mock()
        fake_windll.kernel32 = fake_kernel
        ctypes_mod = __import__("ctypes")
        # A stand-in for WINFUNCTYPE that just returns the Python function.
        def fake_winfunctype(*_a, **_k):
            return lambda fn: fn

        n_refs = len(tl._console_ctrl_refs)
        with mock.patch.object(tl.os, "name", "nt"),                 mock.patch.object(ctypes_mod, "windll", fake_windll, create=True),                 mock.patch.object(ctypes_mod, "WINFUNCTYPE", fake_winfunctype, create=True):
            self.assertTrue(tl.install_console_close_handler(lambda: fired.append(1)))
        self.assertTrue(fake_kernel.SetConsoleCtrlHandler.called)
        add_flag = fake_kernel.SetConsoleCtrlHandler.call_args[0][1]
        self.assertTrue(add_flag)
        self.assertGreater(len(tl._console_ctrl_refs), n_refs)
        handler = tl._console_ctrl_refs[-1][1]
        self.assertTrue(handler(2))
        self.assertEqual(fired, [1])
        self.assertFalse(handler(0))  # Ctrl+C ignored
        self.assertEqual(fired, [1])
        self.assertTrue(handler(5))
        self.assertEqual(fired, [1, 1])
        # a failed SetConsoleCtrlHandler must not keep a dangling ref or claim success
        fake_kernel.SetConsoleCtrlHandler.return_value = 0
        n_refs = len(tl._console_ctrl_refs)
        with mock.patch.object(tl.os, "name", "nt"),                 mock.patch.object(ctypes_mod, "windll", fake_windll, create=True),                 mock.patch.object(ctypes_mod, "WINFUNCTYPE", fake_winfunctype, create=True):
            self.assertFalse(tl.install_console_close_handler(lambda: None))
        self.assertEqual(len(tl._console_ctrl_refs), n_refs)


class CliSmoke(unittest.TestCase):
    def _run_and_signal(self, signame):
        sig = getattr(signal, signame)
        with tempfile.TemporaryDirectory() as tmp:
            proc = subprocess.Popen(
                [sys.executable, str(APP_DIR / "qdisplay_companion.py"), "--mock", "--no-browser", "--port", "0", "--home", tmp],
                stdout=subprocess.PIPE, stderr=subprocess.STDOUT, text=True)
            try:
                url = None
                end = time.time() + 15
                while time.time() < end and not url:
                    line = proc.stdout.readline()  # flush=True means this arrives promptly
                    if "http://127.0.0.1:" in line:
                        url = line.split()[-1]
                self.assertTrue(url, "server URL should be printed immediately")
                with urllib.request.urlopen(url, timeout=HTTP_TIMEOUT) as r:
                    html = r.read().decode()
                self.assertIn("QDisplay Companion", html)
                time.sleep(2.5)
            finally:
                proc.send_signal(sig)
                try:
                    proc.wait(timeout=30)
                except subprocess.TimeoutExpired:
                    proc.kill()
                    self.fail(f"did not exit on {signame}")
            proc.stdout.close()
            self.assertEqual(proc.returncode, 0, signame)
            sess = qc.newest_session(Path(tmp) / "sessions")
            self.assertIsNotNone(sess)
            ev = (sess / "events.log").read_text()
            self.assertIn("session ended", ev, signame)
            self.assertIn("Sent TEAMLINK_OFF", ev, signame)  # clean shutdown turns Team link off
            self.assertIn("(session ended)", (sess / "session.md").read_text(), signame)

    def test_cli_mock_run_and_sigint(self):
        self._run_and_signal("SIGINT" if os.name != "nt" else "CTRL_BREAK_EVENT")

    @unittest.skipIf(os.name == "nt", "POSIX signals")
    def test_cli_sigterm_shuts_down_cleanly(self):
        self._run_and_signal("SIGTERM")

    @unittest.skipIf(os.name == "nt", "POSIX signals")
    def test_cli_sighup_shuts_down_cleanly(self):
        self._run_and_signal("SIGHUP")

    @unittest.skipIf(os.name == "nt", "uses a shell-script fake adb")
    def test_cli_entry_points_and_install_policy_through_a_fake_adb_binary(self):
        with tempfile.TemporaryDirectory() as tmp:
            tmp = Path(tmp)
            log = tmp / "adb-calls.txt"
            fake = tmp / "adb"
            fake.write_text(
                f"#!{sys.executable}\n"
                "import sys\n"
                f"open({str(log)!r}, 'a').write(' '.join(sys.argv[1:]) + '\\n')\n"
                "a = sys.argv[1:]\n"
                "if a[:2] == ['-s', 'Q2SERIAL']: a = a[2:]\n"
                "if a[:1] == ['devices']:\n"
                "    print('List of devices attached\\nQ2SERIAL device product:hollywood model:Quest_2 device:hollywood')\n"
                "elif a[:1] == ['install']:\n"
                "    print('Performing Streamed Install\\nSuccess')\n"
                "elif a[:3] == ['shell', 'dumpsys', 'package']:\n"
                "    print('Unable to find package: ' + a[3])\n"
            )
            fake.chmod(0o755)
            apk = build_apk(tmp / "apks" / "home.apk", HOME_PKG, 6, "0.6.0")
            env = {**os.environ, "QDISPLAY_HOME": str(tmp / "QDisplay")}
            companion = APP_DIR.parent
            def cli(*args, entry=("-m", "qdisplay_core")):
                return subprocess.run([sys.executable, *entry, "--adb", str(fake), *args], cwd=companion, env=env,
                                      capture_output=True, text=True, timeout=60)
            r = cli("devices")
            self.assertEqual(r.returncode, 0, r.stderr)
            self.assertIn("Q2SERIAL", r.stdout)
            self.assertIn(str(fake), r.stdout)
            # no manifest: refused before adb install is ever run
            r = cli("install", str(apk))
            self.assertEqual(r.returncode, 1)
            self.assertIn("manifest", r.stderr.lower())
            self.assertNotIn("install -r", log.read_text())
            # the explicit override installs, through the CLI wrapper script too
            r = cli("install", str(apk), "--allow-unverified", entry=(str(APP_DIR / "qdisplay_cli.py"),))
            self.assertEqual(r.returncode, 0, r.stderr)
            self.assertIn("verified: unverified", r.stdout)
            self.assertIn(f"-s Q2SERIAL install -r {apk}", log.read_text())
            # with a manifest beside the APK it is verified
            write_manifest(apk.parent / "releases.json", [("home", HOME_PKG, apk, 6, "0.6.0")])
            r = cli("install", str(apk))
            self.assertEqual((r.returncode, "verified: manifest" in r.stdout), (0, True), r.stderr)
            # recovery without the phrase changes nothing
            before = log.read_text()
            r = cli("recover", "--confirm", "nope")
            self.assertEqual(r.returncode, 1)
            self.assertNotIn("uninstall", log.read_text()[len(before):])

    def test_summary_without_sessions(self):
        with tempfile.TemporaryDirectory() as tmp:
            out = subprocess.run([sys.executable, str(APP_DIR / "qdisplay_companion.py"), "--summary", "--home", tmp],
                                 capture_output=True, text=True, timeout=30)
            self.assertEqual(out.returncode, 1)
            self.assertIn("No QDisplay companion session", out.stderr)


if __name__ == "__main__":
    unittest.main(verbosity=2)
