# Copyright 2026 QDisplay contributors
# SPDX-License-Identifier: Apache-2.0
import unittest

import testutil  # noqa: F401
from testutil import TempCase, guarded, quest2
from qdisplay_core.constants import (
    HOME_PACKAGE,
    MONITOR_ACTION,
    MONITOR_EXTRA_DEFAULTS,
    MONITOR_LAUNCH_COMPONENT,
    MONITOR_PACKAGE,
)
from qdisplay_core.fake import FakePackage
from qdisplay_core.guard import Unsafe, guard
from qdisplay_core.launch import (
    NOT_INSTALLED_MESSAGE,
    launch_monitor,
    monitor_installed,
    monitor_start_argv,
    normalize_monitor_source,
    resolve_monitor_extras,
)


class LaunchMonitorTests(TempCase):
    def test_starts_explicit_component_with_home_app_extras_when_installed(self):
        dev = quest2()
        dev.packages[MONITOR_PACKAGE] = FakePackage(1, "0.1.0")
        runner = guarded(dev)
        result = launch_monitor(runner, dev.serial)
        self.assertTrue(result.ok and result.installed, result.message)
        self.assertEqual(result.component, MONITOR_LAUNCH_COMPONENT)
        self.assertEqual(result.extras, MONITOR_EXTRA_DEFAULTS)
        argv = dev.last_am_start
        self.assertEqual(argv[:5], ("am", "start", "-n", MONITOR_LAUNCH_COMPONENT, "-a"))
        self.assertEqual(argv[5], MONITOR_ACTION)
        self.assertNotIn("MonitorActivity", " ".join(argv))
        self.assertNotIn(HOME_PACKAGE + "/", " ".join(argv))
        # extras are --es KEY VALUE, including values with spaces
        extras = {}
        i = 6
        while i < len(argv):
            self.assertEqual(argv[i], "--es")
            extras[argv[i + 1]] = argv[i + 2]
            i += 3
        self.assertEqual(extras, MONITOR_EXTRA_DEFAULTS)
        # every command passed the guard (including pm path / pm list)
        for _s, args in runner.calls:
            guard(list(args))

    def test_not_installed_does_not_start_anything_and_explains_why(self):
        dev = quest2()  # home only
        self.assertNotIn(MONITOR_PACKAGE, dev.packages)
        runner = guarded(dev)
        result = launch_monitor(runner, dev.serial)
        self.assertFalse(result.ok)
        self.assertFalse(result.installed)
        self.assertIn("not installed", result.message.lower())
        self.assertEqual(result.message, NOT_INSTALLED_MESSAGE)
        self.assertEqual(dev.last_am_start, ())
        self.assertFalse(any(c[1][:2] == ("am", "start") or (len(c[1]) > 1 and c[1][1:3] == ("am", "start"))
                             for c in runner.calls))
        # detection used pm path (and possibly pm list packages)
        self.assertTrue(runner.calls_matching("pm", "path"))

    def test_falls_back_to_pm_list_packages_when_pm_path_is_silent(self):
        dev = quest2()
        dev.packages[MONITOR_PACKAGE] = FakePackage(1, "0.1.0")
        runner = guarded(dev)

        def path_then_list(args, **kw):
            if list(args)[:3] == ["shell", "pm", "path"]:
                # Pretend an older firmware: no path output, but the package is listed.
                from qdisplay_core.adb.runner import AdbResult
                return AdbResult(tuple(args), 1, "", "")
            return real(args, **kw)

        real = runner.run
        runner.run = path_then_list  # type: ignore[method-assign]
        # monitor_installed should still see the package via pm list packages
        # (re-bind through a thin wrapper that still guards)
        from qdisplay_core.adb.runner import GuardedRunner

        class Wrapped:
            def run(self, args, **kw):
                guard(list(args))
                return path_then_list(args, **kw)

        self.assertTrue(monitor_installed(Wrapped(), dev.serial))

    def test_overrides_and_source_derivation(self):
        extras = resolve_monitor_extras({"monitor.source": "PC wired (USB)"})
        self.assertEqual(extras["monitor.source"], "PC wired (USB)")
        self.assertEqual(extras["source"], "usb")
        self.assertEqual(normalize_monitor_source("Ask each time"), "ask")
        self.assertEqual(normalize_monitor_source("HDMI Link"), "hdmi")
        with self.assertRaises(ValueError):
            resolve_monitor_extras({"display.theme": "Solarized"})
        with self.assertRaises(ValueError):
            resolve_monitor_extras({"evil": "1"})
        dev = quest2()
        dev.packages[MONITOR_PACKAGE] = FakePackage(1, "0.1.0")
        result = launch_monitor(guarded(dev), dev.serial, extras={"display.theme": "Light", "source": "hdmi"})
        self.assertEqual(result.extras["display.theme"], "Light")
        self.assertEqual(result.extras["source"], "hdmi")
        self.assertIn("Light", dev.last_am_start)
        self.assertIn("hdmi", dev.last_am_start)

    def test_cli_message_and_argv_match_what_the_cli_sends(self):
        dev = quest2()
        missing = launch_monitor(guarded(dev), dev.serial)
        self.assertFalse(missing.installed)
        self.assertIn("Monitor app not installed", missing.message)
        dev.packages[MONITOR_PACKAGE] = FakePackage(1, "0.1.0")
        present = launch_monitor(guarded(dev), dev.serial)
        self.assertTrue(present.ok)
        self.assertIn(MONITOR_LAUNCH_COMPONENT, " ".join(dev.last_am_start))
        guard(monitor_start_argv(MONITOR_EXTRA_DEFAULTS))


class GuardMonitorStartTests(unittest.TestCase):
    def test_explicit_launch_with_spaced_values_is_allowed(self):
        guard(monitor_start_argv(MONITOR_EXTRA_DEFAULTS))
        wired = resolve_monitor_extras({"monitor.source": "PC wired (USB)", "display.distance": "1.5 m",
                                        "display.theme": "High contrast"})
        guard(monitor_start_argv(wired))

    def test_home_placeholder_and_implicit_action_are_refused(self):
        for args in (
            ["shell", "am", "start", "-a", MONITOR_ACTION],
            ["shell", "am", "start", "-n", f"{HOME_PACKAGE}/.MonitorActivity"],
            ["shell", "am", "start", "-n", f"{HOME_PACKAGE}/.MonitorActivity", "-a", MONITOR_ACTION],
            ["shell", "am", "start", "-n", f"{MONITOR_PACKAGE}/.PanelActivity", "-a", MONITOR_ACTION],
            ["shell", "am", "start", "-n", MONITOR_LAUNCH_COMPONENT, "--ez", "foo", "true"],
            ["shell", "am", "start", "-n", MONITOR_LAUNCH_COMPONENT, "--es", "display.theme", "Solarized"],
            ["shell", "am", "start", "-n", MONITOR_LAUNCH_COMPONENT, "--es", "password", "x"],
        ):
            with self.assertRaises(Unsafe, msg=str(args)):
                guard(args)


if __name__ == "__main__":
    unittest.main()
