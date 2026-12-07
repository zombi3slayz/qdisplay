# Copyright 2026 QDisplay contributors
# SPDX-License-Identifier: Apache-2.0
import unittest

import testutil  # noqa: F401
from qdisplay_core.adb.devices import DeviceState, classify_headset, list_devices, parse_devices, require_usable
from qdisplay_core.adb.runner import AdbError
from qdisplay_core.fake import FakeAdbRunner, FakeDevice


class DeviceTests(unittest.TestCase):
    def test_parse_devices_states_and_kinds(self):
        text = """List of devices attached
Q2DEV0001 device product:hollywood model:Quest_2 device:hollywood transport_id:1
Q3PROT001 device product:eureka model:Quest_3 device:eureka transport_id:2
XXXX unauthorized usb:2-1
YYYY offline
"""
        devs = parse_devices(text)
        self.assertEqual(len(devs), 4)
        self.assertTrue(devs[0].kind == "quest2" and devs[0].usable and not devs[0].protected)
        self.assertTrue(devs[1].kind == "quest3" and devs[1].protected)
        self.assertIs(devs[2].state, DeviceState.UNAUTHORIZED)
        self.assertFalse(devs[2].usable)
        self.assertIs(devs[3].state, DeviceState.OFFLINE)

    def test_classify_quest3s_before_quest3(self):
        self.assertEqual(classify_headset(model="Quest 3S"), "quest3s")
        self.assertEqual(classify_headset(model="Quest 3"), "quest3")
        self.assertEqual(classify_headset(device="hollywood"), "quest2")
        self.assertEqual(classify_headset(device="seacliff", model="Quest Pro"), "questpro")
        self.assertEqual(classify_headset(model="Pixel 7"), "other")

    def test_list_devices_uses_runner(self):
        runner = FakeAdbRunner([FakeDevice("Q2DEV0001"),
                                FakeDevice("deadbeef", state="unauthorized", model="", product="", device="")])
        devs = list_devices(runner)
        self.assertEqual([d.serial for d in devs], ["Q2DEV0001", "deadbeef"])
        self.assertIs(devs[1].state, DeviceState.UNAUTHORIZED)

    def test_require_usable_single_and_multiple(self):
        devs = list_devices(FakeAdbRunner([FakeDevice("A"), FakeDevice("B", model="Quest_2")]))
        with self.assertRaisesRegex(AdbError, "multiple"):
            require_usable(devs)
        self.assertEqual(require_usable(devs, "B").serial, "B")

    def test_require_usable_refuses_protected_when_mutating(self):
        devs = list_devices(FakeAdbRunner([FakeDevice("Q3", model="Quest_3", product="eureka", device="eureka")]))
        with self.assertRaisesRegex(AdbError, "protected"):
            require_usable(devs, mutating=True)
        self.assertEqual(require_usable(devs, mutating=False).serial, "Q3")
        self.assertEqual(require_usable(devs, mutating=True, allow_protected=True).serial, "Q3")

    def test_require_usable_unauthorized_message(self):
        with self.assertRaisesRegex(AdbError, "unauthorized"):
            require_usable(list_devices(FakeAdbRunner([FakeDevice("X", state="unauthorized")])))


if __name__ == "__main__":
    unittest.main()
