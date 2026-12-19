"""Global hotkeys on macOS: parsing and the listener logic. Probed on a Mac 2026-12-19.

Text such as "Ctrl+Alt+V" becomes macOS key codes and modifier flags, and a
listener registers each hotkey with a backend and runs its callback when
pressed. The real backend is Carbon RegisterEventHotKey through ctypes: it
hears only the registered combinations, like Windows' RegisterHotKey, and on
macOS 26.5 needed no Accessibility or Input Monitoring permission. A global
key monitor was not used, since it would see every key press.

Names: the same config strings work on both systems. Ctrl is Control, Alt is
Option, Win (and Cmd) is Command, Shift is Shift. So "Ctrl+Alt+V" is
Control+Option+V on a Mac. Whether those combinations clash with other Mac
apps has not been checked.

Carbon delivers presses on the main thread, through Qt's event loop. Callbacks
must be quick and must not raise.
"""

import ctypes
import logging
from collections.abc import Callable, Mapping
from dataclasses import dataclass
from typing import Protocol

from smartclip import logsafe

_log = logsafe.get_logger("mac_hotkeys")

# Carbon modifier masks (cmdKey, shiftKey, optionKey, controlKey).
MOD_COMMAND = 0x0100
MOD_SHIFT = 0x0200
MOD_OPTION = 0x0800
MOD_CONTROL = 0x1000

_MODIFIERS = {
    "ctrl": MOD_CONTROL,
    "control": MOD_CONTROL,
    "alt": MOD_OPTION,
    "option": MOD_OPTION,
    "opt": MOD_OPTION,
    "shift": MOD_SHIFT,
    "win": MOD_COMMAND,
    "cmd": MOD_COMMAND,
    "command": MOD_COMMAND,
}

# kVK_ANSI_* virtual key codes (US layout positions; they do not follow the
# alphabet). Written from Apple's HIToolbox Events.h; check on a Mac.
_KEY_CODES = {
    "a": 0, "s": 1, "d": 2, "f": 3, "h": 4, "g": 5, "z": 6, "x": 7, "c": 8, "v": 9,
    "b": 11, "q": 12, "w": 13, "e": 14, "r": 15, "y": 16, "t": 17,
    "1": 18, "2": 19, "3": 20, "4": 21, "6": 22, "5": 23, "9": 25, "7": 26, "8": 28,
    "0": 29, "o": 31, "u": 32, "i": 34, "p": 35, "l": 37, "j": 38, "k": 40,
    "n": 45, "m": 46,
}  # fmt: skip
_F_KEY_CODES = {
    1: 122, 2: 120, 3: 99, 4: 118, 5: 96, 6: 97, 7: 98, 8: 100, 9: 101, 10: 109,
    11: 103, 12: 111, 13: 105, 14: 107, 15: 113, 16: 106, 17: 64, 18: 79, 19: 80, 20: 90,
}  # fmt: skip


class HotkeyError(Exception):
    """A hotkey text could not be understood."""


@dataclass(frozen=True)
class MacHotkey:
    """A key combination as macOS wants it."""

    modifiers: int
    key_code: int


def parse_hotkey(text: str) -> MacHotkey:
    """Turn text such as "Ctrl+Alt+S" into a MacHotkey.

    At least one modifier and one key (a letter, a digit, or F1 to F20) are
    required, so a plain key is never taken from every app.
    """
    parts = [part.strip().lower() for part in text.split("+")]
    if len(parts) < 2 or any(not part for part in parts):
        raise HotkeyError("a hotkey needs at least one modifier and one key")
    *modifier_names, key_name = parts
    modifiers = 0
    for name in modifier_names:
        if name not in _MODIFIERS:
            raise HotkeyError("unknown modifier")
        if modifiers & _MODIFIERS[name]:
            raise HotkeyError("modifier given twice")
        modifiers |= _MODIFIERS[name]
    return MacHotkey(modifiers=modifiers, key_code=_key_code(key_name))


def _key_code(name: str) -> int:
    if name in _KEY_CODES:
        return _KEY_CODES[name]
    if name.startswith("f") and name[1:].isdigit() and int(name[1:]) in _F_KEY_CODES:
        return _F_KEY_CODES[int(name[1:])]
    raise HotkeyError("unsupported key")


class HotkeyBackend(Protocol):
    """What the listener needs from the real system. Tests supply a fake."""

    def register(self, hotkey: MacHotkey, on_press: Callable[[], None]) -> bool:
        """Register one combination. False if it is taken or not allowed."""

    def close(self) -> None:
        """Unregister everything."""


