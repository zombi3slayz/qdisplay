#!/usr/bin/env python3
"""Validate catalog JSON files against catalog/store-catalog.schema.json."""
from __future__ import annotations

import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
SCHEMA = ROOT / "catalog" / "store-catalog.schema.json"


def catalog_files() -> list[Path]:
    files: list[Path] = []
    for folder in (ROOT / "catalog" / "examples", ROOT / "catalog" / "apps"):
        if folder.is_dir():
            files.extend(sorted(folder.glob("*.json")))
    return files


def main() -> int:
    try:
        from jsonschema import Draft202012Validator
    except ImportError:
        print(
            "error: the 'jsonschema' package is required "
            "(pip install jsonschema)",
            file=sys.stderr,
        )
        return 2

    schema = json.loads(SCHEMA.read_text(encoding="utf-8"))
    validator = Draft202012Validator(schema)
    files = catalog_files()
    if not files:
        print("error: no catalog JSON files found", file=sys.stderr)
        return 1

    failed = 0
    for path in files:
        data = json.loads(path.read_text(encoding="utf-8"))
        errors = sorted(validator.iter_errors(data), key=lambda e: list(e.path))
        rel = path.relative_to(ROOT)
        if errors:
            failed += 1
            print(f"FAIL {rel}")
            for err in errors:
                loc = ".".join(str(p) for p in err.path) or "<root>"
                print(f"  {loc}: {err.message}")
        else:
            print(f"OK   {rel}")

    if failed:
        print(f"{failed} file(s) failed validation")
        return 1
    print(f"{len(files)} file(s) valid")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
