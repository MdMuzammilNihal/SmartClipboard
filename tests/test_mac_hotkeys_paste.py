"""macOS hotkey and paste logic, tested with fakes on Windows. Proves nothing about a Mac."""

import os
from datetime import datetime, timedelta, timezone

import pytest

from smartclip import config
from smartclip.mac import hotkeys as mh
from smartclip.mac.paste import MacPasteApi

# --- hotkey parsing -----------------------------------------------------------


def test_config_hotkeys_parse_on_mac() -> None:
    open_window = mh.parse_hotkey(config.HOTKEY_OPEN_WINDOW)  # Ctrl+Alt+V
    assert open_window == mh.MacHotkey(mh.MOD_CONTROL | mh.MOD_OPTION, 9)
    assert mh.parse_hotkey(config.HOTKEY_PAUSE).key_code == 35  # P
    assert mh.parse_hotkey(config.HOTKEY_MARK_SECRET).key_code == 1  # S
    assert mh.parse_hotkey(config.HOTKEY_FORCE_SAVE).key_code == 3  # F


def test_modifier_names_and_case() -> None:
    assert mh.parse_hotkey("cmd+shift+F5") == mh.MacHotkey(mh.MOD_COMMAND | mh.MOD_SHIFT, 96)
    assert mh.parse_hotkey("Win+1").modifiers == mh.MOD_COMMAND
    assert mh.parse_hotkey("Control+Option+0").modifiers == mh.MOD_CONTROL | mh.MOD_OPTION


@pytest.mark.parametrize(
    "text", ["", "V", "Ctrl+", "Ctrl+Ctrl+V", "Hyper+V", "Ctrl+Alt+Enter", "Ctrl+F21", "Ctrl+Alt+"]
)
def test_bad_hotkeys_are_refused(text: str) -> None:
    with pytest.raises(mh.HotkeyError):
        mh.parse_hotkey(text)


def test_key_code_table_is_unique_and_complete() -> None:
    codes = list(mh._KEY_CODES.values()) + list(mh._F_KEY_CODES.values())
    assert len(codes) == len(set(codes))
    assert set(mh._KEY_CODES) == set("abcdefghijklmnopqrstuvwxyz0123456789")
    assert set(mh._F_KEY_CODES) == set(range(1, 21))


# --- hotkey listener ----------------------------------------------------------


class FakeHotkeyBackend:
    def __init__(self, refuse: set[int] | None = None) -> None:
        self.registered: dict[int, object] = {}
        self.refuse = refuse or set()
        self.closed = False

    def register(self, hotkey, on_press) -> bool:
        if hotkey.key_code in self.refuse:
            return False
        self.registered[hotkey.key_code] = on_press
        return True

    def close(self) -> None:
        self.closed = True
        self.registered.clear()


def test_listener_registers_runs_callbacks_and_stops() -> None:
    hits: list[str] = []
    backend = FakeHotkeyBackend()
    listener = mh.MacHotkeyListener(
        {
            "open_window": (mh.parse_hotkey("Ctrl+Alt+V"), lambda: hits.append("open")),
            "pause": (mh.parse_hotkey("Ctrl+Alt+P"), lambda: hits.append("pause")),
        },
        backend,
    )
    assert listener.start() == []
    assert listener.is_running
    backend.registered[9]()
    backend.registered[35]()
    assert hits == ["open", "pause"]
    listener.stop()
    assert backend.closed and not listener.is_running


def test_listener_reports_taken_hotkeys_and_keeps_the_rest() -> None:
    backend = FakeHotkeyBackend(refuse={35})
    listener = mh.MacHotkeyListener(
        {
            "open_window": (mh.parse_hotkey("Ctrl+Alt+V"), lambda: None),
            "pause": (mh.parse_hotkey("Ctrl+Alt+P"), lambda: None),
        },
        backend,
    )
    assert listener.start() == ["pause"]
    assert 9 in backend.registered


def test_a_failing_callback_does_not_escape_or_leak(caplog: pytest.LogCaptureFixture) -> None:
    def boom() -> None:
        raise ValueError("FAKE-SECRET-IN-MESSAGE")

    backend = FakeHotkeyBackend()
    mh.MacHotkeyListener({"x": (mh.parse_hotkey("Ctrl+Alt+V"), boom)}, backend).start()
    backend.registered[9]()  # must not raise
    assert "FAKE-SECRET-IN-MESSAGE" not in caplog.text


