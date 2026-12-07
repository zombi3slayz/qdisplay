# Copyright 2026 QDisplay contributors
# SPDX-License-Identifier: Apache-2.0
import json
import unittest

import testutil
from testutil import SAMPLE_APK, TempCase, build_apk, guarded, quest2, write_manifest
from qdisplay_core.adb.runner import AdbError
from qdisplay_core.apk.axml import parse_badging, read_apk_identity
from qdisplay_core.apk.manager import ApkManager, parse_dumpsys_package
from qdisplay_core.apk.releases import ManifestError, load_releases, resolve_manifest, verify_sha256
from qdisplay_core.constants import HOME_PACKAGE, MONITOR_PACKAGE
from qdisplay_core.fake import FakeDevice, FakePackage
from qdisplay_core.guard import Unsafe
from qdisplay_core.util import sha256_file


class ParseTests(TempCase):
    def test_read_sample_apk_identity(self):
        ident = read_apk_identity(SAMPLE_APK)
        self.assertEqual((ident.package, ident.version_code, ident.version_name, ident.source),
                         (HOME_PACKAGE, 3, "0.3.0", "axml"))

    def test_built_apk_identity(self):
        apk = build_apk(self.tmp / "m.apk", MONITOR_PACKAGE, 7, "1.2.3")
        ident = read_apk_identity(apk)
        self.assertEqual((ident.package, ident.version_code, ident.version_name), (MONITOR_PACKAGE, 7, "1.2.3"))

    def test_parse_badging(self):
        ident = parse_badging("package: name='io.github.zombi3slayz.qdisplay.monitor' versionCode='4' versionName='0.1.0'\n")
        self.assertTrue(ident.package.endswith(".monitor"))
        self.assertEqual((ident.version_code, ident.version_name), (4, "0.1.0"))

    def test_parse_dumpsys_package(self):
        text = """
  Package [io.github.zombi3slayz.qdisplay] (aaaa):
    userId=10090
    versionCode=3 minSdk=29 targetSdk=32
    versionName=0.3.0
"""
        inst = parse_dumpsys_package(text, HOME_PACKAGE)
        self.assertTrue(inst.installed and inst.version_code == 3 and inst.version_name == "0.3.0")
        self.assertFalse(parse_dumpsys_package("Unable to find package: x\n", "x").installed)

    def test_releases_manifest_and_sha_mismatch(self):
        local = self.tmp / SAMPLE_APK.name
        local.write_bytes(SAMPLE_APK.read_bytes())
        man = write_manifest(self.tmp / "releases.json", [("home", HOME_PACKAGE, local, 3, "0.3.0")])
        rel = load_releases(man).latest(HOME_PACKAGE)
        self.assertEqual(rel.version_code, 3)
        with self.assertRaisesRegex(ManifestError, "SHA-256 mismatch"):
            verify_sha256(local, "ab" * 32)

    def test_resolve_manifest_order(self):
        apk = build_apk(self.tmp / "apks" / "a.apk")
        self.assertIsNone(resolve_manifest(None, apk))
        write_manifest(self.home / "releases.json", [("home", HOME_PACKAGE, apk, 3, "0.3.0")])
        self.assertIsNotNone(resolve_manifest(None, apk))  # ~/QDisplay/releases.json
        with self.assertRaises(ManifestError):
            resolve_manifest(self.tmp / "nope.json", apk)  # explicit but missing is an error


