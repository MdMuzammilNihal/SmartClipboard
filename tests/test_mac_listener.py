"""The macOS clipboard listener with a fake pasteboard. Fake text only.

One test uses the real pasteboard and REPLACES what is on it. It runs only on
a Mac with SMARTCLIP_REAL_CLIPBOARD_TESTS=1.
"""

import os
import queue
import subprocess
from contextlib import nullcontext

import pytest

from smartclip.gate import Gate, PauseSwitch
from smartclip.mac.listener import MacClipboardListener
from smartclip.mac.pasteboard import CONCEALED_TYPE, STRING_TYPE, TRANSIENT_TYPE
from smartclip.osapi import IS_MACOS
from smartclip.settings import clean_app_name

FAKE = "fake text one"


class FakeBoard:
    def __init__(self) -> None:
        self.count = 10
        self.data: dict[str, object] = {}
        self.reads = 0
        self.on_read = lambda: None

    def copy(self, text: str | None, *markers: str) -> None:
        """Another app copies."""
        self.count += 1
        self.data = {name: b"1" for name in markers}
        if text is not None:
            self.data[STRING_TYPE] = text

    def change_count(self) -> int:
        return self.count

    def types(self) -> list[str]:
        return list(self.data)

    def string(self) -> str | None:
        self.reads += 1
        value = self.data.get(STRING_TYPE)
        self.on_read()
        return value

    def data_for_type(self, type_name: str) -> bytes | None:
        return self.data.get(type_name)

    def clear_contents(self) -> None:
        self.count += 1
        self.data = {}

    def set_string(self, text: str) -> None:
        self.data[STRING_TYPE] = text

    def set_data(self, type_name: str, data: bytes) -> None:
        self.data[type_name] = data


class Front:
    bundle_id = "com.example.editor"

    def frontmost_bundle_id(self) -> str:
        return self.bundle_id


class Rig:
    def __init__(self, gate: Gate | None = None) -> None:
        self.now = 0.0
        self.board = FakeBoard()
        self.front = Front()
        self.events: queue.Queue = queue.Queue()
        self.listener = MacClipboardListener(
            self.events,
            gate=gate or Gate(),
            backend=self.board,
            frontmost=self.front,
            clock=lambda: self.now,
            sleep=lambda _seconds: None,
            pool=nullcontext,
        )
        self.listener.prime()

    def tick(self) -> list[str]:
        self.listener.tick()
        return [self.events.get_nowait().text for _ in range(self.events.qsize())]

    def request(self, method: str, *args):  # noqa: ANN202
        """Queue a request as if the thread were running."""
        self.listener.__class__.is_running = property(lambda _self: True)
        try:
            return getattr(self.listener, method)(*args)
        finally:
            self.listener.__class__.is_running = _IS_RUNNING


_IS_RUNNING = MacClipboardListener.is_running


def test_only_new_copies_are_captured_once() -> None:
    rig = Rig()
    assert rig.tick() == [] and rig.board.reads == 0
    rig.board.copy(FAKE)
    assert rig.tick() == [FAKE]
    assert rig.tick() == []


@pytest.mark.parametrize("marker", [CONCEALED_TYPE, TRANSIENT_TYPE])
def test_opted_out_copies_are_never_read(marker: str) -> None:
    rig = Rig()
    rig.board.copy(FAKE, marker)
    assert rig.tick() == [] and rig.board.reads == 0
    assert rig.request("request_force_save") is True
    assert rig.tick() == [] and rig.board.reads == 0


def test_a_marker_added_during_the_read_drops_the_copy() -> None:
    rig = Rig()
    rig.board.copy(FAKE)
    rig.board.on_read = lambda: rig.board.set_data(CONCEALED_TYPE, b"1")
    assert rig.tick() == []


def test_a_copy_replaced_during_the_read_is_dropped_then_read_again() -> None:
    rig = Rig()
    rig.board.copy("fake old")

    def replace() -> None:
        rig.board.on_read = lambda: None
        rig.board.copy("fake new")

    rig.board.on_read = replace
    assert rig.tick() == []
    assert rig.tick() == ["fake new"]


