"""Copy-back on macOS: a ClipboardWriter for the existing CopyBack. NOT TESTED ON A MAC.

CopyBack (copyback.py) already holds the logic: write, add the opt-out
markers, clear later only if the clipboard still holds our value. On Windows
"still ours" means our window owns the clipboard. macOS has no owner, so here
"ours" means the pasteboard change count is one this app produced:

- While the pasteboard is "open" (a bookkeeping state only), every change in
  the count is recorded as ours when it closes. Any later change by another
  app makes a count we never recorded, so owner() answers None and a newer
  copy is never cleared.
- own_counts is also how the poller ignores our own writes (the macOS version
  of task 15).

Unverified assumptions, to check on a Mac: that one write moves the count by
a small number (the range is recorded, so several steps are fine), that no
other app's copy can slip in between open() and close() (a very small window;
if it happens that copy would wrongly look like ours), and that the marker
types survive clearContents.
"""

from smartclip import logsafe
from smartclip.mac.pasteboard import CONCEALED_TYPE, TRANSIENT_TYPE, PasteboardWriteBackend

# Marker types written on a sensitive copy-back, and the data put in them. Only
# their presence matters (nspasteboard.org); one byte avoids an empty payload.
OPT_OUT_TYPE_NAMES = (CONCEALED_TYPE, TRANSIENT_TYPE)
OPT_OUT_TYPE_DATA = b"1"

_REMEMBERED_COUNTS = 64  # enough: the poller sees our write within a second

_log = logsafe.get_logger("mac_copyback")


class MacClipboardWriter:
    """Satisfies copyback.ClipboardWriter on top of a pasteboard backend."""

    def __init__(self, backend: PasteboardWriteBackend) -> None:
        self._backend = backend
        self._ids: dict[str, int] = {}
        self._names: dict[int, str] = {}
        self._window: int | None = None
        self._start_count: int | None = None
        self._dirty = False
        self._wrote = False
        self._own: list[int] = []

    # --- what the poller asks ---------------------------------------------
    def is_own_change(self, count: int) -> bool:
        return count in self._own

    # --- ClipboardWriter ---------------------------------------------------
    def open(self, window: int) -> bool:
        """Always succeeds: macOS has no clipboard lock."""
        self._window = window
        self._start_count = self._backend.change_count()
        self._dirty = False
        self._wrote = False
        return True

    def close(self) -> None:
        if self._dirty and self._start_count is not None:
            end = self._backend.change_count()
            # A plain clear moves the count once. More means another app copied
            # between the check and the clear, and that copy was wiped.
            if not self._wrote and end - self._start_count > 1:
                logsafe.log_event(_log, "clear_raced_with_a_new_copy")
            self._own.extend(range(self._start_count + 1, end + 1))
            del self._own[:-_REMEMBERED_COUNTS]
        self._dirty = False
        self._start_count = None

    def empty(self) -> None:
        self._backend.clear_contents()
        self._dirty = True

    def set_text(self, text: str) -> None:
        self._backend.set_string(text)
        self._dirty = self._wrote = True

    def set_format_bytes(self, format_id: int, data: bytes) -> None:
        self._backend.set_data(self._names[format_id], data)
        self._dirty = True

    def register_format(self, name: str) -> int:
        if name not in self._ids:
            number = len(self._ids) + 1
            self._ids[name] = number
            self._names[number] = name
        return self._ids[name]

    def owner(self) -> int | None:
        """Our window while the current count is one this app produced, else None."""
        return self._window if self._backend.change_count() in self._own else None

    def sequence_number(self) -> int:
        return self._backend.change_count()


def make_copy_back(backend: PasteboardWriteBackend):
    """A CopyBack set up for macOS, and the writer (the poller needs its is_own_change)."""
    from smartclip.copyback import CopyBack

    writer = MacClipboardWriter(backend)
    copy_back = CopyBack(
        writer, opt_out_names=OPT_OUT_TYPE_NAMES, opt_out_data=OPT_OUT_TYPE_DATA
    )
    return copy_back, writer

