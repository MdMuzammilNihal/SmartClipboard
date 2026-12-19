"""The Keychain key store (macOS port). Fake keys only.

One test uses the real Keychain. It runs only on a Mac with
SMARTCLIP_REAL_KEYCHAIN_TESTS=1, under its own service name, and removes the
item it made.
"""

import os
import uuid
from pathlib import Path

import pytest

from smartclip import dpapi
from smartclip.mac.keychain import (
    ERR_ITEM_NOT_FOUND,
    ERR_SUCCESS,
    MacKeyStore,
    SecurityFramework,
    open_key,
)
from smartclip.osapi import IS_MACOS

FAKE_KEY = bytes(range(dpapi.KEY_BYTES))
ERR_DUPLICATE_ITEM = -25299


class FakeKeychain:
    def __init__(self, data: bytes | None = None, read_status: int = ERR_SUCCESS) -> None:
        self.data = data
        self.read_status = read_status
        self.adds = 0

    def copy(self, service: str, account: str) -> tuple[int, bytes | None]:
        if self.read_status != ERR_SUCCESS:
            return self.read_status, None
        if self.data is None:
            return ERR_ITEM_NOT_FOUND, None
        return ERR_SUCCESS, self.data

    def add(self, service: str, account: str, data: bytes) -> int:
        self.adds += 1
        if self.data is not None:
            return ERR_DUPLICATE_ITEM
        self.data = data
        return ERR_SUCCESS


def test_first_run_makes_a_key_and_later_runs_reuse_it(tmp_path: Path) -> None:
    keychain = FakeKeychain()
    key = open_key(MacKeyStore(keychain), [tmp_path / "items.db"])
    assert len(key) == dpapi.KEY_BYTES and keychain.data == key
    (tmp_path / "items.db").write_bytes(b"fake")
    assert open_key(MacKeyStore(keychain), [tmp_path / "items.db"]) == key
    assert keychain.adds == 1


# Refused prompt, wrong password, no interaction allowed, locked or missing.
@pytest.mark.parametrize("status", [-128, -25293, -25308, -25291])
def test_a_failed_read_never_makes_a_new_key(status: int) -> None:
    keychain = FakeKeychain(FAKE_KEY, read_status=status)
    with pytest.raises(dpapi.DpapiError, match=str(status)):
        open_key(MacKeyStore(keychain), [])
    assert keychain.adds == 0 and keychain.data == FAKE_KEY


@pytest.mark.parametrize("name", ["items.db", "dedupe.key"])
def test_a_missing_key_with_saved_data_is_refused(tmp_path: Path, name: str) -> None:
    (tmp_path / name).write_bytes(b"fake")
    keychain = FakeKeychain()
    with pytest.raises(dpapi.DpapiError, match="missing"):
        open_key(MacKeyStore(keychain), [tmp_path / "items.db", tmp_path / "dedupe.key"])
    assert keychain.adds == 0


def test_save_does_not_overwrite_and_errors_do_not_show_the_key() -> None:
    keychain = FakeKeychain(FAKE_KEY)
    with pytest.raises(dpapi.DpapiError) as caught:
        MacKeyStore(keychain).save(bytes(dpapi.KEY_BYTES))
    assert keychain.data == FAKE_KEY
    assert str(caught.value).endswith(f"(status {ERR_DUPLICATE_ITEM})")


@pytest.mark.skipif(
    not IS_MACOS or os.environ.get("SMARTCLIP_REAL_KEYCHAIN_TESTS") != "1",
    reason="writes to the real Keychain; set SMARTCLIP_REAL_KEYCHAIN_TESTS=1 on a Mac",
)
def test_real_keychain_round_trip() -> None:
    api = SecurityFramework()
    service = f"com.smartclipboard.test.{uuid.uuid4().hex}"
    store = MacKeyStore(api, service=service)
    try:
        assert store.load() is None
        key = open_key(store, [])
        assert store.load() == key
        with pytest.raises(dpapi.DpapiError):
            store.save(FAKE_KEY)
        assert store.load() == key
    finally:
        api.delete(service, "encryption-key")
    assert store.load() is None
