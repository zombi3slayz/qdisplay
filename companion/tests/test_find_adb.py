# Copyright 2026 QDisplay contributors
# SPDX-License-Identifier: Apache-2.0
import unittest
from pathlib import Path

import testutil  # noqa: F401  (sets sys.path)
from qdisplay_core.adb.find import find_adb, sdk_candidates, sidequest_candidates
from qdisplay_core.constants import ADB_ENV

ROAMING = Path(r"C:\Users\me\AppData\Roaming")


class FindAdbTests(unittest.TestCase):
    def test_override_wins_even_if_sidequest_exists(self):
        files = {Path(r"C:\custom\adb.exe")}
        loc = find_adb(
            r"C:\custom\adb.exe",
            environ={"APPDATA": r"C:\Users\me\AppData\Roaming", "LOCALAPPDATA": r"C:\Users\me\AppData\Local"},
            plat="windows", is_file=lambda p: p in files, path_adb=None,
        )
        self.assertEqual((loc.source, loc.path), ("override", Path(r"C:\custom\adb.exe")))

    def test_env_beats_sidequest_and_path(self):
        env_path = Path("/opt/my-adb/adb")
        side = Path("/home/u/.config/SideQuest/platform-tools/adb")
        files = {env_path, side, Path("/usr/bin/adb")}
        loc = find_adb(None, environ={ADB_ENV: str(env_path), "HOME": "/home/u"}, plat="linux",
                       is_file=lambda p: p in files, path_adb="/usr/bin/adb")
        self.assertEqual(loc.source, "env")
        self.assertEqual(loc.path, env_path)

    def test_override_beats_env(self):
        files = {Path("/a/adb"), Path("/b/adb")}
        loc = find_adb("/a/adb", environ={ADB_ENV: "/b/adb"}, plat="linux", is_file=lambda p: p in files)
        self.assertEqual(loc.source, "override")

    def test_sidequest_preferred_over_path_on_windows(self):
        side = ROAMING / "SideQuest" / "platform-tools" / "adb.exe"
        path_copy = Path(r"C:\platform-tools\adb.exe")
        files = {side, path_copy}
        loc = find_adb(
            None,
            environ={"APPDATA": str(ROAMING), "LOCALAPPDATA": r"C:\Users\me\AppData\Local", "USERPROFILE": r"C:\Users\me"},
            plat="windows", is_file=lambda p: p in files, path_adb=str(path_copy),
        )
        self.assertEqual((loc.source, loc.path), ("sidequest", side))

    def test_path_used_when_no_sidequest(self):
        path_copy = Path("/usr/bin/adb")
        loc = find_adb(None, environ={"HOME": "/home/user"}, plat="linux",
                       is_file=lambda p: p == path_copy, path_adb=str(path_copy))
        self.assertEqual(loc.source, "path")

    def test_path_beats_sdk(self):
        sdk = Path("/home/user/Android/Sdk/platform-tools/adb")
        files = {sdk, Path("/usr/bin/adb")}
        loc = find_adb(None, environ={"HOME": "/home/user", "ANDROID_HOME": "/home/user/Android/Sdk"},
                       plat="linux", is_file=lambda p: p in files, path_adb="/usr/bin/adb")
        self.assertEqual(loc.source, "path")

    def test_sdk_fallback(self):
        sdk = Path("/home/user/Android/Sdk/platform-tools/adb")
        loc = find_adb(None, environ={"HOME": "/home/user", "ANDROID_HOME": "/home/user/Android/Sdk"},
                       plat="linux", is_file=lambda p: p == sdk, path_adb=None)
        self.assertEqual(loc.source, "sdk")

    def test_sidequest_windows_asar_candidate_listed(self):
        cands = sidequest_candidates(
            {"LOCALAPPDATA": r"C:\Users\me\AppData\Local", "APPDATA": r"C:\Users\me\AppData\Roaming"}, plat="windows")
        asar = (Path(r"C:\Users\me\AppData\Local") / "Programs" / "SideQuest" / "resources"
                / "app.asar.unpacked" / "build" / "platform-tools" / "adb.exe")
        self.assertIn(asar, cands)

    def test_missing_override_returns_none(self):
        self.assertIsNone(find_adb("/no/such/adb", plat="linux", is_file=lambda p: False, path_adb=None))

    def test_sdk_candidates_honor_android_home(self):
        cands = sdk_candidates({"ANDROID_SDK_ROOT": "/opt/android-sdk", "HOME": "/home/u"}, plat="linux")
        self.assertIn(Path("/opt/android-sdk/platform-tools/adb"), cands)


if __name__ == "__main__":
    unittest.main()
