"""Encryption at rest and a tamper-evident audit log.

Every library here is public, and that is fine: the protection is the master
key, which belongs to the bank and never enters this repository. Separate keys
are derived from it for each purpose, bound to this deployment's name, so data
from another installation of the same software cannot be read or replayed here.

- AES-256-GCM encrypts and authenticates every stored record. The record's own
  place (table and id) is authenticated too, so rows cannot be swapped.
- Each audit entry carries an HMAC over its content and the previous entry's
  HMAC. Changing, removing or reordering an entry breaks the chain.
- Each record starts with a header: the method used and the key's id. So a new
  method or key can be brought in later without guessing how old data was sealed.

Only symmetric methods with 256-bit keys are used. The post-quantum standards
(FIPS 203 to 205) replace public-key methods, and there are none here.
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

MAGIC = b"KYC"
AES_256_GCM = 1        # method number, stored in every record; never reuse a number for something else
KEY_ID, NONCE = 4, 12
HEADER = len(MAGIC) + 1 + KEY_ID


class Tampered(Exception):
    """Stored data was changed outside the application."""


class WrongKey(Tampered):
    """The record names another key. Its content was not looked at."""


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
        self.deployment = deployment
        self._data = AESGCM(self._derive(master, deployment, "data"))
        self._audit = self._derive(master, deployment, "audit")
        self.key_id = self._derive(master, deployment, "id")[:KEY_ID]  # not secret; says nothing about the key

    @staticmethod
    def _derive(master: bytes, deployment: str, purpose: str) -> bytes:
        return HKDF(hashes.SHA256(), 32, salt=None, info=f"kyc-prefill/{deployment}/{purpose}".encode()).derive(master)

    def seal(self, place: str, data: bytes) -> bytes:
        header, nonce = MAGIC + bytes([AES_256_GCM]) + self.key_id, os.urandom(NONCE)
        return header + nonce + self._data.encrypt(nonce, data, header + place.encode())

    def open(self, place: str, sealed: bytes) -> bytes:
        header, nonce, body = sealed[:HEADER], sealed[HEADER:HEADER + NONCE], sealed[HEADER + NONCE:]
        if header[:-KEY_ID] != MAGIC + bytes([AES_256_GCM]):
            raise Tampered(f"{place}: unknown format")
        if header[-KEY_ID:] != self.key_id:
            raise WrongKey(f"{place}: sealed with key {header[-KEY_ID:].hex()}, this is key {self.key_id.hex()}")
        try:
            return self._data.decrypt(nonce, body, header + place.encode())
        except (InvalidTag, ValueError) as e:
            raise Tampered(place) from e

    def chain(self, case_id: str, previous: str, content: str) -> str:
        message = "\x00".join((case_id, previous, content)).encode()
        return hmac.new(self._audit, message, hashlib.sha256).hexdigest()

    def fingerprint(self, digest: str) -> str:
        """Keyed hash for lookups: reveals nothing about the text without the key."""
        return hmac.new(self._audit, b"lookup\x00" + digest.encode(), hashlib.sha256).hexdigest()


def digest(text: str) -> str:
    """Plain hash. Stored only inside encrypted records, so lookups can be rebuilt under a new key."""
    return hashlib.sha256(text.encode()).hexdigest()
