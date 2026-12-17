"""Thin wrapper around Windows DPAPI (CryptProtectData / CryptUnprotectData).

SECURITY REVIEW (owner): this module is the only place encryption happens.
No custom cryptography is used; Windows does all of it.

Choices made here, and why:

- No description string is passed to CryptProtectData. Windows stores the
  description unencrypted inside the blob, so anything put there would be
  readable by whoever holds the database file.
- No "optional entropy" (a second secret mixed into the key) is used. The only
  value we could supply is a constant in this public source code, which would
  add nothing against an attacker who can read the code.
- CRYPTPROTECT_UI_FORBIDDEN is set so Windows never shows a prompt; the call
  fails instead. A background app must not pop up dialogs.
- Errors are re-raised as DpapiError with a fixed message and no chained
  cause, so no data can travel in an exception message or traceback.

What this does not do: it does not protect against malware or anyone running
as the same Windows user, because DPAPI will decrypt for any process running
under that account.

macOS (CLAUDE.md section 18; owner approved `cryptography` on 2026-12-17).
NOT RUN ON A MAC. macOS has no DPAPI, so there protect() and unprotect() use
AesGcmSealer: AES-256-GCM from the `cryptography` package with a random
256-bit key. No custom cryptography: the cipher, its authentication tag and
the key generation are all the library's. Choices:

- Blob layout: one version byte, a 12-byte random nonce, then the library's
  ciphertext with its 16-byte tag. A fresh nonce per call; random 96-bit
  nonces are safe for far more items than this app will ever store.
- A fixed associated-data label is authenticated with every blob, so a blob
  from another program using the same key would be refused.
- Any failure (wrong key, changed or cut blob, unknown version) raises
  DpapiError with a fixed message, exactly like the Windows path.
- The key is meant to live in the macOS Keychain (KeyStore below). The real
  Keychain store is not written yet: it needs a Mac. Until the app installs
  a sealer with use_sealer(), protect() refuses on macOS.
- Known limits, as on Windows: the key sits in this process's memory while
  the app runs, Python cannot reliably wipe it, and anything running as the
  same user that can read the Keychain item can decrypt.
"""

import os
from typing import Protocol

from smartclip.osapi import IS_WINDOWS

if IS_WINDOWS:
    import pywintypes
    import win32crypt

_CRYPTPROTECT_UI_FORBIDDEN = 0x01

# AES-GCM blob layout (macOS).
BLOB_VERSION = 1
KEY_BYTES = 32  # AES-256
NONCE_BYTES = 12
TAG_BYTES = 16
_ASSOCIATED_DATA = b"smartclip-sealed-v1"


class DpapiError(Exception):
    """Data could not be protected or unprotected. Never carries the data."""


class KeyStore(Protocol):
    """Where the macOS key is kept (the Keychain). Tests supply a fake."""

    def load(self) -> bytes | None:
        """Return the stored key, or None if there is none yet."""

    def save(self, key: bytes) -> None:
        """Store a new key."""


class AesGcmSealer:
    """AES-256-GCM with one key, through the `cryptography` package."""

    def __init__(self, key: bytes) -> None:
        if len(key) != KEY_BYTES:
            raise DpapiError("the key has the wrong length")
        # Imported here so the Windows app never loads it.
        from cryptography.hazmat.primitives.ciphers.aead import AESGCM

        self._aead = AESGCM(key)

    def protect(self, plaintext: bytes) -> bytes:
        nonce = os.urandom(NONCE_BYTES)
        try:
            sealed = self._aead.encrypt(nonce, plaintext, _ASSOCIATED_DATA)
        except (ValueError, OverflowError):
            raise DpapiError("encryption failed") from None
        return bytes([BLOB_VERSION]) + nonce + sealed

    def unprotect(self, blob: bytes) -> bytes:
        from cryptography.exceptions import InvalidTag

        if len(blob) < 1 + NONCE_BYTES + TAG_BYTES or blob[0] != BLOB_VERSION:
            raise DpapiError("decryption failed")
        nonce = blob[1 : 1 + NONCE_BYTES]
        try:
            return self._aead.decrypt(nonce, blob[1 + NONCE_BYTES :], _ASSOCIATED_DATA)
        except (InvalidTag, ValueError, OverflowError):
            raise DpapiError("decryption failed") from None


def load_or_create_key(store: KeyStore) -> bytes:
    """Return the stored key, or make, store and return a new random one.

    A stored key of the wrong length raises DpapiError and is never replaced:
    replacing it would make every existing item unreadable (same rule as the
    dedupe key, owner's decision 2026-11-18).
    """
    key = store.load()
    if key is None:
        from cryptography.hazmat.primitives.ciphers.aead import AESGCM

        key = AESGCM.generate_key(bit_length=KEY_BYTES * 8)
        store.save(key)
        return key
    if len(key) != KEY_BYTES:
        raise DpapiError("the stored key is unreadable")
    return key


# The sealer used on systems without DPAPI. Set once at start-up.
_sealer: AesGcmSealer | None = None


def use_sealer(sealer: AesGcmSealer | None) -> None:
    """Install (or, with None, remove) the sealer used where there is no DPAPI.

    Ignored on Windows, which always uses DPAPI.
    """
    global _sealer
    _sealer = sealer


def protect(plaintext: bytes) -> bytes:
    """Encrypt bytes so only this account on this computer can read them."""
    if not IS_WINDOWS:
        if _sealer is None:
            raise DpapiError("no encryption is set up on this system")
        return _sealer.protect(plaintext)
    try:
        return win32crypt.CryptProtectData(
            plaintext, None, None, None, None, _CRYPTPROTECT_UI_FORBIDDEN
        )
    except pywintypes.error:
        raise DpapiError("CryptProtectData failed") from None


def unprotect(blob: bytes) -> bytes:
    """Decrypt a blob made by protect(). Raises DpapiError if it cannot."""
    if not IS_WINDOWS:
        if _sealer is None:
            raise DpapiError("no encryption is set up on this system")
        return _sealer.unprotect(blob)
    try:
        _description, plaintext = win32crypt.CryptUnprotectData(
            blob, None, None, None, _CRYPTPROTECT_UI_FORBIDDEN
        )
    except pywintypes.error:
        raise DpapiError("CryptUnprotectData failed") from None
    return plaintext
