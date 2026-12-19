"""The macOS clipboard listener. Same public methods as listener.ClipboardListener.

macOS sends no change event and has no clipboard lock, so this polls the change
count on its own thread. One thread does all the pasteboard work: polling,
copy-back, and the two delayed clears. Each pass runs inside an autorelease
pool, so copied text does not pile up in memory.

SECURITY REVIEW (owner):

- The captured text travels only inside ClipboardEvent objects on the queue.
  Logs hold lengths, change counts and reasons, never text or app names.
- Without a lock, the clipboard can change while it is read. The count is read
  before and after, the opt-out markers are checked before and after the text,
  and a copy that moved or gained a marker is thrown away.
- A short settle delay gives an app time to add its markers. An app that adds
  them later than that is still captured.
- A change seen while paused, or on the first pass after resuming, is not
  read, since it may have been copied while paused.
- Our own copy-backs are recognised by change count, in forced reads too.
- A copy made by another app between the "still ours?" check and the clear can
  be wiped. This is logged, not prevented.
- The source app is whichever app is in front when the change is seen. It can
  be wrong, so an exclusion can miss.
- Not handled yet: copies arriving from other devices (Universal Clipboard),
  and keeping a secret copy-back off other devices.
- Copying inside this app's own window is captured (there is no owner to
  compare); duplicate merging folds it into the existing item.

Not used by the app yet: the Mac start-up is not wired.
"""

import queue
import threading
import time
from collections.abc import Callable
from concurrent.futures import Future
from contextlib import AbstractContextManager
from datetime import datetime, timezone

from smartclip import logsafe
from smartclip.copyback import CopyBack
from smartclip.gate import Gate, SkipReason
from smartclip.listener import DEBOUNCE_MS, ClipboardEvent, ListenerError
from smartclip.mac.copyback import make_copy_back
from smartclip.mac.pasteboard import (
    MacClipboard,
    MacOptOutTypes,
    NSPasteboardBackend,
    PasteboardWriteBackend,
)
from smartclip.mac.sourceapp import FrontmostApi, NSWorkspaceFrontmost, find_source_app
from smartclip.sourceapp import UNKNOWN_SOURCE, SourceApp

POLL_SECONDS = 0.5
# How long to wait after seeing a change before reading it.
SETTLE_SECONDS = DEBOUNCE_MS / 1000
# A change with no text yet is looked at again this many times: an app may
# clear the pasteboard first and write the text a moment later.
EMPTY_RETRIES = 1
# The "window" copy-back opens the pasteboard for. macOS has none.
_WINDOW = 1
_TIMEOUT_SECONDS = 5.0

_log = logsafe.get_logger("mac_listener")


def _autorelease_pool() -> AbstractContextManager:
    import objc  # type: ignore[import-not-found]

    return objc.autorelease_pool()


