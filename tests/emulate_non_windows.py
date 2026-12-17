"""A pytest plugin that makes the suite behave as if it ran on a Mac, on Windows.

Use:  PYTHONPATH=tests pytest -p emulate_non_windows

It makes every Windows-only library unimportable and sets smartclip.osapi to
"macOS" before any app module is imported. Tests that need the real Windows
APIs are marked `windows_only` and are skipped; everything else must pass.
This is an emulation: it proves the portable tests do not secretly need
Windows, not that anything works on a real Mac.
"""

import sys

from smartclip import osapi

_BLOCKED = (
    "win32api", "win32clipboard", "win32con", "win32gui", "win32process",
    "win32crypt", "win32event", "win32com", "pywintypes", "winerror", "winrt",
)  # fmt: skip

osapi.IS_WINDOWS = False
osapi.IS_MACOS = True
for _name in _BLOCKED:
    sys.modules[_name] = None  # type: ignore[assignment]  # makes `import name` fail
