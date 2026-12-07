# Copyright 2026 QDisplay contributors
# SPDX-License-Identifier: Apache-2.0
import unittest

import testutil  # noqa: F401
from qdisplay_core.constants import (
    HOME_PACKAGE, MONITOR_PACKAGE, QUI_PACKAGE, EXPORT_SETTINGS_ACTION, STOCK_HOME_PACKAGE,
)
from qdisplay_core.guard import Unsafe, guard

FILES = f"/sdcard/Android/data/{HOME_PACKAGE}/files"


class GuardTests(unittest.TestCase):
    def test_new_operations_are_allowed(self):
        for args in (
            ["install", "-r", "/tmp/a.apk"], ["install", "-r", "-d", "/tmp/a.apk"],
            *(["uninstall", p] for p in (HOME_PACKAGE, QUI_PACKAGE, MONITOR_PACKAGE)),
            ["shell", "dumpsys", "package", MONITOR_PACKAGE], ["shell", "pm", "path", QUI_PACKAGE],
            ["shell", "pm", "list", "packages", "-d"], ["shell", "pm", "enable", STOCK_HOME_PACKAGE],
            ["shell", "am", "broadcast", "-p", QUI_PACKAGE, "-a", EXPORT_SETTINGS_ACTION],
            ["shell", "mkdir", "-p", f"{FILES}/import"],
            ["shell", "cmd", "package", "resolve-activity", "--brief", "-c", "android.intent.category.HOME"],
            ["shell", "cmd", "role", "remove-role-holder", "android.app.role.HOME", HOME_PACKAGE],
            ["shell", "run-as", HOME_PACKAGE, "cat", "shared_prefs/qdisplay.xml"],
            ["shell", "getprop", "ro.product.model"], ["shell", "pidof", HOME_PACKAGE], ["shell", "df", "-h"],
            ["pull", f"{FILES}/settings-export.json", "/tmp/x.json"],
            ["pull", f"{FILES}/logs/qdisplay.log", "/tmp/x.log"],
            ["pull", f"{FILES}/teamlink", "/tmp/tl"], ["pull", "/data/app/~~abc==/pkg-1/base.apk", "/tmp/b.apk"],
            ["push", "/tmp/s.json", f"{FILES}/import/settings.json"],
            ["push", "/tmp/s.json", f"{FILES}/theme_tokens.json"],
            ["bugreport", "/tmp/bug.zip"], ["reverse", "tcp:47800", "tcp:47800"],
            ["reverse", "--list"], ["reverse", "--remove", "tcp:47800"],
            ["disconnect", "192.168.1.5:5555"], ["disconnect"],
            ["logcat", "-d", "--pid", "123"],
        ):
            guard(args)

    def test_recovery_cannot_reach_other_packages_or_system_changes(self):
        for args in (
            ["uninstall", "com.oculus.vrshell"], ["uninstall", "io.github.zombi3slayz.qdisplay.evil"],
            ["uninstall", "io.github.zombi3slayz"], ["shell", "pm", "enable", "com.android.systemui"],
            ["shell", "pm", "disable-user", "com.oculus.vrshell"], ["shell", "pm", "uninstall", HOME_PACKAGE],
            ["shell", "cmd", "role", "add-role-holder", "android.app.role.HOME", HOME_PACKAGE],
            ["shell", "cmd", "role", "remove-role-holder", "android.app.role.HOME", "com.oculus.vrshell"],
            ["shell", "cmd", "package", "set-home-activity", "com.oculus.vrshell/.MainActivity"],
            ["shell", "dumpsys", "package", "com.oculus.vrshell"], ["shell", "pm", "clear", QUI_PACKAGE],
            ["shell", "pm", "path", "com.oculus.vrshell"],
        ):
            with self.assertRaises(Unsafe, msg=str(args)):
                guard(args)

    def test_dangerous_commands_stay_blocked(self):
        for args in (
            ["reboot"], ["reboot", "bootloader"], ["fastboot", "flash"], ["sideload", "x.zip"], ["root"], ["remount"],
            ["shell", "su", "-c", "id"], ["shell", "rm", "-rf", "/sdcard"], ["shell", "setprop", "a", "b"],
            ["shell", "settings", "put", "global", "x", "1"], ["shell", "dd", "if=/dev/zero"],
            ["shell", "mkdir", "-p", "/sdcard/anything"], ["shell", "mkdir", "-p", f"{FILES}/../x"],
            ["install", "/tmp/a.apk"], ["install", "-r", "/tmp/a.zip"], ["install", "-d", "/tmp/a.apk"],
            ["install", "-r", "-g", "/tmp/a.apk"], ["install", "-r", "--", "-evil.apk"],
            ["pull", "/sdcard/DCIM/x.jpg", "/tmp/x"], ["pull", "/etc/passwd", "/tmp/x"],
            ["pull", f"{FILES}/../../other/x.json", "/tmp/x"], ["pull", "/data/data/x/databases/a.db", "/tmp/x"],
            ["pull", f"{FILES}/settings-export.json"], ["pull", "/data/app/x/../../../etc/y.apk", "/tmp/x"],
            ["push", "/tmp/a.apk", "/sdcard/x.apk"], ["push", "/tmp/s.json", "/sdcard/Download/s.json"],
            ["push", "/tmp/s.txt", f"{FILES}/import/settings.json"],
            ["push", "/tmp/s.json", "/sdcard/Android/data/com.other/files/import/settings.json"],
            ["bugreport", "/tmp/x"], ["bugreport"], ["reverse", "tcp:47800", "tcp:47801"], ["reverse", "tcp:22", "tcp:22"],
            ["reverse", "localabstract:x", "tcp:47800"], ["reverse", "--remove-all"],
            ["disconnect", "-x"], ["logcat", "-f", "/sdcard/x"],
        ):
            with self.assertRaises(Unsafe, msg=str(args)):
                guard(args)


if __name__ == "__main__":
    unittest.main()
