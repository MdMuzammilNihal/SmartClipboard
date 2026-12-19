"""The macOS Keychain as the place for the encryption key (dpapi.KeyStore).

SECURITY REVIEW (owner): owner's decision 2026-12-19: call Security.framework
through ctypes, so no new dependency is needed.

- The key is one generic-password item in the user's login Keychain. It is not
  marked synchronizable, so it is not sent to iCloud Keychain.
- Only "item not found" means there is no key. A locked Keychain, a refused
  prompt or any other status raises DpapiError, so a new key is never made
  because reading the old one failed.
- open_key() also refuses to make a key while the app's encrypted files exist.
  A new key could not read them, and cleanup later deletes unreadable rows.
- save() only adds. It never overwrites an existing key.
- Errors carry the numeric Keychain status and never the key.
- Run from source, the Keychain trusts the Python program, not this app, so
  other scripts run by the same Python may be able to read the key. A changed
  Python may be asked for permission again.

Not used by the app yet: the Mac start-up is not wired.
"""

import ctypes
from collections.abc import Iterable
from pathlib import Path
from typing import Protocol

from smartclip import dpapi

SERVICE = "com.smartclipboard.app"
ACCOUNT = "encryption-key"

# OSStatus values from Apple's SecBase.h.
ERR_SUCCESS = 0
ERR_ITEM_NOT_FOUND = -25300


class KeychainApi(Protocol):
    """The two Keychain calls used. Tests supply a fake."""

    def copy(self, service: str, account: str) -> tuple[int, bytes | None]:
        """Return (status, data) for the item."""

    def add(self, service: str, account: str, data: bytes) -> int:
        """Add the item. Returns the status; fails if it already exists."""


class MacKeyStore:
    """dpapi.KeyStore on top of the Keychain."""

    def __init__(
        self,
        api: KeychainApi | None = None,
        service: str = SERVICE,
        account: str = ACCOUNT,
    ) -> None:
        self._api = api or SecurityFramework()
        self._service = service
        self._account = account

    def load(self) -> bytes | None:
        """The stored key, or None only if the Keychain says there is no item."""
        status, data = self._api.copy(self._service, self._account)
        if status == ERR_ITEM_NOT_FOUND:
            return None
        if status != ERR_SUCCESS or data is None:
            raise dpapi.DpapiError(f"the Keychain key could not be read (status {status})")
        return data

    def save(self, key: bytes) -> None:
        status = self._api.add(self._service, self._account, key)
        if status != ERR_SUCCESS:
            raise dpapi.DpapiError(f"the Keychain key could not be saved (status {status})")


def open_key(store: dpapi.KeyStore, encrypted_files: Iterable[Path]) -> bytes:
    """The stored key, or a new one on a first run.

    `encrypted_files` are the files only the old key can read. If there is no
    key but one of them exists, raise DpapiError and create nothing.
    """
    if store.load() is None and any(path.exists() for path in encrypted_files):
        raise dpapi.DpapiError("saved data exists but its Keychain key is missing")
    return dpapi.load_or_create_key(store)


class SecurityFramework:
    """The real calls through ctypes. Needs a Mac."""

    _UTF8 = 0x08000100  # kCFStringEncodingUTF8

    def __init__(self) -> None:
        cf = ctypes.CDLL("/System/Library/Frameworks/CoreFoundation.framework/CoreFoundation")
        security = ctypes.CDLL("/System/Library/Frameworks/Security.framework/Security")
        ref = ctypes.c_void_p
        index = ctypes.c_long

        def declare(function, result, *arguments):  # noqa: ANN001, ANN002, ANN202
            function.restype = result
            function.argtypes = list(arguments)
            return function

        self._string = declare(
            cf.CFStringCreateWithCString, ref, ref, ctypes.c_char_p, ctypes.c_uint32
        )
        self._data = declare(cf.CFDataCreate, ref, ref, ctypes.c_char_p, index)
        self._data_length = declare(cf.CFDataGetLength, index, ref)
        self._data_pointer = declare(cf.CFDataGetBytePtr, ref, ref)
        self._dictionary = declare(
            cf.CFDictionaryCreate,
            ref, ref, ctypes.POINTER(ref), ctypes.POINTER(ref), index, ref, ref,
        )
        self._release = declare(cf.CFRelease, None, ref)
        self._copy_matching = declare(
            security.SecItemCopyMatching, ctypes.c_int32, ref, ctypes.POINTER(ref)
        )
        self._add = declare(security.SecItemAdd, ctypes.c_int32, ref, ref)
        self._delete = declare(security.SecItemDelete, ctypes.c_int32, ref)
        self._key_callbacks = ctypes.addressof(
            ctypes.c_char.in_dll(cf, "kCFTypeDictionaryKeyCallBacks")
        )
        self._value_callbacks = ctypes.addressof(
            ctypes.c_char.in_dll(cf, "kCFTypeDictionaryValueCallBacks")
        )
        self._true = ref.in_dll(cf, "kCFBooleanTrue").value
        self._constant = lambda name: ref.in_dll(security, name).value

    def copy(self, service: str, account: str) -> tuple[int, bytes | None]:
        query, owned = self._query(service, account)
        query["kSecReturnData"] = self._true
        query["kSecMatchLimit"] = self._constant("kSecMatchLimitOne")
        result = ctypes.c_void_p()
        dictionary = self._make_dictionary(query)
        try:
            status = self._copy_matching(dictionary, ctypes.byref(result))
            if status != ERR_SUCCESS or not result.value:
                return status, None
            length = self._data_length(result)
            return status, ctypes.string_at(self._data_pointer(result), length)
        finally:
            self._free(dictionary, result.value, *owned)

    def add(self, service: str, account: str, data: bytes) -> int:
        query, owned = self._query(service, account)
        value = self._data(None, data, len(data))
        query["kSecValueData"] = value
        dictionary = self._make_dictionary(query)
        try:
            return self._add(dictionary, None)
        finally:
            self._free(dictionary, value, *owned)

    def delete(self, service: str, account: str) -> int:
        """Remove the item. Only the real-Keychain test uses this."""
        query, owned = self._query(service, account)
        dictionary = self._make_dictionary(query)
        try:
            return self._delete(dictionary)
        finally:
            self._free(dictionary, *owned)

    def _query(self, service: str, account: str) -> tuple[dict, list]:
        """The attributes that name the item, and the objects to release."""
        owned = [self._string(None, text.encode("utf-8"), self._UTF8) for text in (service, account)]
        query = {
            "kSecClass": self._constant("kSecClassGenericPassword"),
            "kSecAttrService": owned[0],
            "kSecAttrAccount": owned[1],
        }
        return query, owned

    def _make_dictionary(self, query: dict) -> int:
        kind = ctypes.c_void_p * len(query)
        keys = kind(*(self._constant(name) for name in query))
        values = kind(*query.values())
        return self._dictionary(
            None, keys, values, len(query), self._key_callbacks, self._value_callbacks
        )

    def _free(self, *objects: int | None) -> None:
        for item in objects:
            if item:
                self._release(item)
