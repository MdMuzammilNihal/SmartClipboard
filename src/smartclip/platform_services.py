"""Picks the platform-specific helpers for the system the app runs on.

Part of the macOS port (CLAUDE.md section 18). It only collects the pieces that
already exist behind small interfaces; app.py does not use it yet, so the
Windows start-up path is exactly what it was. app.py adopts it when the macOS
start-up is wired on a Mac. Nothing on the macOS side has run on a Mac.

Each helper is created on request and imports its system's libraries only
then, so asking for Windows services on a Mac (or the reverse) is an error
that names the problem, not an import failure at start-up.
"""

from collections.abc import Callable
from dataclasses import dataclass
from pathlib import Path
from typing import Protocol

from smartclip import config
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


def _windows() -> PlatformServices:
    def autostart() -> list:
        from smartclip.autostart import AutostartSwitch, ShortcutSwitch

        return [AutostartSwitch(), ShortcutSwitch()]

    return PlatformServices(
        name="windows",
        instance_guard=lambda _data_dir: WindowsInstanceGuard(),
        autostart_switches=autostart,
    )


def _macos() -> PlatformServices:
    def guard(data_dir: Path) -> InstanceGuard:
        from smartclip.mac.instance_lock import InstanceLock

        return InstanceLock(data_dir)

    def autostart() -> list:
        from smartclip.mac.launchagent import LaunchAgentSwitch

        return [LaunchAgentSwitch()]

    return PlatformServices(name="macos", instance_guard=guard, autostart_switches=autostart)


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