def test_text_that_arrives_just_after_the_change_is_still_captured() -> None:
    rig = Rig()
    rig.board.copy(None)
    assert rig.tick() == []
    rig.board.set_string(FAKE)  # same change count
    assert rig.tick() == [FAKE]


def test_copies_made_while_paused_stay_uncaptured_and_force_save_reads_them() -> None:
    pause = PauseSwitch()
    rig = Rig(Gate(pause=pause))
    pause.pause()
    rig.tick()
    rig.board.copy(FAKE)
    pause.resume()  # before the next pass
    assert rig.tick() == [] and rig.board.reads == 0
    rig.request("request_force_save")
    assert rig.tick() == [FAKE]
    rig.request("request_force_save")
    assert rig.tick() == []


def test_excluded_bundle_ids_are_skipped() -> None:
    rig = Rig(Gate(excluded_apps=["com.example.FakeManager"]))
    rig.front.bundle_id = "com.example.fakemanager"
    rig.board.copy(FAKE)
    assert rig.tick() == [] and rig.board.reads == 0


def test_our_own_copy_back_is_not_captured_even_when_forced() -> None:
    rig = Rig()
    future = rig.request("request_copy_back", FAKE, False)
    assert rig.tick() == [] and future.result() is True
    rig.request("request_force_save")
    assert rig.tick() == [] and rig.board.string() == FAKE


def test_a_secret_copy_back_is_marked_and_cleared_after_30_seconds() -> None:
    rig = Rig()
    rig.request("request_copy_back", FAKE, True)
    rig.tick()
    assert {CONCEALED_TYPE, TRANSIENT_TYPE} <= set(rig.board.types())
    rig.now = 29.0
    rig.tick()
    assert rig.board.data
    rig.now = 30.0
    rig.tick()
    assert rig.board.data == {}


@pytest.mark.parametrize("newer", [False, True])
def test_captured_secret_is_cleared_only_if_nothing_newer(newer: bool) -> None:
    rig = Rig()
    rig.board.copy(FAKE)
    rig.tick()
    rig.request("request_capture_clear", rig.board.count)
    rig.tick()
    if newer:
        rig.board.copy("fake newer")
    rig.now = 30.0
    rig.tick()
    assert bool(rig.board.data) is newer


def test_cancel_and_quit() -> None:
    rig = Rig()
    rig.board.copy(FAKE)
    rig.tick()
    rig.request("request_capture_clear", rig.board.count)
    rig.tick()
    rig.request("request_capture_clear", None)
    rig.now = 60.0
    rig.tick()
    assert rig.board.data  # cancelled
    rig.request("request_capture_clear", rig.board.count)
    rig.listener.finish()  # quitting does not wait 30 seconds
    assert rig.board.data == {}


def test_thread_starts_serves_requests_and_stops() -> None:
    board = FakeBoard()
    listener = MacClipboardListener(
        queue.Queue(), backend=board, frontmost=Front(), pool=nullcontext, poll_seconds=0.01
    )
    assert listener.request_copy_back(FAKE, False) is None
    listener.start()
    try:
        assert listener.request_copy_back(FAKE, True).result(timeout=5) is True
    finally:
        listener.stop()
    assert not listener.is_running and board.data == {}


def test_bundle_ids_are_accepted_on_macos_only() -> None:
    expected = "com.apple.safari" if IS_MACOS else None
    assert clean_app_name("com.apple.Safari") == expected


@pytest.mark.skipif(
    not IS_MACOS or os.environ.get("SMARTCLIP_REAL_CLIPBOARD_TESTS") != "1",
    reason="replaces the real clipboard; set SMARTCLIP_REAL_CLIPBOARD_TESTS=1 on a Mac",
)
def test_real_pasteboard_capture_and_secret_copy_back() -> None:
    events: queue.Queue = queue.Queue()
    listener = MacClipboardListener(events, poll_seconds=0.05)
    listener.start()
    try:
        subprocess.run(["pbcopy"], input=FAKE.encode(), check=True)
        event = events.get(timeout=5)
        matched = event.text == FAKE  # a bool, so other text is never shown
        assert matched
        assert listener.request_copy_back(FAKE, True).result(timeout=5) is True
        with pytest.raises(queue.Empty):
            events.get(timeout=1)  # our own write is not captured
    finally:
        listener.stop()  # clears the secret copy-back
