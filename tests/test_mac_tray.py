"""The macOS menu-bar version of the tray icon (template icon), fake data only."""

import os

import pytest

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

from PySide6.QtWidgets import QApplication  # noqa: E402

from smartclip.ui import theme, tray  # noqa: E402
from smartclip.ui.tray import TrayIcon, draw_template_icon, make_icon  # noqa: E402


@pytest.fixture
def qapp() -> QApplication:
    return QApplication.instance() or QApplication([])


def pixels(size: int, paused: bool):
    image = draw_template_icon(size, paused).toImage()
    return [image.pixelColor(x, y) for x in range(size) for y in range(size)]


def test_template_icon_is_black_with_transparency_only(qapp) -> None:
    for paused in (False, True):
        colours = pixels(44, paused)
        assert any(c.alpha() > 0 for c in colours)
        assert any(c.alpha() == 0 for c in colours)
        assert all((c.red(), c.green(), c.blue()) == (0, 0, 0) for c in colours if c.alpha() > 0)


def test_paused_template_icon_differs_and_is_dimmer(qapp) -> None:
    running, paused = pixels(44, False), pixels(44, True)
    assert running != paused
    assert max(c.alpha() for c in paused) < max(c.alpha() for c in running)


def test_make_icon_template_is_a_mask_and_default_is_not(qapp) -> None:
    assert make_icon(False, template=True).isMask() is True
    assert make_icon(False).isMask() is False  # Windows icon: unchanged
    assert len(make_icon(True, template=True).availableSizes()) == len(tray.TEMPLATE_ICON_SIZES)


def test_tray_with_template_icon_still_syncs_state(qapp) -> None:
    state = {"paused": False}
    made = TrayIcon(
        lambda: state["paused"], lambda: None, lambda: None, lambda: None,
        current_theme=lambda: theme.LIGHT, available=lambda: True, template=True,
    )
    try:
        assert made.icon.toolTip() == tray.RUNNING_TIP
        state["paused"] = True
        made.sync()
        assert made.icon.toolTip() == tray.PAUSED_TIP
        assert made.pause_action.text() == tray.RESUME_TEXT
        assert not made.icon.icon().isNull()
    finally:
        made.stop()
