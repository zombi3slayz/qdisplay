# Copyright 2026 QDisplay contributors
# SPDX-License-Identifier: Apache-2.0
"""QDisplay PC companion: ADB device management for the headset apps.

Stdlib-only core shared by the CLI (``qdisplay_core.cli``) and the web
dashboard (``companion/app``). Nothing in this library talks to a headset
unless a caller supplies a real ADB runner; the allow-list in
``qdisplay_core.guard`` gates every command.
"""

__version__ = "0.1.0"
__author__ = "QDisplay contributors"

from qdisplay_core.constants import (
    HOME_PACKAGE,
    MONITOR_PACKAGE,
    QUI_PACKAGE,
    OUR_PACKAGES,
)

__all__ = [
    "__version__",
    "HOME_PACKAGE",
    "MONITOR_PACKAGE",
    "QUI_PACKAGE",
    "OUR_PACKAGES",
]
