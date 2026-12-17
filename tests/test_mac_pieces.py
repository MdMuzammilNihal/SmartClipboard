"""The macOS pieces, tested with fakes on Windows. Nothing here proves macOS works."""

import plistlib
from pathlib import Path

from smartclip import config
from smartclip.gate import Gate, SkipReason
from smartclip.mac import pasteboard
from smartclip.mac.instance_lock import InstanceLock
from smartclip.mac.launchagent import LABEL, LaunchAgentSwitch, plist_bytes
from smartclip.mac.pasteboard import (
    CONCEALED_TYPE,
    TRANSIENT_TYPE,
    MacClipboard,
    MacOptOutTypes,
    PasteboardPoller,
)
from smartclip.mac.sourceapp import find_source_app
from smartclip.sourceapp import UNKNOWN_SOURCE, SourceApp, SourceMethod


class FakeBackend:
    def __init__(self, text="hello", types=None, count=1):
        self.text = text
        self.type_names = types if types is not None else [pasteboard.STRING_TYPE]
        self.count = count
        self.data = {}

    def change_count(self):
        return self.count

    def types(self):
        return list(self.type_names)

    def string(self):
        return self.text

    def data_for_type(self, type_name):
        return self.data.get(type_name)


def test_clipboard_reads_text_and_count() -> None:
    clip = MacClipboard(FakeBackend(text="fake text", count=7))
    clip.open(None)
    assert clip.get_text() == "fake text"
    assert clip.sequence_number() == 7
    clip.close()


def test_format_ids_are_stable_and_checked_by_name() -> None:
    backend = FakeBackend(types=[CONCEALED_TYPE])
    clip = MacClipboard(backend)
    first = clip.register_format(CONCEALED_TYPE)
    assert clip.register_format(CONCEALED_TYPE) == first
    other = clip.register_format(TRANSIENT_TYPE)
    assert other != first
    assert clip.has_format(first) and not clip.has_format(other)
    assert not clip.has_format(999)
    assert clip.get_format_bytes(999) is None


def test_opt_out_types_skip_concealed_and_transient() -> None:
    for marker, reason in (
        (CONCEALED_TYPE, SkipReason.OPT_OUT_MONITOR),
        (TRANSIENT_TYPE, SkipReason.OPT_OUT_HISTORY),
    ):
        clip = MacClipboard(FakeBackend(types=[pasteboard.STRING_TYPE, marker]))
        assert MacOptOutTypes(clip).skip_reason(clip) == reason
    plain = MacClipboard(FakeBackend())
    assert MacOptOutTypes(plain).skip_reason(plain) is None


def test_gate_accepts_mac_opt_out_types_and_exclusion_by_bundle_id() -> None:
    clip = MacClipboard(FakeBackend(types=[CONCEALED_TYPE]))
    gate = Gate(excluded_apps=["com.example.fakemanager"], own_process_id=1)
    source = SourceApp("com.example.fakemanager", SourceMethod.FOREGROUND)
    assert gate.skip_while_open(clip, MacOptOutTypes(clip), source) == SkipReason.OPT_OUT_MONITOR
    plain = MacClipboard(FakeBackend())
    assert gate.skip_while_open(plain, MacOptOutTypes(plain), source) == SkipReason.EXCLUDED_APP
    other = SourceApp("com.example.editor", SourceMethod.FOREGROUND)
    assert gate.skip_while_open(plain, MacOptOutTypes(plain), other) is None


def test_poller_ignores_start_state_and_reports_changes_once() -> None:
    backend = FakeBackend(count=5)
    seen: list[int] = []
    poller = PasteboardPoller(MacClipboard(backend), seen.append)
    assert poller.poll_once() is False  # records the starting count only
    assert poller.poll_once() is False
    backend.count = 6
    assert poller.poll_once() is True
    assert poller.poll_once() is False
    backend.count = 9
    assert poller.poll_once() is True
    assert seen == [6, 9]


def test_source_app_uses_lower_case_bundle_id() -> None:
    class Api:
        def __init__(self, value):
            self.value = value

        def frontmost_bundle_id(self):
            return self.value

    found = find_source_app(Api("Com.Example.Editor"))
    assert found.name == "com.example.editor" and found.method == SourceMethod.FOREGROUND
    assert find_source_app(Api(None)) == UNKNOWN_SOURCE
    assert find_source_app(Api("  ")) == UNKNOWN_SOURCE


def test_launch_agent_plist_contents_and_switch(tmp_path: Path) -> None:
    data = plistlib.loads(plist_bytes("/fake/python"))
    assert data["Label"] == LABEL
    assert data["ProgramArguments"] == ["/fake/python", "-m", "smartclip", "--background"]
    assert data["RunAtLoad"] is True

    switch = LaunchAgentSwitch(folder=tmp_path / "LaunchAgents")
    assert not switch.is_on()
    assert switch.set_on(True) and switch.is_on()
    other = tmp_path / "LaunchAgents" / "other.plist"
    other.write_bytes(b"x")
    assert switch.set_on(False) and not switch.is_on()
    assert other.exists()  # only our own file is removed
    assert switch.set_on(False)  # already off is fine


def test_launch_agent_reports_failure(tmp_path: Path) -> None:
    blocker = tmp_path / "file"
    blocker.write_text("x")
    assert LaunchAgentSwitch(folder=blocker / "sub").set_on(True) is False


def test_instance_lock_second_copy_refused(tmp_path: Path) -> None:
    held: set[str] = set()

    def fake_locker(handle) -> bool:
        name = handle.name
        if name in held:
            return False
        held.add(name)
        return True

    first = InstanceLock(tmp_path, locker=fake_locker)
    second = InstanceLock(tmp_path, locker=fake_locker)
    assert first.acquire() is True
    assert second.acquire() is False
    first.release()
    held.clear()  # the operating system drops a lock when its file closes
    assert second.acquire() is True
    second.release()


def test_mac_data_dir(monkeypatch, tmp_path: Path) -> None:
    monkeypatch.setattr(config, "IS_MACOS", True)
    monkeypatch.setattr(Path, "home", classmethod(lambda cls: tmp_path))
    assert config.app_data_dir() == tmp_path / "Library" / "Application Support" / "SmartClipboard"
