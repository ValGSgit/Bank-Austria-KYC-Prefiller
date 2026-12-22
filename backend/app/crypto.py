"""Encryption at rest and a tamper-evident audit log.

Every library here is public, and that is fine: the protection is the master
key, which belongs to the bank and never enters this repository. Separate keys
are derived from it for each purpose, bound to this deployment's name, so data
from another installation of the same software cannot be read or replayed here.

- AES-256-GCM encrypts and authenticates every stored record. The record's own
  place (table and id) is authenticated too, so rows cannot be swapped.
- Each audit entry carries an HMAC over its content and the previous entry's
  HMAC. Changing, removing or reordering an entry breaks the chain.
"""

from __future__ import annotations

import base64
import hashlib
import hmac
import os

from cryptography.exceptions import InvalidTag
from cryptography.hazmat.primitives import hashes
from cryptography.hazmat.primitives.ciphers.aead import AESGCM
from cryptography.hazmat.primitives.kdf.hkdf import HKDF

NONCE = 12


class Tampered(Exception):
    """Stored data was changed outside the application, or the key is wrong."""


def new_master_key() -> str:
    return base64.urlsafe_b64encode(os.urandom(32)).decode()


class Vault:
    def __init__(self, master_key: str, deployment: str):
        try:
            master = base64.urlsafe_b64decode(master_key)
        except ValueError as e:
            raise ValueError("KYC_MASTER_KEY is not valid base64") from e
        if len(master) != 32:
            raise ValueError("KYC_MASTER_KEY must be 32 random bytes; create one with: python -m scripts.new_key")
        self._data = AESGCM(self._derive(master, deployment, "data"))
        self._audit = self._derive(master, deployment, "audit")

    @staticmethod
    def _derive(master: bytes, deployment: str, purpose: str) -> bytes:
        return HKDF(hashes.SHA256(), 32, salt=None, info=f"kyc-prefill/{deployment}/{purpose}".encode()).derive(master)

    def seal(self, place: str, data: bytes) -> bytes:
        nonce = os.urandom(NONCE)
        return nonce + self._data.encrypt(nonce, data, place.encode())

    def open(self, place: str, sealed: bytes) -> bytes:
        try:
            return self._data.decrypt(sealed[:NONCE], sealed[NONCE:], place.encode())
        except InvalidTag as e:
            raise Tampered(place) from e

    def chain(self, case_id: str, previous: str, content: str) -> str:
        message = "\x00".join((case_id, previous, content)).encode()
        return hmac.new(self._audit, message, hashlib.sha256).hexdigest()

    def fingerprint(self, text: str) -> str:
        """Keyed hash for cache lookups: reveals nothing about the text without the key."""
        return hmac.new(self._audit, b"cache\x00" + text.encode(), hashlib.sha256).hexdigest()
