"""Reading the macOS pasteboard (clipboard) by polling. NOT TESTED ON A MAC.

macOS sends no change event, so the app asks the pasteboard how many times it
has changed (NSPasteboard.changeCount, about every 0.5 seconds) and reads it
only when the number moved.

- MacClipboard fits the listener's ClipboardApi, so ClipboardReader can use it.
  Opening and closing do nothing: macOS has no clipboard lock, so it is never
  "busy" and needs no retry.
- MacOptOutTypes is the macOS counterpart of gate.OptOutFormats. Password
  managers mark secrets with the community convention nspasteboard.org:
  org.nspasteboard.ConcealedType (a secret) and TransientType (temporary).
  Like the Windows formats these are cooperative: an app may ignore them.
- Own writes cannot be told apart by clipboard owner on macOS (there is none).
  Copy-back must remember the change count it produced instead. Not built yet.
"""

from collections.abc import Callable
from typing import Protocol

from smartclip.gate import FormatReader, SkipReason

CONCEALED_TYPE = "org.nspasteboard.ConcealedType"
TRANSIENT_TYPE = "org.nspasteboard.TransientType"
STRING_TYPE = "public.utf8-plain-text"


class PasteboardBackend(Protocol):
    """The few pasteboard calls needed. The real one needs pyobjc (not installed yet)."""

    def change_count(self) -> int: ...
    def types(self) -> list[str]: ...
    def string(self) -> str | None: ...
    def data_for_type(self, type_name: str) -> bytes | None: ...


class PasteboardWriteBackend(PasteboardBackend, Protocol):
    """The extra calls copy-back needs."""

    def clear_contents(self) -> None: ...
    def set_string(self, text: str) -> None: ...
    def set_data(self, type_name: str, data: bytes) -> None: ...


class NSPasteboardBackend:
    """The real pasteboard through pyobjc. Untested: it needs a Mac."""

    def __init__(self) -> None:
        from AppKit import NSPasteboard  # type: ignore[import-not-found]

        self._board = NSPasteboard.generalPasteboard()

    def change_count(self) -> int:
        return int(self._board.changeCount())

    def types(self) -> list[str]:
        return [str(name) for name in (self._board.types() or [])]

    def string(self) -> str | None:
        value = self._board.stringForType_(STRING_TYPE)
        return str(value) if value is not None else None

    def data_for_type(self, type_name: str) -> bytes | None:
        data = self._board.dataForType_(type_name)
        return bytes(data) if data is not None else None

    # Writing. Whether a marker type added with setData after clearContents
    # stays on the pasteboard must be checked on a Mac.
    def clear_contents(self) -> None:
        self._board.clearContents()

    def set_string(self, text: str) -> None:
        self._board.setString_forType_(text, STRING_TYPE)

    def set_data(self, type_name: str, data: bytes) -> None:
        self._board.setData_forType_(data, type_name)


class MacClipboard:
    """The listener's ClipboardApi on top of a pasteboard backend.

    Format "IDs" are small numbers handed out per type name, so the Windows
    FormatReader shape still fits.
    """

    def __init__(self, backend: PasteboardBackend) -> None:
        self._backend = backend
        self._ids: dict[str, int] = {}
        self._names: dict[int, str] = {}

    def open(self, window: int | None) -> None:
        """Nothing to open on macOS."""

    def close(self) -> None:
        """Nothing to close on macOS."""

    def get_text(self) -> str | None:
        return self._backend.string()

    def sequence_number(self) -> int:
        """The pasteboard change count (it plays the part of Windows' sequence number)."""
        return self._backend.change_count()

    def register_format(self, name: str) -> int:
        if name not in self._ids:
            number = len(self._ids) + 1
            self._ids[name] = number
            self._names[number] = name
        return self._ids[name]

    def has_format(self, format_id: int) -> bool:
        name = self._names.get(format_id)
        return name is not None and name in self._backend.types()

    def get_format_bytes(self, format_id: int) -> bytes | None:
        name = self._names.get(format_id)
        return self._backend.data_for_type(name) if name is not None else None


class MacOptOutTypes:
    """Same job and shape as gate.OptOutFormats, for the macOS marker types."""

    def __init__(self, clipboard: FormatReader) -> None:
        self.concealed = clipboard.register_format(CONCEALED_TYPE)
        self.transient = clipboard.register_format(TRANSIENT_TYPE)

    def skip_reason(self, clipboard: FormatReader) -> SkipReason | None:
        """Why the current content opts out, or None. The marker's presence is the signal."""
        if clipboard.has_format(self.concealed):
            return SkipReason.OPT_OUT_MONITOR
        if clipboard.has_format(self.transient):
            return SkipReason.OPT_OUT_HISTORY
        return None


class PasteboardPoller:
    """Calls `on_change` when the change count moved since the last check.

    The caller runs `poll_once` on a timer (a Qt timer, about every 0.5 s). The
    first check only records the starting count, so whatever was already on
    the clipboard when the app started is not captured, as on Windows.
    """

    def __init__(
        self,
        clipboard: MacClipboard,
        on_change: Callable[[int], None],
        is_own_change: Callable[[int], bool] | None = None,
    ) -> None:
        self._clipboard = clipboard
        self._on_change = on_change
        # Changes this app made itself (copy-back) are not reported.
        self._is_own_change = is_own_change or (lambda _count: False)
        self._last: int | None = None

    def poll_once(self) -> bool:
        """Check once. Returns True if a change was reported."""
        count = self._clipboard.sequence_number()
        if self._last is None:
            self._last = count
            return False
        if count == self._last:
            return False
        self._last = count
        if self._is_own_change(count):
            return False
        self._on_change(count)
        return True
