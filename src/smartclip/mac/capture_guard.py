"""Keep the app's windows out of screenshots and screen sharing on macOS. NOT TESTED ON A MAC.

Plugs into ui.capture_guard.CaptureGuard as its backend, so the same rule
holds as on Windows: every top-level Qt window (the main window, menus,
tooltips, dialogs) is marked just before it is first shown.

The mark is NSWindow.sharingType = NSWindowSharingNone. HONEST LIMITS, none
of them checked on a Mac:

- It is reported that newer macOS versions (macOS 15 and later) no longer
  honour this for capture done through ScreenCaptureKit, which current
  screen-sharing and recording tools use. If that is true, this mark does
  little there, and the README must not promise otherwise. This needs a test
  with a real screenshot and a real screen share on the Mac.
- It does nothing against a phone camera, and a program running under the
  same account can undo it.
- Qt's winId() on macOS is the window's NSView; the NSWindow is its window().
  Whether that exists at the moment of the Show event is unverified.
- config.EXCLUDE_FROM_SCREEN_CAPTURE turns it off, as on Windows.
"""

import ctypes
from typing import Protocol

# NSWindowSharingNone: other apps cannot read the window's contents.
SHARING_NONE = 0


class WindowSharing(Protocol):
    """Reads and sets one window's sharing type. Tests supply a fake."""

    def get(self, window_id: int) -> int | None: ...
    def set_none(self, window_id: int) -> bool: ...


class NSWindowSharing:
    """The real calls through pyobjc. Untested: it needs a Mac and pyobjc."""

    @staticmethod
    def _window(window_id: int):  # type: ignore[no-untyped-def]
        import objc  # type: ignore[import-not-found]

        view = objc.objc_object(c_void_p=ctypes.c_void_p(window_id))
        return view.window() if view is not None else None

    def get(self, window_id: int) -> int | None:
        window = self._window(window_id)
        return int(window.sharingType()) if window is not None else None

    def set_none(self, window_id: int) -> bool:
        window = self._window(window_id)
        if window is None:
            return False
        window.setSharingType_(SHARING_NONE)
        return int(window.sharingType()) == SHARING_NONE  # read back, as on Windows


class MacCaptureBackend:
    """ui.capture_guard.CaptureBackend on top of a WindowSharing."""

    def __init__(self, sharing: WindowSharing | None = None) -> None:
        self._sharing = sharing or NSWindowSharing()

    def is_excluded(self, window_id: int) -> bool:
        try:
            return self._sharing.get(window_id) == SHARING_NONE
        except Exception:  # noqa: BLE001 - treated as "not marked"; no detail logged
            return False

    def exclude(self, window_id: int) -> bool:
        try:
            return self._sharing.set_none(window_id)
        except Exception:  # noqa: BLE001 - reported as failure; no detail logged
            return False
