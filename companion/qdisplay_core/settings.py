# Copyright 2026 QDisplay contributors
# SPDX-License-Identifier: Apache-2.0
"""Back up and restore the home app's settings (and later, homes).

Companion path (v0.4 design; see quest-qui-notes/settings-bridge.md):

* ``EXPORT_SETTINGS`` (package-scoped broadcast) tells the home app to write
  ``files/settings-export.json`` (settings plus homes, all non-secret) into
  its external files directory. The companion then ``adb pull``s that file.
* ``IMPORT_SETTINGS`` only *stages* a file the companion has pushed to
  ``files/import/settings.json``. The headset applies it after the wearer
  confirms in the headset UI. Restore messages always say "confirm on headset".
* The package whose external dir is used is configurable (default: the home
  app). Q-UI and Monitor have their own ``.../files/`` trees as well.

Fallbacks for current (v0.3) builds that do not yet ship the receivers:

* Pull the older in-app export ``qdisplay-settings.json`` if present.
* On a debuggable build, ``run-as`` may be able to read
  ``shared_prefs/qdisplay.xml``. We never write SharedPreferences via run-as.

``android:allowBackup="false"``, so ``adb backup`` is not used.

Secret-like keys (pairing tokens, passwords, private keys, …) are stripped
on both backup and restore and are never written to disk or pushed.
"""

from __future__ import annotations

import json
import re
import xml.etree.ElementTree as ET
from dataclasses import dataclass, field
from pathlib import Path

from qdisplay_core.constants import (
    EXPORT_SETTINGS_ACTION,
    HOME_PACKAGE,
    IMPORT_SETTINGS_ACTION,
    SECRET_KEY_MARKERS,
    SETTINGS_EXPORT_REMOTE_NAME,
    SETTINGS_FORMAT,
    SETTINGS_IMPORT_REMOTE_NAME,
    SETTINGS_REMOTE_PATH,
    SHARED_PREFS_REMOTE,
    THEME_TOKENS_REMOTE_PATH,
    app_files_dir,
)
from qdisplay_core.paths import ensure_dir, settings_backup_dir, timestamp_label

CONFIRM_ON_HEADSET = (
    "Staged on the headset. Confirm the import on the headset to apply it. "
    "Nothing is applied until that confirmation."
)

_SECRET_RE = re.compile(
    "|".join(re.escape(m) for m in SECRET_KEY_MARKERS),
    re.IGNORECASE,
)


@dataclass
class SettingsResult:
    ok: bool
    path: Path | None
    source: str
    message: str
    payload: dict | None = None
    stripped_keys: list[str] = field(default_factory=list)


class SettingsError(RuntimeError):
    pass


def is_secret_key(key: str) -> bool:
    """True for pairing tokens, passwords, credentials, and similar fields."""
    if not key:
        return False
    compact = key.replace("-", "_")
    if _SECRET_RE.search(compact):
        # Avoid treating "token" inside "tokens_reload" / "theme_tokens filename"
        # as a secret *file* name — still treat keys named "token" or
        # "pairing_token" as secrets. "theme_tokens" is a palette file, not a
        # credential; exclude it and similar UI names.
        lowered = compact.lower()
        if lowered in {"tokens_reload", "theme_tokens"} or lowered.endswith(".theme_tokens"):
            return False
        if "theme_tokens" in lowered and "token" not in lowered.replace("theme_tokens", ""):
            return False
        return True
    return False


def strip_secrets(obj: object, *, prefix: str = "") -> tuple[object, list[str]]:
    """Return a copy of ``obj`` with secret-like keys removed, plus the paths dropped."""
    dropped: list[str] = []
    if isinstance(obj, dict):
        out: dict = {}
        for k, v in obj.items():
            path = f"{prefix}.{k}" if prefix else str(k)
            if is_secret_key(str(k)):
                dropped.append(path)
                continue
            cleaned, sub = strip_secrets(v, prefix=path)
            dropped.extend(sub)
            out[k] = cleaned
        return out, dropped
    if isinstance(obj, list):
        out_list = []
        for i, item in enumerate(obj):
            cleaned, sub = strip_secrets(item, prefix=f"{prefix}[{i}]")
            dropped.extend(sub)
            out_list.append(cleaned)
        return out_list, dropped
    return obj, dropped


def is_settings_doc(obj: object) -> bool:
    if not isinstance(obj, dict):
        return False
    fmt = obj.get("_format")
    # v0.3 export, or a v0.4 bundle that still uses that format (plus homes).
    if fmt == SETTINGS_FORMAT:
        return True
    # A bundle with settings and/or homes is acceptable even if _format is
    # added later; require at least a format marker or known top-level keys.
    if fmt in {"qdisplay-settings-export", "qdisplay-export"}:
        return True
    return False


