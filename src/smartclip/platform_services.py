"""Picks the platform-specific helpers for the system the app runs on.

Part of the macOS port (CLAUDE.md section 18). app.main() is one start-up and
shutdown sequence for both systems; everything that differs comes from here, so
the safety order is written once. The Windows choices are the calls main() made
directly before (owner's approval to share start-up, 2026-12-19). Not yet run
on Windows since that change.

On macOS, pasting needs the Accessibility permission (mac/paste.py).

Each helper is created on request and imports its system's libraries only
then, so asking for Windows services on a Mac (or the reverse) is an error
that names the problem, not an import failure at start-up.
"""

import queue
from collections.abc import Callable, Mapping
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any, Protocol

from smartclip import config
from smartclip.gate import Gate
from smartclip.osapi import IS_MACOS, IS_WINDOWS, UnsupportedPlatformError


class InstanceGuard(Protocol):
    """Lets only one copy of the app run."""

    def acquire(self) -> bool:
        """True if this is the only copy. Keep the object alive while the app runs."""

    def release(self) -> None: ...


class WindowsInstanceGuard:
    """The named mutex the app has always used (config.SINGLE_INSTANCE_NAME)."""

    def __init__(self, name: str = config.SINGLE_INSTANCE_NAME) -> None:
        self._name = name
        self._mutex: object | None = None

    def acquire(self) -> bool:
        import win32api
        import win32event
        import winerror

        mutex = win32event.CreateMutex(None, False, self._name)
        if win32api.GetLastError() == winerror.ERROR_ALREADY_EXISTS:
            return False
        self._mutex = mutex  # held until release() or the process ends
        return True

    def release(self) -> None:
        self._mutex = None


@dataclass(frozen=True)
class PlatformServices:
    """The platform choices the app makes at start-up."""

    name: str
    instance_guard: Callable[[Path], InstanceGuard]
    autostart_switches: Callable[[], list]
    # Make dpapi.protect() usable. Given the files only the existing key can
    # read; runs before any of them is opened. Raises dpapi.DpapiError.
    setup_encryption: Callable[[list[Path]], None]
    # (events, gate) -> an object with ClipboardListener's public methods.
    listener: Callable[[queue.Queue, Gate], Any]
    # Returns the function that reads the clipboard's change counter.
    sequence_number: Callable[[], Callable[[], int]]
    # What CaptureGuard marks windows with; None means its Windows default.
    capture_backend: Callable[[], Any]
    history_cleaner: Callable[[Callable[[str], str]], Any]
    paster: Callable[[], Any]
    # name -> (hotkey text, callback). An object with start() and stop().
    hotkeys: Callable[[Mapping[str, tuple[str, Callable[[], Any]]]], Any]
    # None means the wording in app.py.
    already_running_message: str | None = None
    key_error_message: Callable[[Path], str] | None = None
    # Extra keyword arguments for ui.tray.TrayIcon.
    tray_options: Mapping[str, Any] = field(default_factory=dict)


class NoHotkeys:
    """No global hotkeys (tests)."""

    def start(self) -> list[str]:
        return []

    def stop(self) -> None:
        pass


def _windows() -> PlatformServices:
    def autostart() -> list:
        from smartclip.autostart import AutostartSwitch, ShortcutSwitch

        return [AutostartSwitch(), ShortcutSwitch()]

    def listener(events: queue.Queue, gate: Gate) -> Any:
        from smartclip.listener import ClipboardListener

        return ClipboardListener(events, gate=gate)

    def sequence_number() -> Callable[[], int]:
        import win32clipboard

        return win32clipboard.GetClipboardSequenceNumber

    def cleaner(digest: Callable[[str], str]) -> Any:
        from smartclip.winhistory import HistoryCleaner

        return HistoryCleaner(digest)

    def paster() -> Any:
        from smartclip.ui.paste import Paster

        return Paster()

    def hotkeys(bindings: Mapping[str, tuple[str, Callable[[], Any]]]) -> Any:
        from smartclip.hotkeys import HotkeyListener, parse_hotkey

        return HotkeyListener(
            {name: (parse_hotkey(text), run) for name, (text, run) in bindings.items()}
        )

    return PlatformServices(
        name="windows",
        instance_guard=lambda _data_dir: WindowsInstanceGuard(),
        autostart_switches=autostart,
        setup_encryption=lambda _files: None,  # DPAPI needs no setting up
        listener=listener,
        sequence_number=sequence_number,
        capture_backend=lambda: None,
        history_cleaner=cleaner,
        paster=paster,
        hotkeys=hotkeys,
    )


def _macos() -> PlatformServices:
    def guard(data_dir: Path) -> InstanceGuard:
        from smartclip.mac.instance_lock import InstanceLock

        return InstanceLock(data_dir)

    def autostart() -> list:
        from smartclip.mac.launchagent import LaunchAgentSwitch

        return [LaunchAgentSwitch()]

    def encryption(encrypted_files: list[Path]) -> None:
        from smartclip import dpapi
        from smartclip.mac.keychain import MacKeyStore, open_key

        dpapi.use_sealer(dpapi.AesGcmSealer(open_key(MacKeyStore(), encrypted_files)))

    def listener(events: queue.Queue, gate: Gate) -> Any:
        from smartclip.mac.listener import MacClipboardListener

        return MacClipboardListener(events, gate=gate)

    def sequence_number() -> Callable[[], int]:
        from smartclip.mac.pasteboard import NSPasteboardBackend

        return NSPasteboardBackend().change_count

    def capture_backend() -> Any:
        from smartclip.mac.capture_guard import MacCaptureBackend

        return MacCaptureBackend()

    def hotkeys(bindings: Mapping[str, tuple[str, Callable[[], Any]]]) -> Any:
        from smartclip.mac.hotkeys import CarbonHotkeys, MacHotkeyListener, parse_hotkey

        return MacHotkeyListener(
            {name: (parse_hotkey(text), run) for name, (text, run) in bindings.items()},
            CarbonHotkeys(),
        )

    def paster() -> Any:
        from smartclip.mac.paste import MacPasteApi, QuartzPasteBackend
        from smartclip.ui.paste import Paster

        return Paster(MacPasteApi(QuartzPasteBackend()))

    return PlatformServices(
        name="macos",
        instance_guard=guard,
        autostart_switches=autostart,
        setup_encryption=encryption,
        listener=listener,
        sequence_number=sequence_number,
        capture_backend=capture_backend,
        history_cleaner=lambda _digest: None,  # macOS has no Win+V history
        paster=paster,
        hotkeys=hotkeys,
        # A click on a macOS menu bar icon opens its menu, so it must not also
        # open the window.
        tray_options={"template": True, "opens_on_click": False},
        already_running_message=(
            "Smart Clipboard is already running. Click its menu bar icon to open its window."
        ),
        key_error_message=_mac_key_error_message,
    )


def _mac_key_error_message(key_path: Path) -> str:
    return (
        "The duplicate-detection key file cannot be read, so Smart Clipboard will not "
        f"start. The file was left as it is.\n\nFile: {key_path}\n\nThis usually means "
        "the Keychain key changed. To start with a new dedupe key, rename or move that "
        "file yourself and start Smart Clipboard again."
    )


def current() -> PlatformServices:
    """The services for this system. Raises on a system that is neither."""
    if IS_WINDOWS:
        return _windows()
    if IS_MACOS:
        return _macos()
    raise UnsupportedPlatformError("this operating system")


def for_name(name: str) -> PlatformServices:
    """The services for a named system, for tests."""
    return {"windows": _windows, "macos": _macos}[name]()
