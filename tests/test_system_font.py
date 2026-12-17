"""The "system" font choice on each platform. Fake data only; nothing here ran on a Mac."""

import os

import pytest

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

from PySide6.QtGui import QFontDatabase  # noqa: E402
from PySide6.QtWidgets import QApplication  # noqa: E402

from smartclip.settings import FONT_CHOICES  # noqa: E402
from smartclip.ui import settings_dialog, typeface  # noqa: E402


@pytest.fixture(scope="module")
def qapp() -> QApplication:
    return QApplication.instance() or QApplication([])


@pytest.mark.windows_only
def test_windows_is_unchanged(qapp) -> None:
    assert typeface.system_family() == "Segoe UI"
    assert typeface.system_label() == "Windows default (Segoe UI)"
    assert settings_dialog.FONT_LABELS["system"] == "Windows default (Segoe UI)"
    assert typeface.app_font("system").families() == ["Segoe UI"]
    assert typeface.app_font("plex").families()[0] == "IBM Plex Serif"


def test_mac_label_and_family(qapp) -> None:
    assert typeface.system_label(is_windows=False, is_macos=True) == "macOS default (San Francisco)"
    asked = QFontDatabase.systemFont(QFontDatabase.SystemFont.GeneralFont).family()
    assert typeface.system_family(is_windows=False, is_macos=True) == asked != ""


def test_other_systems_get_a_neutral_label(qapp) -> None:
    assert typeface.system_label(is_windows=False, is_macos=False) == "System default"


def test_fallback_when_qt_gives_no_family(qapp, monkeypatch: pytest.MonkeyPatch) -> None:
    class Empty:
        def family(self) -> str:
            return ""

    monkeypatch.setattr(QFontDatabase, "systemFont", staticmethod(lambda _kind: Empty()))
    assert typeface.system_family(is_windows=False, is_macos=True) == "Helvetica Neue"
    assert typeface.system_family(is_windows=False, is_macos=False) == "sans-serif"
    assert typeface.system_family(is_windows=True) == "Segoe UI"  # never asks Qt


def test_saved_value_is_the_same_on_every_system() -> None:
    assert "system" in FONT_CHOICES
    assert set(settings_dialog.FONT_LABELS) == set(FONT_CHOICES)
