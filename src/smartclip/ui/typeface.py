"""The bundled IBM Plex Serif font (UI plan item 11, owner's decision 2026-11-24).

The four .ttf files in ui/fonts/ come unchanged from IBM's release
@ibm/plex-serif@2.0.0 on GitHub (ibm-plex-serif.zip, fonts/complete/ttf),
downloaded on 2026-11-24. They are licensed under the SIL Open Font License
1.1 (ui/fonts/OFL.txt). They are loaded from disk at start-up; nothing is
fetched from the internet.

SHA-256 of the files as downloaded:
    IBMPlexSerif-Regular.ttf   6c490ccd38e856c674e0d163f3f40742a75058b7b935998dbfbc1745ba54e474
    IBMPlexSerif-Medium.ttf    bab252b4f84ca9e409fc39410099fb481635b25628b5687524d657853ab07ed7
    IBMPlexSerif-SemiBold.ttf  857edeaaff0f3913f4dfaf6bc0e9c89ef73e475429cf63d6a3cb5d1022a213d5
    IBMPlexSerif-Bold.ttf      5fa66833dc80adb6252c793adb555716ec10833d2b1e5b0235b68c72cd69adf0
"""

import logging
from pathlib import Path

from PySide6.QtGui import QFont, QFontDatabase
from PySide6.QtWidgets import QApplication

from smartclip.osapi import IS_MACOS, IS_WINDOWS

FONT_DIR = Path(__file__).with_name("fonts")
FONT_FILES = (
    "IBMPlexSerif-Regular.ttf",
    "IBMPlexSerif-Medium.ttf",
    "IBMPlexSerif-SemiBold.ttf",
    "IBMPlexSerif-Bold.ttf",
)
FAMILY = "IBM Plex Serif"
# Used when the bundled files are missing or fail to load.
FALLBACK_FAMILIES = ["Georgia", "serif"]
SYSTEM_FAMILY = "Segoe UI"  # the Windows system font
# macOS (NOT SEEN ON A MAC): the system font is San Francisco, which has no
# installable family name, so Qt is asked for it (system_family below). Used
# only if Qt cannot say.
MAC_FALLBACK_FAMILY = "Helvetica Neue"
# Body text in the popup: 13 px (the plan's type scale for a 380 px window).
BODY_PIXEL_SIZE = 13

_log = logging.getLogger(__name__)


def load_bundled_fonts() -> list[str]:
    """Register the bundled .ttf files with Qt; return the families loaded.

    A missing or broken file is logged by name and skipped, so the app
    still starts with the fallback fonts.
    """
    families: list[str] = []
    for name in FONT_FILES:
        font_id = QFontDatabase.addApplicationFont(str(FONT_DIR / name))
        if font_id < 0:
            _log.warning("bundled font not loaded: %s", name)
            continue
        for family in QFontDatabase.applicationFontFamilies(font_id):
            if family not in families:
                families.append(family)
    return families


def system_family(is_windows: bool = IS_WINDOWS, is_macos: bool = IS_MACOS) -> str:
    """The family the "system" choice uses: Segoe UI on Windows (unchanged),
    the platform's own UI font elsewhere."""
    if is_windows:
        return SYSTEM_FAMILY
    asked = QFontDatabase.systemFont(QFontDatabase.SystemFont.GeneralFont).family()
    if asked:
        return asked
    return MAC_FALLBACK_FAMILY if is_macos else "sans-serif"


def system_label(is_windows: bool = IS_WINDOWS, is_macos: bool = IS_MACOS) -> str:
    """How the settings panel names the "system" choice on this system."""
    if is_windows:
        return "Windows default (Segoe UI)"
    if is_macos:
        return "macOS default (San Francisco)"
    return "System default"


def app_font(choice: str = "plex") -> QFont:
    """The default font for the app's windows.

    "plex" (the default): Plex Serif, then the fallbacks. "system": the
    platform's own UI font, Segoe UI on Windows (settings choice, UI plan item 1).
    The saved value stays "system" on every system, so settings files carry over.
    """
    font = QFont()
    if choice == "system":
        font.setFamilies([system_family()])
    else:
        font.setFamilies([FAMILY, *FALLBACK_FAMILIES])
    font.setPixelSize(BODY_PIXEL_SIZE)
    return font


def set_app_font(app: QApplication, choice: str) -> None:
    """Change the font of an app that is already showing windows.

    Widgets covered by a stylesheet keep the old font after setFont() alone, so
    each window's stylesheet is applied again (owner's report, 2026-12-19).
    """
    app.setFont(app_font(choice))
    for window in app.topLevelWidgets():
        window.setStyleSheet(window.styleSheet())
