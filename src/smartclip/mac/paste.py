"""Pasting into the previous app on macOS (owner's go-ahead, 2026-12-19).

MacPasteApi fits ui/paste.PasteApi, so the existing Paster (and its checks)
work unchanged. The differences from Windows:

- "Window" here is the frontmost APP, identified by its process id. macOS
  gives no cheap way to pick one window of another app, so the paste check
  can tell apps apart but not two windows of the same app. Pasting into a
  different window of the same app is possible; pasting into a different app
  is not (the check is exactly as strict at the app level).
- The paste key is Command+V (the method keeps the name send_ctrl_v because
  Paster calls it by that name).
- Sending keystrokes needs the Accessibility permission. Without it nothing
  is pasted; the item is still on the clipboard, the owner is told, and the
  system prompt is requested once per run (first paste, never at start-up).
- "Held modifier" reads the system's current key state, not this app's own.

SECURITY REVIEW (owner): run from source, macOS gives Accessibility to the
program that started Python (for example Terminal), not to this app alone, so
everything started from it may then control the Mac. A packaged app would
narrow this. Command+V itself has not been checked on a real machine.

Every real call (AppKit, Quartz) is imported only when used.
"""

import os
from typing import Protocol

# kVK_ANSI_V
_KEY_V = 9


class PasteBackend(Protocol):
    """The system calls MacPasteApi needs. Tests supply a fake."""

    def frontmost_pid(self) -> int | None: ...
    def app_running(self, pid: int) -> bool: ...
    def activate(self, pid: int) -> None: ...
    def change_count(self) -> int: ...
    def modifier_down(self) -> bool: ...
    def post_command_v(self) -> None: ...
    def accessibility_granted(self) -> bool: ...
    def request_accessibility(self) -> None: ...


class MacPasteApi:
    """ui.paste.PasteApi on top of a backend."""

    def __init__(self, backend: PasteBackend, own_pid: int | None = None) -> None:
        self._backend = backend
        self._own_pid = own_pid if own_pid is not None else os.getpid()

    def foreground_window(self) -> int:
        return self._backend.frontmost_pid() or 0

    def is_own_window(self, window: int) -> bool:
        return window == self._own_pid

    def window_exists(self, window: int) -> bool:
        return window > 0 and self._backend.app_running(window)

    def set_foreground(self, window: int) -> None:
        try:
            self._backend.activate(window)
        except Exception:  # noqa: BLE001 - checked again before pasting; no detail logged
            pass

    def sequence_number(self) -> int:
        return self._backend.change_count()

    def modifier_held(self) -> bool:
        return self._backend.modifier_down()

    def send_ctrl_v(self) -> None:
        """Sends Command+V (the name is Paster's)."""
        if self._backend.accessibility_granted():
            self._backend.post_command_v()

    def permission_granted(self) -> bool:
        return self._backend.accessibility_granted()

    def request_permission(self) -> None:
        self._backend.request_accessibility()


class QuartzPasteBackend:
    """The real calls through pyobjc."""

    def frontmost_pid(self) -> int | None:
        from AppKit import NSWorkspace  # type: ignore[import-not-found]

        app = NSWorkspace.sharedWorkspace().frontmostApplication()
        return int(app.processIdentifier()) if app is not None else None

    def app_running(self, pid: int) -> bool:
        from AppKit import NSRunningApplication  # type: ignore[import-not-found]

        return NSRunningApplication.runningApplicationWithProcessIdentifier_(pid) is not None

    def activate(self, pid: int) -> None:
        from AppKit import (  # type: ignore[import-not-found]
            NSApplication,
            NSApplicationActivateIgnoringOtherApps,
            NSRunningApplication,
        )

        app = NSRunningApplication.runningApplicationWithProcessIdentifier_(pid)
        if app is not None:
            ours = NSApplication.sharedApplication()
            if ours.respondsToSelector_("yieldActivationToApplication:"):  # macOS 14+
                ours.yieldActivationToApplication_(app)
            app.activateWithOptions_(NSApplicationActivateIgnoringOtherApps)

    def change_count(self) -> int:
        from AppKit import NSPasteboard  # type: ignore[import-not-found]

        return int(NSPasteboard.generalPasteboard().changeCount())

    def modifier_down(self) -> bool:
        import Quartz  # type: ignore[import-not-found]

        flags = Quartz.CGEventSourceFlagsState(Quartz.kCGEventSourceStateCombinedSessionState)
        mask = (
            Quartz.kCGEventFlagMaskCommand
            | Quartz.kCGEventFlagMaskAlternate
            | Quartz.kCGEventFlagMaskControl
            | Quartz.kCGEventFlagMaskShift
        )
        return bool(flags & mask)

    def post_command_v(self) -> None:
        import Quartz  # type: ignore[import-not-found]

        for down in (True, False):
            event = Quartz.CGEventCreateKeyboardEvent(None, _KEY_V, down)
            Quartz.CGEventSetFlags(event, Quartz.kCGEventFlagMaskCommand)
            Quartz.CGEventPost(Quartz.kCGHIDEventTap, event)

    def accessibility_granted(self) -> bool:
        from ApplicationServices import AXIsProcessTrusted  # type: ignore[import-not-found]

        return bool(AXIsProcessTrusted())

    def request_accessibility(self) -> None:
        """Show the system's own prompt. Only the owner can grant it."""
        from ApplicationServices import (  # type: ignore[import-not-found]
            AXIsProcessTrustedWithOptions,
            kAXTrustedCheckOptionPrompt,
        )

        AXIsProcessTrustedWithOptions({kAXTrustedCheckOptionPrompt: True})
