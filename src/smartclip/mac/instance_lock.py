"""One copy of the app at a time on macOS, with a lock file. NOT TESTED ON A MAC.

Counterpart of the named mutex on Windows (config.SINGLE_INSTANCE_NAME). The
first copy takes an exclusive lock on a file in the app's data folder and
keeps it while it runs; the operating system drops the lock if the app dies,
so a crash never leaves the app locked out. The file holds no data.
"""

from collections.abc import Callable
from pathlib import Path
from typing import IO

LOCK_FILE_NAME = "app.lock"


def _flock_nonblocking(handle: IO[bytes]) -> bool:
    """Try to lock a file exclusively without waiting. Needs a Unix system."""
    import fcntl  # not available on Windows, so imported only here

    try:
        fcntl.flock(handle, fcntl.LOCK_EX | fcntl.LOCK_NB)
    except OSError:
        return False
    return True


class InstanceLock:
    def __init__(
        self, folder: Path, locker: Callable[[IO[bytes]], bool] = _flock_nonblocking
    ) -> None:
        self._path = folder / LOCK_FILE_NAME
        self._locker = locker
        self._handle: IO[bytes] | None = None

    def acquire(self) -> bool:
        """True if this is the only copy. Keep the object alive while the app runs."""
        self._path.parent.mkdir(parents=True, exist_ok=True)
        handle = self._path.open("ab")
        if not self._locker(handle):
            handle.close()
            return False
        self._handle = handle
        return True

    def release(self) -> None:
        if self._handle is not None:
            self._handle.close()  # closing the file drops the lock
            self._handle = None
