"""Start at login on macOS, with a per-user LaunchAgent. NOT TESTED ON A MAC.

Counterpart of autostart.AutostartSwitch. It writes one plist file in
~/Library/LaunchAgents and deletes exactly that file when switched off. No
admin rights, nothing for other accounts. The plist runs this install's Python
with "-m smartclip --background", or the packaged app with "--background"
(it starts hidden).

Not done here: telling launchd to load or unload it. A LaunchAgents file is
loaded by macOS at the next login, which is what "start at login" needs.
Whether that is enough on current macOS versions must be checked on a Mac.
"""

import plistlib
import sys
from pathlib import Path

from smartclip import logsafe

LABEL = "com.smartclipboard.app"
BACKGROUND_FLAG = "--background"

_log = logsafe.get_logger("launchagent")


def agents_folder() -> Path:
    return Path.home() / "Library" / "LaunchAgents"


def plist_bytes(python: str | None = None) -> bytes:
    """The LaunchAgent file's contents."""
    # In the packaged app, sys.executable is the app itself: no "-m" to pass.
    module = [] if getattr(sys, "frozen", False) else ["-m", "smartclip"]
    return plistlib.dumps(
        {
            "Label": LABEL,
            "ProgramArguments": [python or sys.executable, *module, BACKGROUND_FLAG],
            "RunAtLoad": True,
            "KeepAlive": False,
        }
    )


class LaunchAgentSwitch:
    """The "Start at login" switch. Same shape as autostart.AutostartSwitch."""

    label = "Start at login"

    def __init__(self, folder: Path | None = None) -> None:
        self._folder = folder

    def _path(self) -> Path:
        return (self._folder or agents_folder()) / f"{LABEL}.plist"

    def is_on(self) -> bool:
        try:
            return self._path().exists()
        except OSError as error:
            logsafe.log_error(_log, "launchagent_read_failed", error)
            return False

    def set_on(self, on: bool) -> bool:
        """Write or delete the plist. Returns False if that failed."""
        try:
            path = self._path()
            if on:
                path.parent.mkdir(parents=True, exist_ok=True)
                path.write_bytes(plist_bytes())
            else:
                path.unlink(missing_ok=True)
        except OSError as error:
            logsafe.log_error(_log, "launchagent_change_failed", error, on=on)
            return False
        logsafe.log_event(_log, "launchagent_changed", on=on)
        return True
