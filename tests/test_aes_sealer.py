"""The macOS encryption (AES-256-GCM in dpapi.py), tested on Windows with fake data.

These prove the sealer and the macOS path of protect()/unprotect() behave;
they do not prove anything about the real Keychain, which is not written yet.
"""

import pytest

from smartclip import dpapi
from smartclip.dpapi import (
    BLOB_VERSION,
    KEY_BYTES,
    NONCE_BYTES,
    TAG_BYTES,
    AesGcmSealer,
    DpapiError,
    load_or_create_key,
)

FAKE_KEY = bytes(range(KEY_BYTES))
OTHER_KEY = bytes(reversed(range(KEY_BYTES)))
FAKE_TEXT = "fake-token-sk-NOTREAL-1234 and some fake note".encode()


class FakeKeyStore:
    def __init__(self, key: bytes | None = None) -> None:
        self.key = key
        self.saves = 0

    def load(self) -> bytes | None:
        return self.key

    def save(self, key: bytes) -> None:
        self.key = key
        self.saves += 1


def test_round_trip() -> None:
    sealer = AesGcmSealer(FAKE_KEY)
    blob = sealer.protect(FAKE_TEXT)
    assert sealer.unprotect(blob) == FAKE_TEXT


def test_blob_layout_and_no_plaintext_inside() -> None:
    blob = AesGcmSealer(FAKE_KEY).protect(FAKE_TEXT)
    assert blob[0] == BLOB_VERSION
    assert len(blob) == 1 + NONCE_BYTES + len(FAKE_TEXT) + TAG_BYTES
    assert FAKE_TEXT not in blob
    assert b"fake-token" not in blob


def test_same_text_gives_different_blobs() -> None:
    sealer = AesGcmSealer(FAKE_KEY)
    assert sealer.protect(FAKE_TEXT) != sealer.protect(FAKE_TEXT)


def test_empty_text_round_trips() -> None:
    sealer = AesGcmSealer(FAKE_KEY)
    assert sealer.unprotect(sealer.protect(b"")) == b""


@pytest.mark.parametrize("position", [0, 1, 1 + NONCE_BYTES, -1])
def test_any_changed_byte_fails_cleanly(position: int) -> None:
    sealer = AesGcmSealer(FAKE_KEY)
    blob = bytearray(sealer.protect(FAKE_TEXT))
    blob[position] ^= 0x01
    with pytest.raises(DpapiError) as caught:
        sealer.unprotect(bytes(blob))
    # Raised "from None", or with no exception in flight: no data travels along.
    assert caught.value.__context__ is None or caught.value.__suppress_context__
    assert "fake" not in str(caught.value)


@pytest.mark.parametrize("blob", [b"", b"\x01", bytes(1 + NONCE_BYTES + TAG_BYTES - 1)])
def test_short_or_empty_blob_fails_cleanly(blob: bytes) -> None:
    with pytest.raises(DpapiError):
        AesGcmSealer(FAKE_KEY).unprotect(blob)


def test_wrong_key_fails_cleanly() -> None:
    blob = AesGcmSealer(FAKE_KEY).protect(FAKE_TEXT)
    with pytest.raises(DpapiError) as caught:
        AesGcmSealer(OTHER_KEY).unprotect(blob)
    assert caught.value.__suppress_context__  # raised "from None": no cause shown


def test_error_message_never_contains_data() -> None:
    blob = AesGcmSealer(FAKE_KEY).protect(FAKE_TEXT)
    with pytest.raises(DpapiError) as caught:
        AesGcmSealer(OTHER_KEY).unprotect(blob)
    assert str(caught.value) == "decryption failed"


def test_key_of_wrong_length_is_refused() -> None:
    with pytest.raises(DpapiError):
        AesGcmSealer(b"short")


def test_load_or_create_key_makes_one_random_key_once() -> None:
    store = FakeKeyStore()
    key = load_or_create_key(store)
    assert len(key) == KEY_BYTES and store.saves == 1
    assert load_or_create_key(store) == key and store.saves == 1
    assert load_or_create_key(FakeKeyStore()) != key


def test_unreadable_stored_key_raises_and_is_not_replaced() -> None:
    store = FakeKeyStore(key=b"wrong length")
    with pytest.raises(DpapiError):
        load_or_create_key(store)
    assert store.key == b"wrong length" and store.saves == 0


def test_mac_path_uses_the_installed_sealer(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(dpapi, "IS_WINDOWS", False)
    monkeypatch.setattr(dpapi, "_sealer", None)
    with pytest.raises(DpapiError):
        dpapi.protect(FAKE_TEXT)  # nothing set up: refuses, never stores plaintext
    dpapi.use_sealer(AesGcmSealer(FAKE_KEY))
    blob = dpapi.protect(FAKE_TEXT)
    assert blob[0] == BLOB_VERSION
    assert dpapi.unprotect(blob) == FAKE_TEXT


@pytest.mark.windows_only
def test_windows_path_still_uses_dpapi_even_with_a_sealer(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(dpapi, "_sealer", AesGcmSealer(FAKE_KEY))
    blob = dpapi.protect(FAKE_TEXT)
    with pytest.raises(DpapiError):
        AesGcmSealer(FAKE_KEY).unprotect(blob)  # not an AES-GCM blob
    assert dpapi.unprotect(blob) == FAKE_TEXT


def test_storage_round_trips_on_the_mac_path(monkeypatch: pytest.MonkeyPatch, tmp_path) -> None:
    """Storage only calls protect/unprotect, so it works unchanged on the macOS path."""
    import sqlite3
    from contextlib import closing

    from smartclip.labels import Label
    from smartclip.storage import ItemPayload, Store

    monkeypatch.setattr(dpapi, "IS_WINDOWS", False)
    monkeypatch.setattr(dpapi, "_sealer", AesGcmSealer(FAKE_KEY))
    payload = ItemPayload(content="FAKE note sealed with AES-GCM", label=Label.NOTE)
    path = tmp_path / "items.db"
    with Store(path) as store:
        store.add(payload)
    with Store(path) as store:
        loaded = store.load_all()
    assert [item.payload for item in loaded.items] == [payload]
    with closing(sqlite3.connect(path)) as conn:
        (blob,) = conn.execute("SELECT payload FROM items").fetchone()
    assert blob[0] == BLOB_VERSION and b"FAKE note" not in blob
    # Another key cannot read it: the row is reported unreadable, no crash.
    monkeypatch.setattr(dpapi, "_sealer", AesGcmSealer(OTHER_KEY))
    with Store(path) as store:
        other = store.load_all()
    assert other.items == [] and len(other.failed_ids) == 1
