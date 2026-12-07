# Copyright 2026 QDisplay contributors
# SPDX-License-Identifier: Apache-2.0
import unittest

import testutil  # noqa: F401
from testutil import TempCase, guarded, quest2
from qdisplay_core.constants import HOME_PACKAGE, MONITOR_PACKAGE, QUI_PACKAGE, STOCK_HOME_PACKAGE, teamlink_remote_dir
from qdisplay_core.device_info import collect_device_info, parse_battery, parse_df, parse_getprop
from qdisplay_core.fake import FakeDevice, FakePackage
from qdisplay_core.logs import collect_logs
from qdisplay_core.recovery import CONFIRM_PHRASE, recover_stock_home
from qdisplay_core.signing import compare_installed_signatures, parse_signing_digests


class RecoveryTests(TempCase):
    def test_recovery_requires_confirmation(self):
        dev = quest2()
        report = recover_stock_home(guarded(dev), dev.serial, confirm="nope")
        self.assertTrue(not report.ok and report.aborted)
        self.assertTrue(dev.packages)

    def test_recovery_uninstalls_and_restores_home_through_the_guard(self):
        dev = FakeDevice("Q2DEV0001", packages={
            HOME_PACKAGE: FakePackage(3, "0.3.0"), QUI_PACKAGE: FakePackage(1, "0.1.0"),
            MONITOR_PACKAGE: FakePackage(1, "0.1.0")},
            home_activity=f"{HOME_PACKAGE}/.HomeActivity", disabled={STOCK_HOME_PACKAGE})
        runner = guarded(dev)  # every recovery command must pass guard()
        report = recover_stock_home(runner, dev.serial, confirm=CONFIRM_PHRASE)
        self.assertTrue(report.ok, [s for s in report.steps if not s.ok])
        self.assertEqual(dev.packages, {})
        self.assertNotIn(STOCK_HOME_PACKAGE, dev.disabled)
        titles = [s.title for s in report.steps]
        self.assertTrue(any("uninstall" in t for t in titles))
        self.assertTrue(any("re-enable" in t for t in titles))
        # Conservative: nothing but our packages was uninstalled and no home activity was guessed.
        for _s, args in runner.calls:
            self.assertNotIn("set-home-activity", args)
            if args[:1] == ("uninstall",):
                self.assertIn(args[1], (HOME_PACKAGE, QUI_PACKAGE, MONITOR_PACKAGE))

    def test_recovery_leaves_stock_home_alone_when_enabled(self):
        dev = quest2()
        runner = guarded(dev)
        recover_stock_home(runner, dev.serial, confirm=CONFIRM_PHRASE)
        self.assertFalse(runner.calls_matching("enable"))


class InfoLogsSigningTests(TempCase):
    def test_device_info_parsers_and_collect(self):
        props = parse_getprop("[ro.product.model]: [Quest 2]\nro.build.version.sdk=32\n")
        self.assertEqual(props["ro.product.model"], "Quest 2")
        self.assertEqual(props["ro.build.version.sdk"], "32")
        bat = parse_battery("  level: 80\n  status: 2\n  temperature: 310\n")
        self.assertTrue(bat.level == 80 and bat.temperature_c == 31.0)
        storage = parse_df("Filesystem Size Used Avail Use% Mounted on\n/dev 110G 40G 70G 37% /data\n")
        self.assertEqual(storage[0].available, "70G")
        dev = quest2()
        info = collect_device_info(guarded(dev), dev.serial)
        self.assertEqual(info.kind, "quest2")
        self.assertEqual(info.battery.level, 80)
        self.assertTrue(info.packages[HOME_PACKAGE].installed)
        self.assertEqual(info.packages[HOME_PACKAGE].version_name, "0.3.0")

    def test_logs_pull_per_package(self):
        dev = quest2()
        dev.files[f"{teamlink_remote_dir(HOME_PACKAGE)}/status.json"] = b'{"screen":"home"}'
        dev.files[f"{teamlink_remote_dir(QUI_PACKAGE)}/events.log"] = b"ok\n"
        pull = collect_logs(guarded(dev), dev.serial, dest_root=self.home / "device-logs",
                            packages=(HOME_PACKAGE, QUI_PACKAGE))
        self.assertTrue(pull.folder.is_dir())
        names = {p.name for p in pull.files}
        self.assertIn("status.json", names)
        self.assertIn("events.log", names)
        self.assertIn("logcat-filtered.txt", names)
        self.assertFalse(any("monitor" in str(p) for p in pull.files))
        self.assertEqual(pull.folder.parent, self.home / "device-logs")

    def test_signing_mismatch(self):
        self.assertEqual(parse_signing_digests("  SHA-256 digest: " + "ab" * 32 + "\n"), ["ab" * 32])
        dev = FakeDevice("Q2", packages={HOME_PACKAGE: FakePackage(3, "0.3.0", signing_sha256="aa" * 32),
                                         MONITOR_PACKAGE: FakePackage(1, "0.1.0", signing_sha256="bb" * 32)})
        report = compare_installed_signatures(guarded(dev), "Q2")
        self.assertTrue(report.mismatch)
        self.assertIn("same", report.message.lower())


if __name__ == "__main__":
    unittest.main()
