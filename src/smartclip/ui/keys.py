"""How key combinations are written on screen.

Qt treats "Ctrl" in a window shortcut as the Command key on macOS, while the
global hotkeys (mac/hotkeys.py) use the real Control key. So the same text is
shown differently in the two places. Windows text is returned unchanged.
"""

from smartclip.osapi import IS_MACOS

# Shortcuts whose Mac wording is not a simple rename of the modifiers.
_MAC_SPECIAL = {
    "Shift+Del": "Shift+Fn+Delete",  # a Mac's Delete key is Backspace
    "Shift+F10 or Menu key": "Shift+Fn+F10 or right-click",
}


def shown(keys: str, is_macos: bool = IS_MACOS) -> str:
    """A shortcut that works inside the app's windows."""
    if not is_macos:
        return keys
    return _MAC_SPECIAL.get(keys) or keys.replace("Ctrl+", "Cmd+").replace("Alt+", "Option+")


def shown_global(keys: str, is_macos: bool = IS_MACOS) -> str:
    """A global hotkey."""
    if not is_macos:
        return keys
    return keys.replace("Ctrl+", "Control+").replace("Alt+", "Option+")
