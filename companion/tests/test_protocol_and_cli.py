# Copyright 2026 QDisplay contributors
# SPDX-License-Identifier: Apache-2.0
import contextlib
import io
import json
import unittest
from argparse import Namespace
from contextlib import redirect_stdout
from pathlib import Path

import testutil  # noqa: F401
from testutil import TempCase, build_apk, guarded, quest2, write_manifest
from qdisplay_core import cli, paths
from qdisplay_core.apk.releases import ManifestError
from qdisplay_core.constants import HOME_PACKAGE
from qdisplay_core.video import protocol as P
from qdisplay_core.video.reverse import ensure_adb_reverse, list_reverse, remove_adb_reverse
from qdisplay_core.video.sender import SenderConfig, SessionGate, VideoSenderStub


class ProtocolTests(unittest.TestCase):
    def test_qdmp_round_trip(self):
        payload = json.dumps({"proto": "qdmp", "version": 1}).encode()
        frame = P.pack_message(P.HELLO, payload, flags=0, pts_us=12345)
        self.assertEqual(frame[:2], P.MAGIC)
        hdr = P.unpack_header(frame)
        self.assertEqual((hdr.type, hdr.length, hdr.pts_us), (P.HELLO, len(payload), 12345))
        self.assertEqual(frame[16:], payload)
        vh = P.unpack_header(P.pack_message(P.VIDEO_FRAME, b"\x00\x00\x00\x01nal", flags=P.FLAG_KEYFRAME, pts_us=1))
        self.assertTrue(vh.flags & P.FLAG_KEYFRAME)

    def test_unpack_rejects_bad_magic(self):
        bad = b"XX" + P.pack_message(P.CONFIG, b"{}")[2:]
        with self.assertRaisesRegex(ValueError, "magic"):
            P.unpack_header(bad)

    def test_error_codes_are_the_closed_set(self):
        self.assertEqual(set(P.ERROR_CODES), {"version", "busy", "unsupported_codec", "auth_required", "bad_message"})
        msg = P.error_message(P.ERROR_BUSY, "x")
        hdr = P.unpack_header(msg)
        self.assertEqual(hdr.type, P.CONTROL)
        self.assertEqual(json.loads(msg[16:]), {"type": "error", "code": "busy", "message": "x"})
        with self.assertRaises(ValueError):
            P.error_message("nope", "x")

    def test_audio_range_reserved_and_pts_microseconds(self):
        self.assertTrue(P.is_audio_type(0x30) and P.is_audio_type(0x3F))
        self.assertFalse(P.is_audio_type(P.INPUT) or P.is_audio_type(0x40))
        self.assertEqual(P.pts_us_from_monotonic_ns(2_500_000), 2500)

    def test_discovery_payloads(self):
        a = P.announce_payload("Desk PC", codecs=("h264", "hevc"))
        self.assertEqual((a["port"], a["codecs"], a["auth"], a["name"]), (47800, ["h264", "hevc"], "none", "Desk PC"))
        txt = P.mdns_txt("Desk PC", codecs=("h264", "hevc"))
        self.assertEqual(set(txt), {"version", "port", "name", "codecs", "auth"})
        self.assertEqual(txt["codecs"], "h264,hevc")

    def test_config_only_at_idr_boundary(self):
        ok = [(P.CONFIG, 0), (P.VIDEO_CONFIG, 0), (P.VIDEO_FRAME, P.FLAG_KEYFRAME), (P.VIDEO_FRAME, 0),
              (P.CONFIG, 0), (P.CONTROL, 0), (P.VIDEO_CONFIG, 0), (P.VIDEO_FRAME, P.FLAG_KEYFRAME)]
        self.assertEqual(P.validate_config_boundaries(ok), [])
        bad = [(P.CONFIG, 0), (P.VIDEO_CONFIG, 0), (P.VIDEO_FRAME, 0)]
        self.assertEqual(len(P.validate_config_boundaries(bad)), 1)
        self.assertEqual(len(P.validate_config_boundaries([(P.CONFIG, 0)])), 1)

    def test_force_idr_is_a_capability_and_omitted_for_stub_and_ffmpeg_pipe(self):
        self.assertFalse(P.force_idr_capability("stub"))
        self.assertFalse(P.force_idr_capability("ffmpeg-pipe"))
        self.assertFalse(P.force_idr_capability("ffmpeg"))
        self.assertTrue(P.force_idr_capability("gstreamer"))
        self.assertEqual(P.config_features(force_idr=False), [])
        self.assertEqual(P.config_features(force_idr=True), ["force_idr"])
        stub_cfg = P.config_payload(session="s1", force_idr=False)
        self.assertNotIn("features", stub_cfg)
        self.assertEqual(stub_cfg["input"], False)
        gst_cfg = P.config_payload(session="s1", force_idr=True)
        self.assertEqual(gst_cfg["features"], ["force_idr"])

    def test_keyframe_ack_set_bitrate_and_bad_message_helpers(self):
        ack = P.keyframe_ack_message("decoder-restart", 42_000)
        self.assertEqual(P.unpack_header(ack).type, P.CONTROL)
        self.assertEqual(P.parse_control(ack[16:]), {"type": "keyframe_ack", "reason": "decoder-restart", "pts_us": 42000})
        self.assertEqual(P.parse_keyframe_ack(P.parse_control(ack[16:])), ("decoder-restart", 42000))
        hint = P.parse_set_bitrate({"type": "set_bitrate", "kbps": 8000, "dropped": 3})
        self.assertEqual(hint, {"kbps": 8000, "requested_kbps": 8000, "dropped": 3})
        clamped = P.parse_set_bitrate({"type": "set_bitrate", "kbps": 999_999})
        self.assertEqual(clamped["kbps"], P.BITRATE_MAX_KBPS)
        clamped_lo = P.apply_bitrate_hint(10)
        self.assertEqual(clamped_lo["kbps"], P.BITRATE_MIN_KBPS)
        with self.assertRaises(P.QdmpError) as cm:
            P.parse_control(b"not-json")
        self.assertEqual(cm.exception.code, P.ERROR_BAD_MESSAGE)
        with self.assertRaises(P.QdmpError) as cm:
            P.unpack_header(b"XX" + P.pack_message(P.CONFIG, b"{}")[2:])
        self.assertEqual(cm.exception.code, P.ERROR_BAD_MESSAGE)
        busy = json.loads(P.error_message(P.ERROR_BUSY, "another headset is already streaming")[16:])
        self.assertEqual(busy, {"type": "error", "code": "busy", "message": "another headset is already streaming"})