def test_listener_cannot_start_twice() -> None:
    listener = mh.MacHotkeyListener({}, FakeHotkeyBackend())
    listener.start()
    with pytest.raises(RuntimeError):
        listener.start()


# --- paste ----------------------------------------------------------------------

pytest.importorskip("PySide6")
os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

from PySide6.QtWidgets import QApplication  # noqa: E402

from smartclip.ui.paste import PASTE_TIMEOUT, Paster  # noqa: E402

EDITOR, OWN, CHAT = 101, 202, 303
START = datetime(2026, 12, 17, 12, 0, tzinfo=timezone.utc)


class FakePasteBackend:
    def __init__(self) -> None:
        self.front: int | None = EDITOR
        self.running = {EDITOR, OWN, CHAT}
        self.count = 10
        self.held = False
        self.trusted = True
        self.sent = 0
        self.activated: list[int] = []
        self.honour_focus = True

    def frontmost_pid(self):
        return self.front

    def app_running(self, pid):
        return pid in self.running

    def request_accessibility(self):
        self.prompted = True

    def activate(self, pid):
        self.activated.append(pid)
        if self.honour_focus:
            self.front = pid

    def change_count(self):
        return self.count

    def modifier_down(self):
        return self.held

    def post_command_v(self):
        self.sent += 1

    def accessibility_granted(self):
        return self.trusted


class Clock:
    def __init__(self) -> None:
        self.now = START

    def __call__(self) -> datetime:
        return self.now


@pytest.fixture(scope="module")
def qapp() -> QApplication:
    return QApplication.instance() or QApplication([])


@pytest.fixture
def backend() -> FakePasteBackend:
    return FakePasteBackend()


@pytest.fixture
def clock() -> Clock:
    return Clock()


@pytest.fixture
def paster(qapp, backend, clock) -> Paster:
    return Paster(api=MacPasteApi(backend, own_pid=OWN), now=clock)


def copy_back(backend: FakePasteBackend):
    def copy() -> bool:
        backend.count += 1
        return True

    return copy


def test_api_maps_the_questions(backend) -> None:
    api = MacPasteApi(backend, own_pid=OWN)
    assert api.foreground_window() == EDITOR
    backend.front = None
    assert api.foreground_window() == 0
    assert api.is_own_window(OWN) and not api.is_own_window(EDITOR)
    assert api.window_exists(CHAT) and not api.window_exists(999) and not api.window_exists(0)


def test_paste_sent_to_the_remembered_app(paster, backend) -> None:
    paster.remember()
    backend.front = OWN  # our window took the focus
    assert paster.paste(copy_back(backend))
    assert backend.activated == [EDITOR]
    paster.step()
    assert backend.sent == 1 and not paster.pending


def test_own_window_is_never_the_target(paster, backend) -> None:
    backend.front = OWN
    paster.remember()
    paster.paste(copy_back(backend))
    assert backend.sent == 0 and backend.activated == []


def test_nothing_pasted_into_a_different_app(paster, backend, clock) -> None:
    paster.remember()
    backend.honour_focus = False
    backend.front = CHAT  # another app is in front, our request is ignored
    paster.paste(copy_back(backend))
    paster.step()
    clock.now += PASTE_TIMEOUT + timedelta(milliseconds=1)
    paster.step()
    assert backend.sent == 0


def test_held_modifier_blocks_the_paste(paster, backend, clock) -> None:
    paster.remember()
    backend.held = True
    paster.paste(copy_back(backend))
    paster.step()
    assert backend.sent == 0
    clock.now += PASTE_TIMEOUT + timedelta(milliseconds=1)
    paster.step()
    assert backend.sent == 0
    assert not paster.pending


def test_without_the_permission_nothing_is_sent(paster, backend) -> None:
    backend.trusted = False
    paster.remember()
    paster.paste(copy_back(backend))
    paster.step()
    assert backend.sent == 0 and backend.prompted and backend.activated == []
    assert MacPasteApi(backend, own_pid=OWN).permission_granted() is False


def test_copy_only_callback_when_target_is_gone(paster, backend) -> None:
    told: list[bool] = []
    paster.on_copy_only = lambda: told.append(True)
    paster.remember()
    backend.running.discard(EDITOR)
    paster.paste(copy_back(backend))
    assert told == [True] and backend.sent == 0
