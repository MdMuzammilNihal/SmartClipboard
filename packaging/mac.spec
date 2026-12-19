# PyInstaller recipe for "Smart Clipboard.app". Run packaging/build_mac.py.
# A menu bar app (LSUIElement: no Dock icon), signed ad hoc by PyInstaller.
from pathlib import Path

from PyInstaller.utils.hooks import collect_data_files

root = Path(SPECPATH).parent
icon = str(root / "build" / "SmartClipboard.icns")

a = Analysis(
    [str(root / "packaging" / "entry.py")],
    pathex=[str(root / "src")],
    datas=collect_data_files("smartclip.ui", includes=["fonts/*", "icons/*"]),
    # The app makes no network calls and uses none of these.
    excludes=["PySide6.QtNetwork", "PySide6.QtQml", "PySide6.QtQuick", "tkinter", "pytest"],
)
pyz = PYZ(a.pure)
exe = EXE(pyz, a.scripts, exclude_binaries=True, name="SmartClipboard", console=False)
files = COLLECT(exe, a.binaries, a.datas, name="SmartClipboard")
app = BUNDLE(
    files,
    name="Smart Clipboard.app",
    icon=icon,
    bundle_identifier="com.smartclipboard.app",
    version="0.1.0",
    info_plist={"LSUIElement": True, "NSHighResolutionCapable": True},
)
