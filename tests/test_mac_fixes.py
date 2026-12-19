"""Fixes from the owner's first run on a Mac (2026-12-19). Fake data only."""

import os
import plistlib
import sys

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

from datetime import datetime, timezone  # noqa: E402

from PySide6.QtGui import QFontInfo  # noqa: E402
from PySide6.QtWidgets import QApplication, QPushButton, QVBoxLayout, QWidget  # noqa: E402

from smartclip.mac import launchagent  # noqa: E402
from smartclip.labels import Label, SecretState  # noqa: E402
from smartclip.storage import ItemPayload, StoredItem  # noqa: E402
from smartclip.ui import typeface  # noqa: E402
from smartclip.ui.paste import Paster  # noqa: E402
from smartclip.ui.keys import shown, shown_global  # noqa: E402
from smartclip.ui.view_model import matches  # noqa: E402
from smartclip.ui.window import present_filters  # noqa: E402


def _item(state: SecretState) -> StoredItem:
    payload = ItemPayload(content="fake", label=Label.NOTE, secret_state=state)
    return StoredItem(id=1, created_at=datetime.now(timezone.utc), payload=payload)


def test_a_note_marked_secret_is_listed_as_secret_only() -> None:
    item = _item(SecretState.SECRET)
    assert present_filters([item]) == [SecretState.SECRET]
    assert not matches(item, "", Label.NOTE, masked=True)
    assert matches(item, "", SecretState.SECRET, masked=True)


def test_an_unsure_note_keeps_its_type_chip() -> None:
    assert present_filters([_item(SecretState.UNSURE)]) == [SecretState.UNSURE, Label.NOTE]


def test_changing_the_font_reaches_widgets_under_a_stylesheet() -> None:
    qt = QApplication.instance() or QApplication([])
    before = qt.font()
    typeface.load_bundled_fonts()
    typeface.set_app_font(qt, "plex")
    window = QWidget()
    button = QPushButton("x")
    QVBoxLayout(window).addWidget(button)
    window.setStyleSheet("QPushButton { border: 1px solid red; }")
    window.show()
    qt.processEvents()
    try:
        typeface.set_app_font(qt, "system")
        qt.processEvents()
        assert QFontInfo(button.font()).family() == QFontInfo(qt.font()).family()
    finally:
        window.close()
        qt.setFont(before)


def test_key_names_shown_on_each_system() -> None:
    assert shown("Ctrl+V", is_macos=True) == "Cmd+V"
    assert shown("Alt+1 to Alt+9", is_macos=True) == "Option+1 to Option+9"
    assert shown_global("Ctrl+Alt+V", is_macos=True) == "Control+Option+V"
    assert shown("Ctrl+V", is_macos=False) == shown_global("Ctrl+V", is_macos=False) == "Ctrl+V"


class _Api:
    def __init__(self, granted: bool) -> None:
        self.granted, self.asked, self.activated = granted, 0, []

    def permission_granted(self) -> bool:
        return self.granted

    def request_permission(self) -> None:
        self.asked += 1

    def foreground_window(self) -> int:
        return 7

    def is_own_window(self, window: int) -> bool:
        return False

    def window_exists(self, window: int) -> bool:
        return True

    def set_foreground(self, window: int) -> None:
        self.activated.append(window)

    def sequence_number(self) -> int:
        return 1


def test_without_accessibility_an_item_is_copied_and_the_owner_told_once() -> None:
    _qt = QApplication.instance() or QApplication([])
    api, told, copies = _Api(granted=False), [], []
    paster = Paster(api)
    paster.on_no_permission = lambda: told.append(1)
    paster.remember()
    for _ in range(2):
        assert paster.paste(lambda: copies.append(1) or True)
    assert (len(copies), len(told), api.asked, api.activated, paster.pending) == (2, 2, 1, [], False)


def test_with_accessibility_the_previous_app_is_brought_back() -> None:
    _qt = QApplication.instance() or QApplication([])
    api = _Api(granted=True)
    paster = Paster(api)
    paster.remember()
    assert paster.paste(lambda: True)
    assert api.activated == [7] and paster.pending and api.asked == 0


def test_start_at_login_runs_the_packaged_app_directly(monkeypatch) -> None:
    def arguments() -> list[str]:
        return plistlib.loads(launchagent.plist_bytes("/x/app"))["ProgramArguments"]

    assert arguments() == ["/x/app", "-m", "smartclip", "--background"]
    monkeypatch.setattr(sys, "frozen", True, raising=False)
    assert arguments() == ["/x/app", "--background"]