class MacHotkeyListener:
    """Registers hotkeys through a backend and runs their callbacks.

    Same shape as hotkeys.HotkeyListener: start() returns the names that could
    not be registered; stop() unregisters.
    """

    def __init__(
        self,
        bindings: Mapping[str, tuple[MacHotkey, Callable[[], None]]],
        backend: HotkeyBackend,
    ) -> None:
        self._bindings = dict(bindings)
        self._backend = backend
        self._running = False

    @property
    def is_running(self) -> bool:
        return self._running

    def start(self) -> list[str]:
        if self._running:
            raise RuntimeError("hotkey listener already started")
        failed: list[str] = []
        for index, (name, (hotkey, callback)) in enumerate(self._bindings.items(), start=1):
            if self._backend.register(hotkey, self._guarded(index, callback)):
                logsafe.log_event(_log, "hotkey_registered", hotkey_id=index)
            else:
                failed.append(name)
                logsafe.log_event(
                    _log, "hotkey_register_failed", level=logging.WARNING, hotkey_id=index
                )
        self._running = True
        return failed

    def stop(self) -> None:
        if self._running:
            self._backend.close()
            self._running = False
            logsafe.log_event(_log, "hotkeys_stopped")

    @staticmethod
    def _guarded(index: int, callback: Callable[[], None]) -> Callable[[], None]:
        def run() -> None:
            logsafe.log_event(_log, "hotkey_pressed", hotkey_id=index)
            try:
                callback()
            except Exception as error:  # noqa: BLE001 - class name only is logged
                logsafe.log_error(_log, "hotkey_callback_failed", error, hotkey_id=index)

        return run


_HANDLER = ctypes.CFUNCTYPE(ctypes.c_int32, ctypes.c_void_p, ctypes.c_void_p, ctypes.c_void_p)


class _EventType(ctypes.Structure):
    _fields_ = [("event_class", ctypes.c_uint32), ("kind", ctypes.c_uint32)]


class _HotKeyID(ctypes.Structure):
    _fields_ = [("signature", ctypes.c_uint32), ("id", ctypes.c_uint32)]


def _four_chars(text: str) -> int:
    return int.from_bytes(text.encode("ascii"), "big")


class CarbonHotkeys:
    """HotkeyBackend through Carbon. Needs a Mac and a running application."""

    def __init__(self) -> None:
        carbon = ctypes.CDLL("/System/Library/Frameworks/Carbon.framework/Carbon")
        ref = ctypes.c_void_p
        carbon.GetApplicationEventTarget.restype = ref
        carbon.InstallEventHandler.argtypes = [
            ref, _HANDLER, ctypes.c_ulong, ctypes.POINTER(_EventType), ref, ctypes.POINTER(ref),
        ]
        carbon.RegisterEventHotKey.argtypes = [
            ctypes.c_uint32, ctypes.c_uint32, _HotKeyID, ref, ctypes.c_uint32,
            ctypes.POINTER(ref),
        ]
        carbon.UnregisterEventHotKey.argtypes = [ref]
        carbon.RemoveEventHandler.argtypes = [ref]
        carbon.GetEventParameter.argtypes = [
            ref, ctypes.c_uint32, ctypes.c_uint32, ref, ctypes.c_ulong, ref, ref,
        ]
        for function in (
            carbon.InstallEventHandler,
            carbon.RegisterEventHotKey,
            carbon.GetEventParameter,
        ):
            function.restype = ctypes.c_int32
        self._carbon = carbon
        self._target = carbon.GetApplicationEventTarget()
        self._callbacks: dict[int, Callable[[], None]] = {}
        self._registered: list[ctypes.c_void_p] = []
        self._handler_ref = ref()
        self._handler = _HANDLER(self._on_press)  # kept alive while installed
        pressed = _EventType(_four_chars("keyb"), 5)  # kEventHotKeyPressed
        if carbon.InstallEventHandler(
            self._target, self._handler, 1, ctypes.byref(pressed), None,
            ctypes.byref(self._handler_ref),
        ):
            raise HotkeyError("the hotkey handler could not be installed")

    def register(self, hotkey: MacHotkey, on_press: Callable[[], None]) -> bool:
        number = len(self._callbacks) + 1
        reference = ctypes.c_void_p()
        status = self._carbon.RegisterEventHotKey(
            hotkey.key_code,
            hotkey.modifiers,
            _HotKeyID(_four_chars("SClp"), number),
            self._target,
            0,
            ctypes.byref(reference),
        )
        if status:
            return False
        self._callbacks[number] = on_press
        self._registered.append(reference)
        return True

    def _on_press(self, _next: int, event: int, _data: int) -> int:
        pressed = _HotKeyID()
        status = self._carbon.GetEventParameter(
            event,
            _four_chars("----"),  # kEventParamDirectObject
            _four_chars("hkid"),  # typeEventHotKeyID
            None,
            ctypes.sizeof(pressed),
            None,
            ctypes.byref(pressed),
        )
        callback = None if status else self._callbacks.get(pressed.id)
        if callback is not None:
            callback()
        return 0

    def close(self) -> None:
        for reference in self._registered:
            self._carbon.UnregisterEventHotKey(reference)
        self._registered.clear()
        self._callbacks.clear()
        if self._handler_ref.value:
            self._carbon.RemoveEventHandler(self._handler_ref)
            self._handler_ref = ctypes.c_void_p()
