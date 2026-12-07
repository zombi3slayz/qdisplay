#!/usr/bin/env python3
# Copyright 2026 QDisplay contributors
# SPDX-License-Identifier: Apache-2.0
"""Command-line front end for the QDisplay companion core (same as ``python3 -m qdisplay_core``).

    python3 companion/app/qdisplay_cli.py devices
    python3 companion/app/qdisplay_cli.py install qdisplay.apk --manifest releases.json
    python3 companion/app/qdisplay_cli.py recover --confirm RECOVER

Every adb command goes through the same allow-list guard as the web dashboard.
"""
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from qdisplay_core.cli import main  # noqa: E402

if __name__ == "__main__":
    raise SystemExit(main())