class InstallPolicyTests(TempCase):
    def setUp(self):
        super().setUp()
        self.device = FakeDevice("Q2DEV0001", packages={})
        self.runner = guarded(self.device)
        self.mgr = ApkManager(self.runner, archive_dir=self.home / "apk-archive")
        self.apk = build_apk(self.tmp / "apks" / "home-3.apk", HOME_PACKAGE, 3, "0.3.0")
        self.manifest = load_releases(write_manifest(self.tmp / "apks" / "releases.json",
                                                      [("home", HOME_PACKAGE, self.apk, 3, "0.3.0")]))

    def test_no_manifest_is_refused_by_default(self):
        with self.assertRaisesRegex(ManifestError, "unverified|manifest"):
            self.mgr.install(self.apk, serial="Q2DEV0001")
        self.assertFalse(self.device.packages)
        self.assertFalse(self.runner.calls_matching("install"))

    def test_override_installs_and_is_marked_unverified(self):
        plan = self.mgr.install(self.apk, serial="Q2DEV0001", allow_unverified=True)
        self.assertEqual(plan.verification, "unverified")
        self.assertIn("WITHOUT", plan.notes)
        self.assertEqual(self.device.packages[HOME_PACKAGE].version_code, 3)

    def test_manifest_install_verifies_sha_and_version(self):
        plan = self.mgr.install(self.apk, serial="Q2DEV0001", manifest=self.manifest)
        self.assertEqual((plan.action, plan.verification), ("install", "manifest"))

    def test_sha_mismatch_refused_even_with_override(self):
        self.apk.write_bytes(self.apk.read_bytes() + b"tampered")  # same name, different bytes
        # still a zip with the same manifest; but the SHA no longer matches the manifest entry
        with self.assertRaisesRegex(ManifestError, "SHA-256 mismatch"):
            self.mgr.install(self.apk, serial="Q2DEV0001", manifest=self.manifest, allow_unverified=True)
        self.assertFalse(self.device.packages)

    def test_version_not_in_manifest_refused_unless_override(self):
        other = build_apk(self.tmp / "apks" / "home-4.apk", HOME_PACKAGE, 4, "0.4.0")
        with self.assertRaisesRegex(ManifestError, "not listed"):
            self.mgr.install(other, serial="Q2DEV0001", manifest=self.manifest)
        plan = self.mgr.install(other, serial="Q2DEV0001", manifest=self.manifest, allow_unverified=True)
        self.assertEqual(plan.verification, "unverified")

    def test_known_sha_without_manifest(self):
        plan = self.mgr.install(self.apk, serial="Q2DEV0001", expected_sha256=sha256_file(self.apk))
        self.assertEqual(plan.verification, "sha256")
        with self.assertRaisesRegex(ManifestError, "SHA-256 mismatch"):
            self.mgr.install(self.apk, serial="Q2DEV0001", expected_sha256="00" * 32)

    def test_foreign_package_refused_even_with_override(self):
        foreign = build_apk(self.tmp / "apks" / "evil.apk", "com.example.evil", 1, "1")
        with self.assertRaisesRegex(ManifestError, "not one of our apps"):
            self.mgr.install(foreign, serial="Q2DEV0001", allow_unverified=True)
        self.assertFalse(self.device.packages)

    def test_install_update_downgrade_rollback(self):
        v3 = self.apk
        plan = self.mgr.install(v3, serial="Q2DEV0001", allow_unverified=True)
        self.assertEqual(plan.action, "install")
        self.assertEqual(self.mgr.install(v3, serial="Q2DEV0001", allow_unverified=True).action, "reinstall")
        self.device.packages[HOME_PACKAGE] = FakePackage(9, "9.0.0", apk_on_device=v3)
        with self.assertRaisesRegex(ManifestError, "newer"):
            self.mgr.install(v3, serial="Q2DEV0001", allow_unverified=True)
        plan3 = self.mgr.install(v3, serial="Q2DEV0001", allow_unverified=True, allow_downgrade=True)
        self.assertEqual(plan3.action, "downgrade")
        self.assertIn("-d", plan3.adb_args)
        self.assertEqual(self.device.packages[HOME_PACKAGE].version_code, 3)
        # The archive holds a copy; roll back to it after the device moves on.
        self.device.packages[HOME_PACKAGE] = FakePackage(10, "10.0.0")
        plan4 = self.mgr.rollback(HOME_PACKAGE, serial="Q2DEV0001")
        self.assertEqual((plan4.action, plan4.verification), ("downgrade", "archive"))
        self.assertEqual(self.device.packages[HOME_PACKAGE].version_code, 3)

    def test_update_archives_installed_apk_from_device(self):
        self.device.packages[HOME_PACKAGE] = FakePackage(2, "0.2.0", apk_on_device=build_apk(self.tmp / "old.apk", HOME_PACKAGE, 2, "0.2.0"))
        self.mgr.install(self.apk, serial="Q2DEV0001", manifest=self.manifest)
        archived = {e[1].version_code for e in self.mgr.list_archives(HOME_PACKAGE)}
        self.assertEqual(archived, {2, 3})
        self.assertEqual(self.device.packages[HOME_PACKAGE].version_code, 3)

    def test_plan_allowlist(self):
        with self.assertRaisesRegex(ManifestError, "not one of our apps"):
            self.mgr.plan(self.apk, serial="Q2DEV0001", package_allowlist=("com.example.other",), allow_unverified=True)

    def test_uninstall_only_our_packages(self):
        with self.assertRaisesRegex(ManifestError, "refusing to uninstall"):
            self.mgr.uninstall("Q2DEV0001", "com.oculus.vrshell")

    def test_install_from_manifest(self):
        plan = self.mgr.install_from_manifest(self.manifest, HOME_PACKAGE, serial="Q2DEV0001")
        self.assertEqual((plan.action, plan.verification), ("install", "manifest"))

    def test_guard_runs_under_the_manager(self):
        # even if a caller bypassed the policy, the allow-list still stops a non-.apk install
        with self.assertRaises(Unsafe):
            self.runner.run(["install", "-r", str(self.tmp / "x.zip")], serial="Q2DEV0001")


if __name__ == "__main__":
    unittest.main()