class SenderTests(TempCase):
    def test_sender_stub_records_lifecycle(self):
        notes = []
        stub = VideoSenderStub(log=notes.append)
        self.assertFalse(stub.is_running())
        stub.start(SenderConfig(codec="h264", width=1280, height=720, fps=60))
        self.assertTrue(stub.is_running())
        stub.send_control({"type": "recenter"})
        self.assertEqual(stub.controls[0]["type"], "recenter")
        self.assertIn("stub", stub.describe().lower())
        stub.stop()
        self.assertFalse(stub.is_running())
        self.assertTrue(notes)

    def test_stub_never_advertises_force_idr_and_handles_control_hints(self):
        stub = VideoSenderStub()
        # even if a caller asks for force_idr or a gstreamer backend, the stub pins it off
        stub.start(SenderConfig(backend="gstreamer", force_idr=True, bitrate_kbps=20000))
        self.assertFalse(stub.config.force_idr)
        self.assertEqual(stub.config.backend, "stub")
        advertised = stub.advertised_config()
        self.assertNotIn("features", advertised)
        self.assertNotIn("force_idr", json.dumps(advertised))
        # ffmpeg-pipe path is also incapable
        pipe = SenderConfig(backend="ffmpeg-pipe", force_idr=True)
        self.assertFalse(pipe.force_idr)
        self.assertFalse(P.force_idr_capability(pipe.backend))
        # inbound controls
        self.assertIsNone(stub.handle_control({"type": "keyframe", "reason": "decoder-restart"}))
        self.assertEqual(stub.keyframe_requests, ["decoder-restart"])
        self.assertIsNone(stub.handle_control({"type": "keyframe_ack", "reason": "decoder-restart", "pts_us": 99}))
        self.assertEqual(stub.keyframe_acks, [("decoder-restart", 99)])
        self.assertIsNone(stub.handle_control({"type": "set_bitrate", "kbps": 5000, "dropped": 2}))
        self.assertEqual(stub.config.bitrate_kbps, 5000)
        self.assertEqual(stub.bitrate_hints[0]["dropped"], 2)
        # over-range hint is clamped
        stub.handle_control({"type": "set_bitrate", "kbps": 1})
        self.assertEqual(stub.config.bitrate_kbps, P.BITRATE_MIN_KBPS)
        pong = stub.handle_control({"type": "ping", "t_us": 7})
        self.assertEqual(pong, {"type": "pong", "t_us": 7})
        self.assertIsNone(stub.handle_control({"type": "unknown_future"}))

    def test_second_client_gets_busy_and_first_keeps_the_session(self):
        gate = SessionGate()
        self.assertEqual(gate.try_acquire("10.0.0.5:1111"), (True, None))
        ok, msg = gate.try_acquire("10.0.0.6:2222")
        self.assertFalse(ok)
        self.assertEqual(json.loads(msg[16:])["code"], "busy")
        self.assertEqual(gate.active, "10.0.0.5:1111")
        gate.release("10.0.0.6:2222")  # rejected client leaving changes nothing
        self.assertEqual(gate.active, "10.0.0.5:1111")
        gate.release("10.0.0.5:1111")
        self.assertTrue(gate.try_acquire("10.0.0.6:2222")[0])

    def test_adb_reverse_is_idempotent(self):
        dev = quest2()
        runner = guarded(dev)
        self.assertIs(ensure_adb_reverse(runner, dev.serial, 47800), True)
        self.assertIs(ensure_adb_reverse(runner, dev.serial, 47800), False)  # standalone sender already set it
        self.assertEqual(len(runner.calls_matching("reverse", "--list")), 2)  # checked before each call
        self.assertEqual(len([c for c in runner.calls if c[1][:2] == ("reverse", "tcp:47800")]), 1)  # added once
        self.assertEqual(list_reverse(runner, dev.serial), {("tcp:47800", "tcp:47800")})
        remove_adb_reverse(runner, dev.serial, 47800)
        self.assertEqual(list_reverse(runner, dev.serial), set())

    def test_stub_start_sets_reverse_once(self):
        dev = quest2()
        runner = guarded(dev)
        stub = VideoSenderStub(runner=runner)
        stub.start(SenderConfig(adb_reverse=True, serial=dev.serial))
        stub.start(SenderConfig(adb_reverse=True, serial=dev.serial))
        self.assertIs(stub.reverse_added, False)
        self.assertEqual(dev.reverse, {"tcp:47800": "tcp:47800"})