def load_settings_file(path: Path) -> dict:
    try:
        obj = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError) as exc:
        raise SettingsError(f"cannot read settings file {path}: {exc}") from exc
    if not is_settings_doc(obj):
        raise SettingsError(
            f"{path} is not a QDisplay settings export "
            f"(expected _format={SETTINGS_FORMAT!r} or qdisplay-settings-export)"
        )
    return obj


def prefs_xml_to_settings(xml_text: str, app_version: str = "") -> dict:
    """Convert a SharedPreferences XML dump into a qdisplay-settings document."""
    try:
        root = ET.fromstring(xml_text)
    except ET.ParseError as exc:
        raise SettingsError(f"shared_prefs XML is not well-formed: {exc}") from exc
    out: dict = {"_format": SETTINGS_FORMAT}
    if app_version:
        out["_appVersion"] = app_version
    for child in list(root):
        name = child.attrib.get("name")
        if not name or name == "rev" or name.startswith("_"):
            continue
        tag = child.tag
        if tag == "string":
            out[name] = child.text or ""
        elif tag == "int":
            out[name] = int(child.attrib.get("value", "0"))
        elif tag == "long":
            out[name] = int(child.attrib.get("value", "0"))
        elif tag == "boolean":
            out[name] = child.attrib.get("value", "false").lower() == "true"
        elif tag == "float":
            out[name] = float(child.attrib.get("value", "0"))
        else:
            out[name] = child.attrib.get("value", child.text or "")
    return out


def _broadcast(runner, serial: str, package: str, action: str):
    return runner.run(
        ["shell", "am", "broadcast", "-p", package, "-a", action],
        serial=serial,
        timeout=30,
    )


