"""The package imports on a system that is not Windows (macOS port, stage 1).

This only proves the modules can be imported and the pure parts work when the
Windows-only libraries are missing. It does not prove anything works on macOS:
nothing on macOS has been written or run yet.
"""

import os
import subprocess
import sys
import textwrap

import pytest

_PROGRAM = textwrap.dedent(
    """
    import sys

    import ctypes  # noqa: F401  (load before the platform name is changed)
    from PySide6 import QtCore, QtWidgets  # noqa: F401

    # Pretend to be another system and make every Windows library unimportable.
    sys.platform = "darwin"
    for name in ("win32api", "win32clipboard", "win32con", "win32gui", "win32process",
                 "win32crypt", "win32event", "win32com", "pywintypes", "winerror", "winreg"):
        sys.modules[name] = None

    from smartclip import (copyback, dpapi, gate, hotkeys, listener, osapi,
                           sourceapp)
    from smartclip.ui import capture_guard

    assert not osapi.IS_WINDOWS and osapi.IS_MACOS
    assert hotkeys.parse_hotkey("Ctrl+Alt+S").modifiers == 3
    try:
        dpapi.protect(b"x")
    except dpapi.DpapiError:
        pass
    else:
        raise SystemExit("dpapi should refuse on another system")
    assert capture_guard.exclude_from_capture(1) == capture_guard.WDA_NONE
    print("ok")
    """
)


def test_modules_import_without_windows_libraries() -> None:
    result = subprocess.run(
        [sys.executable, "-I", "-c", _PROGRAM],
        capture_output=True,
        text=True,
        env={**os.environ, "PYTHONPATH": "src", "QT_QPA_PLATFORM": "offscreen"},
        timeout=60,
    )
    assert result.returncode == 0, result.stderr[-1500:]
    assert result.stdout.strip() == "ok"


@pytest.mark.windows_only
def test_hotkey_constants_match_win32con() -> None:
    import win32con

    from smartclip import hotkeys, listener

    assert hotkeys._MODIFIERS == {
        "ctrl": win32con.MOD_CONTROL,
        "alt": win32con.MOD_ALT,
        "shift": win32con.MOD_SHIFT,
        "win": win32con.MOD_WIN,
    }
    assert hotkeys._VK_F1 == win32con.VK_F1
    assert listener.WM_APP == win32con.WM_APP
