"""Build dist/Smart Clipboard.app.

    .venv/bin/python -m pip install -e ".[ui,package]"
    .venv/bin/python packaging/build_mac.py
"""

import os
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
BUILD = ROOT / "build"
APP = ROOT / "dist" / "Smart Clipboard.app"


def make_icns() -> None:
    """The app icon, drawn by the same code as the tray icon."""
    os.environ["QT_QPA_PLATFORM"] = "offscreen"
    sys.path.insert(0, str(ROOT / "src"))
    from PySide6.QtGui import QGuiApplication

    from smartclip.ui.tray import draw_icon

    _qt = QGuiApplication.instance() or QGuiApplication([])
    iconset = BUILD / "SmartClipboard.iconset"
    iconset.mkdir(parents=True, exist_ok=True)
    for size in (16, 32, 128, 256, 512):
        for scale, suffix in ((1, ""), (2, "@2x")):
            path = iconset / f"icon_{size}x{size}{suffix}.png"
            if not draw_icon(size * scale, paused=False).save(str(path)):
                raise SystemExit("could not draw the icon")
    subprocess.run(
        ["iconutil", "-c", "icns", str(iconset), "-o", str(BUILD / "SmartClipboard.icns")],
        check=True,
    )


def main() -> int:
    if sys.platform != "darwin":
        raise SystemExit("this builds the macOS app and needs a Mac")
    make_icns()
    env = {**os.environ, "QT_QPA_PLATFORM": "offscreen"}
    subprocess.run(
        [sys.executable, "-m", "PyInstaller", "--noconfirm", "--log-level", "WARN",
         "--distpath", str(ROOT / "dist"), "--workpath", str(BUILD / "work"),
         str(ROOT / "packaging" / "mac.spec")],
        check=True,
        env=env,
    )
    subprocess.run([str(APP / "Contents" / "MacOS" / "SmartClipboard"), "--self-check"], check=True)
    print(f"built: {APP}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