class SettingsStore:
    def __init__(
        self,
        runner,
        *,
        backup_dir: Path | None = None,
        package: str = HOME_PACKAGE,
        export_name: str = SETTINGS_EXPORT_REMOTE_NAME,
        import_name: str = SETTINGS_IMPORT_REMOTE_NAME,
        legacy_export_name: str = "qdisplay-settings.json",
    ):
        self.runner = runner
        self.backup_dir = Path(backup_dir) if backup_dir else settings_backup_dir()
        self.package = package
        self.export_name = export_name
        self.import_name = import_name
        self.legacy_export_name = legacy_export_name

    @property
    def files_dir(self) -> str:
        return app_files_dir(self.package)

    @property
    def export_remote(self) -> str:
        return f"{self.files_dir}/{self.export_name}"

    @property
    def import_remote(self) -> str:
        return f"{self.files_dir}/{self.import_name}"

    @property
    def legacy_remote(self) -> str:
        if self.package == HOME_PACKAGE:
            return SETTINGS_REMOTE_PATH
        return f"{self.files_dir}/{self.legacy_export_name}"

    def backup(self, serial: str, dest: Path | None = None) -> SettingsResult:
        ensure_dir(self.backup_dir)
        dest = Path(dest) if dest else (self.backup_dir / f"qdisplay-settings-{timestamp_label()}.json")
        dest.parent.mkdir(parents=True, exist_ok=True)

        # Preferred: ask the home app to write a fresh, non-secret export.
        broadcast = _broadcast(self.runner, serial, self.package, EXPORT_SETTINGS_ACTION)
        export_file = dest.with_suffix(".pull.json")
        pulled = self._pull(serial, self.export_remote, export_file)
        if pulled:
            return self._save_pulled(export_file, dest, source="export-broadcast")

        # v0.3 fallback: in-app "Export settings to JSON".
        pulled_legacy = self._pull(serial, self.legacy_remote, export_file)
        if pulled_legacy:
            return self._save_pulled(
                export_file,
                dest,
                source="legacy-export-file",
                extra=(
                    f"EXPORT_SETTINGS did not produce {self.export_remote} "
                    f"(broadcast exit {broadcast.returncode}); used {self.legacy_remote} instead."
                ),
            )

        xml_text = self._run_as_cat(serial)
        if xml_text:
            payload = prefs_xml_to_settings(xml_text)
            return self._write_sanitized(
                payload,
                dest,
                source="run-as",
                message=(
                    "exported JSON was missing; read shared_prefs via run-as "
                    "(debug builds only, standard debug keystore)."
                ),
            )

        hint = (
            f"No settings file at {self.export_remote} or {self.legacy_remote}, "
            "and run-as is unavailable. On the headset open QDisplay → Settings → "
            "Export settings to JSON, then retry. v0.4+ builds write the export "
            f"after the {EXPORT_SETTINGS_ACTION} broadcast."
        )
        return SettingsResult(False, None, "missing", hint)

    def restore(self, serial: str, src: Path, stage_dir: Path | None = None) -> SettingsResult:
        """Stage ``src`` (secrets stripped) on the headset. The headset applies it only after
        an in-headset confirmation; nothing is applied from here."""
        src = Path(src)
        payload = load_settings_file(src)
        cleaned, dropped = strip_secrets(payload)
        if not isinstance(cleaned, dict):
            raise SettingsError("settings payload must be a JSON object")
        staged_dir = Path(stage_dir) if stage_dir else src.parent
        staged_dir.mkdir(parents=True, exist_ok=True)
        staged = staged_dir / (src.stem + ".staged.json")
        staged.write_text(json.dumps(cleaned, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")
        # Parent dir on device: files/import/ (best effort; adb push may not create it)
        self.runner.run(["shell", "mkdir", "-p", f"{self.files_dir}/import"], serial=serial, timeout=30)
        result = self.runner.run(["push", str(staged), self.import_remote], serial=serial, timeout=60)
        text = (result.stdout + "\n" + result.stderr).strip()
        if not result.ok:
            raise SettingsError(f"adb push failed: {text or f'exit {result.returncode}'}")
        br = _broadcast(self.runner, serial, self.package, IMPORT_SETTINGS_ACTION)
        br_text = (br.stdout + "\n" + br.stderr).strip()
        extra = ""
        if dropped:
            extra = f" Stripped secret-like keys before push: {', '.join(dropped)}."
        if not br.ok:
            extra += (
                f" IMPORT_SETTINGS broadcast may not be present on this build "
                f"({br_text or f'exit {br.returncode}'}). The file is still at "
                f"{self.import_remote}; confirm on the headset (or use Settings → Import)."
            )
        return SettingsResult(
            True,
            src,
            "stage-import",
            f"Pushed to {self.import_remote}. {CONFIRM_ON_HEADSET}{extra}",
            cleaned,
            stripped_keys=dropped,
        )

    def push_theme_tokens(self, serial: str, src: Path, remote: str | None = None) -> SettingsResult:
        src = Path(src)
        if not src.is_file():
            raise SettingsError(f"theme tokens file not found: {src}")
        remote = remote or f"{self.files_dir}/theme_tokens.json"
        if remote == THEME_TOKENS_REMOTE_PATH or remote.endswith("theme_tokens.json"):
            pass
        result = self.runner.run(["push", str(src), remote], serial=serial, timeout=60)
        text = (result.stdout + "\n" + result.stderr).strip()
        if not result.ok:
            raise SettingsError(f"adb push failed: {text or f'exit {result.returncode}'}")
        return SettingsResult(
            True, src, "push", f"pushed theme tokens to {remote}. Reload them from Settings → Display."
        )

    def _save_pulled(self, pulled: Path, dest: Path, *, source: str, extra: str = "") -> SettingsResult:
        try:
            payload = load_settings_file(pulled)
        except SettingsError as exc:
            return SettingsResult(False, pulled, source, str(exc))
        result = self._write_sanitized(payload, dest, source=source, message=extra or f"pulled from the device ({source})")
        try:
            pulled.unlink()
        except OSError:
            pass
        return result

    def _write_sanitized(self, payload: dict, dest: Path, *, source: str, message: str) -> SettingsResult:
        cleaned, dropped = strip_secrets(payload)
        if not isinstance(cleaned, dict):
            raise SettingsError("settings payload must be a JSON object")
        dest.write_text(json.dumps(cleaned, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")
        note = message
        if dropped:
            note = (note + " " if note else "") + (
                "Stripped secret-like keys (never stored): " + ", ".join(dropped) + "."
            )
        return SettingsResult(True, dest, source, note or f"wrote {dest}", cleaned, stripped_keys=dropped)

    def _pull(self, serial: str, remote: str, dest: Path) -> bool:
        result = self.runner.run(["pull", remote, str(dest)], serial=serial, timeout=60)
        if not result.ok:
            return False
        return dest.is_file() and dest.stat().st_size > 0

    def _run_as_cat(self, serial: str) -> str | None:
        result = self.runner.run(
            ["shell", "run-as", self.package, "cat", SHARED_PREFS_REMOTE],
            serial=serial,
            timeout=30,
        )
        text = result.stdout
        if result.ok and "<map" in text:
            return text
        result = self.runner.run(
            ["shell", "run-as", self.package, "cat", "shared_prefs/qdisplay.xml"],
            serial=serial,
            timeout=30,
        )
        if result.ok and "<map" in result.stdout:
            return result.stdout
        return None
