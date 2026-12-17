"""Shared test setup."""

import pytest

from smartclip.osapi import IS_WINDOWS


def pytest_configure(config: pytest.Config) -> None:
    config.addinivalue_line(
        "markers", "windows_only: needs the real Windows APIs (skipped on other systems)"
    )


def pytest_collection_modifyitems(items: list[pytest.Item]) -> None:
    """Skip `windows_only` tests when the app is not running on Windows."""
    if IS_WINDOWS:
        return
    skip = pytest.mark.skip(reason="needs the real Windows APIs")
    for item in items:
        if "windows_only" in item.keywords:
            item.add_marker(skip)


@pytest.fixture(autouse=True)
def encryption_off_windows():  # noqa: ANN201
    """Off Windows there is no DPAPI, so give storage tests the AES-GCM sealer.

    A fixed fake key; the real macOS app will install a Keychain-backed one.
    """
    if IS_WINDOWS:
        yield
        return
    from smartclip import dpapi

    dpapi.use_sealer(dpapi.AesGcmSealer(bytes(range(dpapi.KEY_BYTES))))
    yield
    dpapi.use_sealer(None)


@pytest.fixture(autouse=True)
def flush_qt_deletions():  # noqa: ANN201
    """Finish every window deletion at the end of the test that asked for it.

    Tests call deleteLater() on their windows. Left alone, those deletions
    happen later, inside whichever test next runs the Qt event loop, where
    half-destroyed windows raise errors and starve that test's timers.
    """
    yield
    try:
        from PySide6.QtCore import QEvent
        from PySide6.QtWidgets import QApplication
    except ImportError:  # Qt is not installed: nothing to flush
        return
    app = QApplication.instance()
    if app is not None:
        app.sendPostedEvents(None, QEvent.Type.DeferredDelete)
        app.processEvents()
