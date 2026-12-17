"""Icons drawn in code (ui/icons.py), used off Windows. Fake data only."""

import os
import re
from collections.abc import Iterator
from pathlib import Path

import pytest

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

from PySide6.QtCore import QRectF  # noqa: E402
from PySide6.QtGui import QColor, QImage, QPainter  # noqa: E402
from PySide6.QtWidgets import QApplication  # noqa: E402

from smartclip.ui import icons, theme  # noqa: E402
from smartclip.ui import window as window_module  # noqa: E402
from smartclip.ui.window import SearchWindow  # noqa: E402
from test_window import Clock, FakeBackend  # noqa: E402


@pytest.fixture(scope="module")
def qapp() -> QApplication:
    return QApplication.instance() or QApplication([])


def drawn(name: str, side: int = 32) -> QImage:
    image = QImage(side, side, QImage.Format.Format_ARGB32)
    image.fill(QColor(0, 0, 0, 0))
    painter = QPainter(image)
    icons.paint(painter, name, QRectF(0, 0, side, side), QColor("#112233"))
    painter.end()
    return image


def ink(image: QImage) -> int:
    return sum(
        1 for x in range(image.width()) for y in range(image.height())
        if image.pixelColor(x, y).alpha() > 40
    )


@pytest.mark.windows_only
def test_use_drawn_is_off_on_windows() -> None:
    assert icons.USE_DRAWN is False  # the Windows window keeps its icon fonts


@pytest.mark.parametrize("name", icons.NAMES)
def test_every_icon_draws_something_inside_its_box(qapp, name: str) -> None:
    for side in (16, 32, 64):
        image = drawn(name, side)
        assert ink(image) > side // 2, (name, side)
        # Nothing may touch the very edge of the box (no clipping).
        edge = [image.pixelColor(i, 0).alpha() + image.pixelColor(i, side - 1).alpha()
                + image.pixelColor(0, i).alpha() + image.pixelColor(side - 1, i).alpha()
                for i in range(side)]
        assert max(edge) == 0, (name, side)


def test_icons_use_the_colour_given(qapp) -> None:
    image = drawn("pin")
    seen = {(c.red(), c.green(), c.blue()) for x in range(32) for y in range(32)
            if (c := image.pixelColor(x, y)).alpha() == 255}
    assert seen == {(0x11, 0x22, 0x33)}


def test_icons_are_all_different(qapp) -> None:
    sheet = {name: bytes(drawn(name).constBits()) for name in icons.NAMES}
    assert len(set(sheet.values())) == len(icons.NAMES)


def test_every_window_glyph_has_a_drawing() -> None:
    source = Path(window_module.__file__).read_text(encoding="utf-8")
    constants = [value for name, value in vars(window_module).items() if name.startswith("_GLYPH_")]
    assert constants, "the window defines no glyph constants?"
    for glyph in constants:
        assert glyph in icons.NAME_FOR_GLYPH
    assert set(icons.NAME_FOR_GLYPH.values()) == set(icons.NAMES)
    assert len(re.findall(r"_GLYPH_\w+\s*=", source)) >= 1


def test_icon_has_normal_hover_and_disabled_images(qapp) -> None:
    from PySide6.QtGui import QIcon

    made = icons.icon("copy", QColor("#000000"), QColor("#ff0000"))
    normal = made.pixmap(16, 16, QIcon.Mode.Normal).toImage()
    hover = made.pixmap(16, 16, QIcon.Mode.Active).toImage()
    disabled = made.pixmap(16, 16, QIcon.Mode.Disabled).toImage()
    assert normal != hover and normal != disabled


# --- the window in drawn mode -------------------------------------------------


@pytest.fixture
def drawn_window(qapp, monkeypatch) -> Iterator[SearchWindow]:
    monkeypatch.setattr(icons, "USE_DRAWN", True)
    win = SearchWindow(FakeBackend(), now=Clock())
    win.show_and_focus()
    yield win
    win.hide()
    win.deleteLater()


def test_buttons_get_drawn_icons_not_font_text(drawn_window: SearchWindow) -> None:
    for button in (drawn_window.pause_button, drawn_window.settings_button,
                   drawn_window.search_clear, drawn_window.handle):
        assert not button.icon().isNull()
        assert button.text() == ""


def test_pause_icon_changes_with_the_state(drawn_window: SearchWindow) -> None:
    before = drawn_window.pause_button.icon().pixmap(16, 16).toImage()
    drawn_window.toggle_pause()
    after = drawn_window.pause_button.icon().pixmap(16, 16).toImage()
    assert before != after


def test_handle_icon_changes_when_the_bar_opens(drawn_window: SearchWindow) -> None:
    drawn_window.set_drawer(False)
    closed = drawn_window.handle.icon().pixmap(16, 16).toImage()
    drawn_window.set_drawer(True)
    opened = drawn_window.handle.icon().pixmap(16, 16).toImage()
    assert closed != opened


def test_icons_follow_the_theme(qapp, monkeypatch) -> None:
    monkeypatch.setattr(icons, "USE_DRAWN", True)
    current = {"theme": theme.LIGHT}
    win = SearchWindow(FakeBackend(), now=Clock(), current_theme=lambda: current["theme"])
    try:
        light = win.settings_button.icon().pixmap(16, 16).toImage()
        current["theme"] = theme.DARK
        win.apply_theme()
        dark = win.settings_button.icon().pixmap(16, 16).toImage()
        assert light != dark
    finally:
        win.deleteLater()


def test_cards_paint_in_drawn_mode(drawn_window: SearchWindow) -> None:
    image = drawn_window.grab().toImage()
    assert not image.isNull() and image.width() > 0
    drawn_window.list.setCurrentIndex(drawn_window.model.index(0, 0))
    drawn_window.delegate.animation_ms = 0
    drawn_window.toggle_actions_selected()  # opens the strip with its drawn buttons
    assert not drawn_window.grab().toImage().isNull()
