"""Which operating system the app is running on.

Part of the macOS port (CLAUDE.md section 18, stage 1). Modules that call
Windows-only APIs import them only when IS_WINDOWS is true, so the package can
be imported on other systems. That is all this stage does: nothing on macOS
has been written or tested yet, and Claude cannot test anything on macOS.
"""

import sys

IS_WINDOWS = sys.platform == "win32"
IS_MACOS = sys.platform == "darwin"


class UnsupportedPlatformError(RuntimeError):
    """A Windows-only feature was used on another system. Carries no data."""

    def __init__(self, feature: str) -> None:
        super().__init__(f"{feature} is only available on Windows")