class MacClipboardListener:
    """Watches the pasteboard on its own thread and fills a queue."""

    def __init__(
        self,
        events: "queue.Queue[ClipboardEvent]",
        gate: Gate | None = None,
        backend: PasteboardWriteBackend | None = None,
        frontmost: FrontmostApi | None = None,
        copy_back: CopyBack | None = None,
        poll_seconds: float = POLL_SECONDS,
        clock: Callable[[], float] = time.monotonic,
        sleep: Callable[[float], None] = time.sleep,
        pool: Callable[[], AbstractContextManager] = _autorelease_pool,
    ) -> None:
        backend = backend or NSPasteboardBackend()
        self._events = events
        self.gate = gate or Gate()
        self._clipboard = MacClipboard(backend)
        self._formats = MacOptOutTypes(self._clipboard)
        self._frontmost = frontmost or NSWorkspaceFrontmost()
        default_copy_back, self._writer = make_copy_back(backend)
        self._copy_back = copy_back or default_copy_back
        self._poll_seconds = poll_seconds
        self._clock = clock
        self._sleep = sleep
        self._pool = pool

        self._seen: int | None = None  # the last change count dealt with
        self._last_captured: int | None = None
        self._empty_tries = 0
        self._was_paused = False

        self._copy_requests: "queue.Queue[tuple[str, bool, Future[bool]]]" = queue.Queue()
        self._force_requested = threading.Event()
        self._request_lock = threading.Lock()
        self._capture_clear_request: tuple[int | None] | None = None
        self._clear_due: float | None = None
        self._capture_clear_due: float | None = None

        self._thread: threading.Thread | None = None
        self._wake = threading.Event()
        self._stopping = threading.Event()
        self._ready = threading.Event()
        self._start_failed = False

    # --- Public methods, safe from any thread ---

    @property
    def is_running(self) -> bool:
        return self._thread is not None and self._thread.is_alive()

    def start(self) -> None:
        """Start the thread and wait until it has noted the current change count."""
        if self._thread is not None:
            raise RuntimeError("listener already started")
        self._ready.clear()
        self._stopping.clear()
        self._start_failed = False
        self._thread = threading.Thread(
            target=self._run, name="smartclip-mac-listener", daemon=True
        )
        self._thread.start()
        if not self._ready.wait(_TIMEOUT_SECONDS) or self._start_failed:
            self._stopping.set()
            self._thread = None
            raise ListenerError("clipboard listener could not start")

    def stop(self) -> None:
        """Clear any pending secret, finish the thread and wait for it."""
        thread = self._thread
        if thread is None:
            return
        self._stopping.set()
        self._wake.set()
        thread.join(_TIMEOUT_SECONDS)
        self._thread = None

    def request_force_save(self) -> bool:
        if not self.is_running:
            return False
        self._force_requested.set()
        self._wake.set()
        return True

    def request_copy_back(self, text: str, sensitive: bool) -> "Future[bool] | None":
        if not self.is_running:
            return None
        future: Future[bool] = Future()
        self._copy_requests.put((text, sensitive, future))
        self._wake.set()
        return future

    def request_capture_clear(self, sequence: int | None) -> bool:
        """Clear the captured secret later (`sequence` is its change count), or None to cancel."""
        if not self.is_running:
            return False
        with self._request_lock:
            self._capture_clear_request = (sequence,)
        self._wake.set()
        return True

    # --- Listener thread (tests call these directly) ---

    def prime(self) -> None:
        """Note the current count, so what is already there is not captured."""
        self._seen = self._clipboard.sequence_number()
        self._was_paused = self.gate.pause.is_paused

    def tick(self) -> None:
        """One pass: requests, then due clears, then look for a new copy."""
        with self._pool():
            self._guarded("copy_back_failed", self._run_copy_requests)
            self._guarded("capture_clear_schedule_failed", self._take_capture_clear_request)
            self._guarded("copy_back_clear_failed", self._run_due_clears)
            if self._force_requested.is_set():
                self._force_requested.clear()
                self._guarded("force_save_failed", self._force_save)
            self._guarded("capture_failed", self._check_for_change)

    def finish(self) -> None:
        """Do not leave a secret on the clipboard after the app is gone."""
        with self._pool():
            self._guarded("capture_clear_schedule_failed", self._take_capture_clear_request)
            self._guarded(
                "copy_back_clear_failed", lambda: self._copy_back.clear_if_ours(_WINDOW)
            )
            self._guarded(
                "capture_clear_failed",
                lambda: self._copy_back.clear_capture_if_unchanged(_WINDOW),
            )
        while not self._copy_requests.empty():
            self._copy_requests.get_nowait()[2].cancel()

    def _run(self) -> None:
        try:
            with self._pool():
                self.prime()
        except Exception as error:  # noqa: BLE001 - class name only is logged
            self._start_failed = True
            logsafe.log_error(_log, "listener_start_failed", error)
            self._ready.set()
            return
        logsafe.log_event(_log, "listener_started")
        self._ready.set()
        try:
            while not self._stopping.is_set():
                self._wake.wait(self._next_wait())
                self._wake.clear()
                if not self._stopping.is_set():
                    self.tick()
        finally:
            self.finish()
            logsafe.log_event(_log, "listener_stopped")

    def _next_wait(self) -> float:
        now = self._clock()
        due = [at - now for at in (self._clear_due, self._capture_clear_due) if at is not None]
        return max(0.0, min([self._poll_seconds, *due]))

    def _guarded(self, event_name: str, action: Callable[[], object]) -> None:
        try:
            action()
        except Exception as error:  # noqa: BLE001 - see SECURITY REVIEW above
            logsafe.log_error(_log, event_name, error)

    def _check_for_change(self) -> None:
        paused = self.gate.pause.is_paused
        was_paused, self._was_paused = self._was_paused, paused
        count = self._clipboard.sequence_number()
        if count == self._seen:
            return
        if paused or was_paused:
            self._seen = count
            logsafe.log_event(_log, f"clipboard_skipped_{SkipReason.PAUSED.value}", sequence=count)
            return
        if self._writer.is_own_change(count):
            self._seen = count
            logsafe.log_event(_log, f"clipboard_skipped_{SkipReason.OWN_WRITE.value}")
            return
        self._sleep(SETTLE_SECONDS)
        self._read(forced=False)

    def _force_save(self) -> None:
        self._read(forced=True)

    def _read(self, forced: bool) -> None:
        """Run the gate and queue the text if it is allowed and did not move."""
        count = self._clipboard.sequence_number()
        if forced and count == self._last_captured:
            logsafe.log_event(_log, "force_save_already_captured", sequence=count)
            return
        prefix = "force_save_refused" if forced else "clipboard_skipped"
        if self._writer.is_own_change(count):
            self._seen = count
            logsafe.log_event(_log, f"{prefix}_{SkipReason.OWN_WRITE.value}", sequence=count)
            return
        source = self._find_source()
        check = self.gate.skip_forced if forced else self.gate.skip_while_open
        skip = check(self._clipboard, self._formats, source)
        # A refused change is never read.
        text = self._clipboard.get_text() if skip is None else None
        if skip is None:
            skip = check(self._clipboard, self._formats, source)
        if self._clipboard.sequence_number() != count:
            logsafe.log_event(_log, "clipboard_changed_while_reading", sequence=count)
            return  # the next pass sees the newer count
        if skip is not None:
            self._seen = count
            logsafe.log_event(_log, f"{prefix}_{skip.value}", sequence=count)
            return
        if not text:
            if not forced and self._empty_tries < EMPTY_RETRIES:
                self._empty_tries += 1
                return  # look again on the next pass
            self._empty_tries = 0
            self._seen = count
            logsafe.log_event(_log, "clipboard_skipped_no_text", sequence=count)
            return
        self._empty_tries = 0
        self._seen = self._last_captured = count
        self._events.put(
            ClipboardEvent(
                text=text,
                sequence_number=count,
                captured_at=datetime.now(timezone.utc),
                source_app=source.name,
                source_method=source.method,
                forced=forced,
            )
        )
        logsafe.log_event(
            _log, "clipboard_captured", length=len(text), sequence=count, forced=forced
        )

    def _find_source(self) -> SourceApp:
        try:
            return find_source_app(self._frontmost)
        except Exception as error:  # noqa: BLE001 - a hint is not worth a lost copy
            logsafe.log_error(_log, "source_app_lookup_failed", error)
            return UNKNOWN_SOURCE

    def _run_copy_requests(self) -> None:
        while True:
            try:
                text, sensitive, future = self._copy_requests.get_nowait()
            except queue.Empty:
                return
            if not future.set_running_or_notify_cancel():
                continue
            written = False
            try:
                written = self._copy_back.write(_WINDOW, text, sensitive)
                if written:
                    self._clear_due = (
                        self._clock() + self._copy_back.clear_after.total_seconds()
                        if sensitive
                        else None
                    )
            finally:
                future.set_result(written)

    def _take_capture_clear_request(self) -> None:
        with self._request_lock:
            request, self._capture_clear_request = self._capture_clear_request, None
        if request is None:
            return
        (sequence,) = request
        if sequence is None:
            self._capture_clear_due = None
            self._copy_back.cancel_capture_clear()
        else:
            self._copy_back.schedule_capture_clear(sequence)
            delay = self._copy_back.capture_clear_after.total_seconds()
            self._capture_clear_due = self._clock() + delay

    def _run_due_clears(self) -> None:
        # macOS has no clipboard lock, so a clear is never "busy" and needs no retry.
        now = self._clock()
        if self._clear_due is not None and now >= self._clear_due:
            self._clear_due = None
            self._copy_back.clear_if_ours(_WINDOW)
        if self._capture_clear_due is not None and now >= self._capture_clear_due:
            self._capture_clear_due = None
            self._copy_back.clear_capture_if_unchanged(_WINDOW)
