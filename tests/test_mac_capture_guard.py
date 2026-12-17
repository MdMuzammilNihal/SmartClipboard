"""macOS capture exclusion, tested with fakes. Proves nothing about a real Mac."""

import os

import pytest

pytest.importorskip("PySide6")
os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

from PySide6.QtWidgets import QApplication, QWidget  # noqa: E402

from smartclip.mac.capture_guard import SHARING_NONE, MacCaptureBackend  # noqa: E402
from smartclip.ui import capture_guard  # noqa: E402


class FakeSharing:
    def __init__(self, fail_set: bool = False, raises: bool = False) -> None:
        self.types: dict[int, int] = {}
        self.fail_set = fail_set
        self.raises = raises
        self.set_calls: list[int] = []

    def get(self, window_id):
        if self.raises:
            raise RuntimeError("FAKE-DETAIL")
        return self.types.get(window_id, 1)  # 1 = readable by other apps

    def set_none(self, window_id):
        if self.raises:
            raise RuntimeError("FAKE-DETAIL")
        self.set_calls.append(window_id)
        if self.fail_set:
            return False
        self.types[window_id] = SHARING_NONE
        return True


@pytest.fixture(scope="module")
def qapp() -> QApplication:
    return QApplication.instance() or QApplication([])


def test_backend_marks_and_reads_back() -> None:
    sharing = FakeSharing()
    backend = MacCaptureBackend(sharing)
    assert backend.is_excluded(7) is False
    assert backend.exclude(7) is True
    assert backend.is_excluded(7) is True


def test_backend_reports_failure_and_never_raises() -> None:
    assert MacCaptureBackend(FakeSharing(fail_set=True)).exclude(7) is False
    broken = MacCaptureBackend(FakeSharing(raises=True))
    assert broken.exclude(7) is False
    assert broken.is_excluded(7) is False


def test_guard_marks_each_window_once(qapp) -> None:
    sharing = FakeSharing()
    guard = capture_guard.CaptureGuard(backend=MacCaptureBackend(sharing))
    first, second = QWidget(), QWidget()
    assert guard.guard(first) == capture_guard.MARKED
    assert guard.guard(first) == capture_guard.MARKED  # already marked: not set again
    assert guard.guard(second) == capture_guard.MARKED
    assert guard.marked == 2 and len(sharing.set_calls) == 2


def test_guard_reports_a_failed_mark_as_not_excluded(qapp) -> None:
    guard = capture_guard.CaptureGuard(backend=MacCaptureBackend(FakeSharing(fail_set=True)))
    assert guard.guard(QWidget()) == capture_guard.WDA_NONE
    assert guard.marked == 0


def test_guard_marks_windows_when_they_are_shown(qapp) -> None:
    sharing = FakeSharing()
    guard = capture_guard.CaptureGuard(backend=MacCaptureBackend(sharing))
    qapp.installEventFilter(guard)
    try:
        widget = QWidget()
        widget.show()
        qapp.processEvents()
        assert guard.marked >= 1
        widget.close()
    finally:
        qapp.removeEventFilter(guard)


def test_failure_log_holds_no_detail(qapp, caplog: pytest.LogCaptureFixture) -> None:
    guard = capture_guard.CaptureGuard(backend=MacCaptureBackend(FakeSharing(raises=True)))
    guard.guard(QWidget())
    assert "FAKE-DETAIL" not in caplog.text
