# Copyright 2026 QDisplay contributors
# SPDX-License-Identifier: Apache-2.0
import json
import unittest

import testutil  # noqa: F401
from testutil import TempCase, guarded, quest2, settings_doc, write_json
from qdisplay_core.constants import (
    EXPORT_SETTINGS_ACTION,
    HOME_PACKAGE,
    IMPORT_SETTINGS_ACTION,
    QUI_PACKAGE,
    SETTINGS_FORMAT,
    SETTINGS_IMPORT_REMOTE_PATH,
    app_files_dir,
)
from qdisplay_core.settings import (
    CONFIRM_ON_HEADSET,
    SettingsError,
    SettingsStore,
    is_secret_key,
    prefs_xml_to_settings,
    strip_secrets,
)


class SettingsTests(TempCase):
    def test_secret_key_detection(self):
        for k in ("monitor.pairing_token", "pairingKey", "wifi_password", "host_credentials", "api_key"):
            self.assertTrue(is_secret_key(k), k)
        for k in ("display.theme", "tokens_reload", "theme_tokens"):
            self.assertFalse(is_secret_key(k), k)

    def test_strip_secrets_nested(self):
        cleaned, dropped = strip_secrets({
            "_format": SETTINGS_FORMAT, "display.theme": "Dark", "monitor.pairing_token": "SHOULD_NEVER_LEAVE",
            "homes": [{"id": "a", "secret": "nope", "name": "Room"}],
        })
        self.assertEqual(cleaned["display.theme"], "Dark")
        self.assertNotIn("monitor.pairing_token", cleaned)
        self.assertEqual(cleaned["homes"][0]["name"], "Room")
        self.assertNotIn("secret", cleaned["homes"][0])
        self.assertTrue(any("pairing" in k for k in dropped))

    def test_backup_broadcast_then_pull(self):
        dev = quest2()
        dev.files["__export_payload__"] = json.dumps(
            settings_doc(**{"monitor.pairing_token": "SECRET-VALUE", "display.theme": "Light"})).encode()
        runner = guarded(dev)
        result = SettingsStore(runner, backup_dir=self.home / "settings-backups").backup(dev.serial)
        self.assertTrue(result.ok)
        self.assertEqual(result.source, "export-broadcast")
        text = result.path.read_text()
        self.assertEqual(json.loads(text)["display.theme"], "Light")
        self.assertNotIn("SECRET-VALUE", text)
        self.assertNotIn("monitor.pairing_token", text)
        self.assertTrue(runner.calls_matching("broadcast", EXPORT_SETTINGS_ACTION))
        self.assertTrue(any("-p" in c[1] and HOME_PACKAGE in c[1] for c in runner.calls))

    def test_backup_falls_back_to_legacy_export(self):
        dev = quest2()
        dev.files[f"{app_files_dir(HOME_PACKAGE)}/qdisplay-settings.json"] = json.dumps(settings_doc()).encode()
        result = SettingsStore(guarded(dev), backup_dir=self.tmp / "b").backup(dev.serial)
        self.assertEqual((result.ok, result.source), (True, "legacy-export-file"))

    def test_backup_run_as_fallback(self):
        dev = quest2()
        dev.files["shared_prefs/qdisplay.xml"] = b"""<?xml version='1.0' encoding='utf-8' standalone='yes' ?>
<map>
  <string name="display.theme">Midnight</string>
  <string name="pairing_token">nope</string>
  <int name="rev" value="4" />
</map>
"""
        result = SettingsStore(guarded(dev), backup_dir=self.tmp / "b").backup(dev.serial)
        self.assertEqual((result.ok, result.source), (True, "run-as"))
        self.assertEqual(result.payload["display.theme"], "Midnight")
        self.assertNotIn("pairing_token", result.payload)
        self.assertNotIn("rev", result.payload)

    def test_restore_stages_and_asks_for_headset_confirm(self):
        dev = quest2()
        src = write_json(self.tmp / "in.json", settings_doc(**{"api_key": "xyz", "display.accent": "Teal"}))
        runner = guarded(dev)
        result = SettingsStore(runner, backup_dir=self.tmp / "b").restore(dev.serial, src)
        self.assertTrue(result.ok)
        self.assertIn("confirm", result.message.lower())
        self.assertIn("headset", result.message.lower())
        staged = dev.files[SETTINGS_IMPORT_REMOTE_PATH].decode()
        self.assertEqual(json.loads(staged)["display.accent"], "Teal")
        self.assertNotIn("api_key", staged)
        self.assertNotIn("xyz", staged)
        self.assertTrue(runner.calls_matching("broadcast", IMPORT_SETTINGS_ACTION))
        self.assertTrue(runner.calls_matching("push", SETTINGS_IMPORT_REMOTE_PATH))
        self.assertTrue(CONFIRM_ON_HEADSET)

    def test_package_is_configurable(self):
        dev = quest2()
        dev.files["__export_payload__"] = json.dumps(settings_doc()).encode()
        runner = guarded(dev)
        store = SettingsStore(runner, backup_dir=self.tmp / "b", package=QUI_PACKAGE)
        self.assertTrue(store.backup(dev.serial).ok)
        self.assertTrue(any(QUI_PACKAGE in c[1] and "broadcast" in c[1] for c in runner.calls))
        self.assertEqual(store.export_remote, f"{app_files_dir(QUI_PACKAGE)}/settings-export.json")

    def test_rejects_non_settings_file(self):
        src = write_json(self.tmp / "nope.json", {"hello": "world"})
        with self.assertRaises(SettingsError):
            SettingsStore(guarded(quest2()), backup_dir=self.tmp / "b").restore("Q2DEV0001", src)

    def test_prefs_xml_to_settings(self):
        doc = prefs_xml_to_settings("<map><string name='display.theme'>Dark</string><int name='rev' value='2'/></map>",
                                    app_version="0.3.0")
        self.assertEqual(doc["_format"], SETTINGS_FORMAT)
        self.assertEqual(doc["display.theme"], "Dark")
        self.assertNotIn("rev", doc)


if __name__ == "__main__":
    unittest.main()
