"""app.main() with stand-in platform services: order, restart, refusals. Fake data only.

Each run is a separate process, because main() installs logging and crash
handlers and owns the Qt application.
"""

import os
import subprocess
import sys
import textwrap
from pathlib import Path

_PROGRAM = textwrap.dedent(
    """
    import sys
    from datetime import datetime, timezone
    from pathlib import Path

    data, mode = Path(sys.argv[1]), sys.argv[2]
    sys.argv = ["smartclip", "--background"]

    from PySide6.QtCore import QTimer
    from PySide6.QtWidgets import QApplication, QMessageBox

    from smartclip import app, config, dpapi, platform_services
    from smartclip.listener import ClipboardEvent

    config.app_data_dir = lambda: data
    QMessageBox.critical = QMessageBox.information = lambda *a: print("message")

    class Lock:
        def acquire(self):
            print("lock")
            return mode != "second"

        def release(self):
            print("released")

    def encryption(files):
        print("encryption", "database-exists" if files[0].exists() else "no-database")
        if mode == "nokey":
            raise dpapi.DpapiError("fake refusal")
        if not dpapi.IS_WINDOWS:
            dpapi.use_sealer(dpapi.AesGcmSealer(bytes(range(32))))

    class Listener:
        def __init__(self, events, gate):
            self.events = events

        def start(self):
            print("listener")
            if mode == "first":
                self.events.put(
                    ClipboardEvent("fake note", 1, datetime.now(timezone.utc))
                )

        def stop(self):
            print("listener-stopped")

        def request_capture_clear(self, sequence):
            return True

        def request_copy_back(self, text, sensitive):
            return None

        def request_force_save(self):
            return True

    services = platform_services.PlatformServices(
        name="fake",
        instance_guard=lambda _folder: Lock(),
        autostart_switches=list,
        setup_encryption=encryption,
        listener=Listener,
        sequence_number=lambda: lambda: 1,
        capture_backend=lambda: None,
        history_cleaner=lambda _digest: None,
        paster=lambda: None,
        hotkeys=lambda _bindings: platform_services.NoHotkeys(),
    )

    def finish():
        for widget in QApplication.topLevelWidgets():
            backend = getattr(widget, "backend", getattr(widget, "_backend", None))
            if backend is not None:
                print("items", [item.payload.content for item in backend.items()])
        QApplication.quit()

    QTimer.singleShot(0, lambda: QTimer.singleShot(500, finish))
    print("exit", app.main(services))
    """
)


def run(data: Path, mode: str) -> list[str]:
    result = subprocess.run(
        [sys.executable, "-c", _PROGRAM, str(data), mode],
        capture_output=True,
        text=True,
        env={**os.environ, "PYTHONPATH": "src", "QT_QPA_PLATFORM": "offscreen"},
        timeout=60,
    )
    assert result.returncode == 0, result.stderr[-1500:]
    return result.stdout.splitlines()


def test_a_copy_is_still_there_after_a_restart(tmp_path: Path) -> None:
    first = run(tmp_path, "first")
    assert first == [
        "lock", "encryption no-database", "listener", "items ['fake note']",
        "listener-stopped", "released", "exit 0",
    ]  # fmt: skip
    second = run(tmp_path, "again")
    assert "encryption database-exists" in second and "items ['fake note']" in second


def test_no_key_means_no_database(tmp_path: Path) -> None:
    assert run(tmp_path, "nokey") == ["lock", "encryption no-database", "message", "exit 1"]
    assert not (tmp_path / "items.db").exists()


def test_a_second_copy_touches_nothing(tmp_path: Path) -> None:
    assert run(tmp_path, "second") == ["lock", "message", "exit 1"]
    assert not (tmp_path / "items.db").exists()
