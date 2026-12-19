"""What the packaged app runs. From source, use `python -m smartclip` instead."""

import sys

SELF_CHECK_FLAG = "--self-check"


def self_check() -> int:
    """Load what the bundle must contain, then exit.

    Opens no window and touches no saved data, clipboard or Keychain.
    """
    import AppKit  # noqa: F401
    import ApplicationServices  # noqa: F401
    import Quartz  # noqa: F401
    from PySide6.QtWidgets import QApplication

    import smartclip.app  # noqa: F401
    from smartclip import dpapi, platform_services
    from smartclip.mac import capture_guard, hotkeys, instance_lock, keychain  # noqa: F401
    from smartclip.mac import listener, paste, pasteboard, sourceapp  # noqa: F401
    from smartclip.ui import theme, typeface, window  # noqa: F401

    _qt = QApplication(sys.argv[:1])
    sealer = dpapi.AesGcmSealer(bytes(32))
    assert sealer is not None and platform_services.current().name == "macos"
    assert typeface.load_bundled_fonts(), "fonts missing"
    assert any(theme.ICON_DIR.glob("*.svg")), "icons missing"
    print("self-check ok")
    return 0


if __name__ == "__main__":
    if SELF_CHECK_FLAG in sys.argv[1:]:
        sys.exit(self_check())
    from smartclip.app import main

    sys.exit(main())