class PathsAndCliTests(TempCase):
    def test_data_dirs_are_siblings_of_sessions(self):
        self.assertEqual(paths.sessions_dir(), self.home / "sessions")
        for p in (paths.apk_archive_dir(), paths.settings_backup_dir(), paths.pulled_logs_dir(), paths.operation_log_path()):
            self.assertEqual(p.parent, self.home)
            self.assertNotIn("companion", p.parts[-2:])

    def test_cli_parser_commands(self):
        p = cli.build_parser()
        a = p.parse_args(["--serial", "ABC", "devices"])
        self.assertEqual((a.cmd, a.serial), ("devices", "ABC"))
        self.assertTrue(p.parse_args(["backup-settings", "--package", "io.github.zombi3slayz.qdisplay.qui"]).package.endswith(".qui"))
        self.assertEqual(p.parse_args(["recover", "--confirm", "RECOVER"]).confirm, "RECOVER")
        self.assertEqual(p.parse_args(["restore-settings", "file.json"]).file.name, "file.json")
        self.assertFalse(p.parse_args(["install", "a.apk"]).allow_unverified)  # override is off by default
        self.assertTrue(p.parse_args(["install", "a.apk", "--allow-unverified"]).allow_unverified)
        with self.assertRaises(SystemExit), contextlib.redirect_stderr(io.StringIO()):
            p.parse_args(["gui"])  # no Qt GUI in this tree

    def test_cli_install_needs_manifest_unless_overridden(self):
        dev = quest2()
        dev.packages.clear()
        runner = guarded(dev)
        apk = build_apk(self.tmp / "a" / "home.apk", HOME_PACKAGE, 5, "0.5.0")
        ns = Namespace(apk=apk, manifest=None, sha256=None, allow_unverified=False, allow_downgrade=False)
        with self.assertRaises(ManifestError):
            cli._cmd_install(runner, dev.serial, ns)
        self.assertFalse(dev.packages)
        write_manifest(apk.parent / "releases.json", [("home", HOME_PACKAGE, apk, 5, "0.5.0")])  # next to the APK
        out = io.StringIO()
        with redirect_stdout(out):
            self.assertEqual(cli._cmd_install(runner, dev.serial, ns), 0)
        self.assertIn("verified: manifest", out.getvalue())
        self.assertEqual(dev.packages[HOME_PACKAGE].version_code, 5)
        self.assertIn("install", (self.home / "operations.log").read_text())


if __name__ == "__main__":
    unittest.main()
