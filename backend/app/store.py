"""Case storage in SQLite, encrypted record by record.

The database file shows case numbers and nothing else. In demo mode it lives in
memory with a random key, so nothing is ever written to disk.
"""

from __future__ import annotations

import hmac
import os
import sqlite3
import threading
from contextlib import contextmanager
from typing import Iterator

from . import settings
from .crypto import Tampered, Vault, new_master_key
from .models import AuditEntry, Case

SCHEMA = """
CREATE TABLE IF NOT EXISTS cases (id TEXT PRIMARY KEY, number INTEGER UNIQUE NOT NULL, body BLOB NOT NULL);
CREATE TABLE IF NOT EXISTS pages (case_id TEXT NOT NULL, doc INTEGER NOT NULL, page INTEGER NOT NULL, image BLOB NOT NULL,
                                  PRIMARY KEY (case_id, doc, page));
CREATE TABLE IF NOT EXISTS users (id TEXT PRIMARY KEY, body BLOB NOT NULL);
CREATE TABLE IF NOT EXISTS answers (id TEXT PRIMARY KEY, body BLOB NOT NULL);
"""

FIRST_NUMBER = 142


class CaseStore:
    def __init__(self, vault: Vault, path: str = ":memory:") -> None:
        self._vault = vault
        self._lock = threading.RLock()
        self._db = sqlite3.connect(path, check_same_thread=False)
        self._db.execute("PRAGMA secure_delete = ON")
        self._db.executescript(SCHEMA)

    # --- cases ---------------------------------------------------------------

    def add(self, case: Case, pages: dict[tuple[int, int], bytes] | None = None) -> Case:
        """Give the case the next number and store it with its page images."""
        with self._lock, self._db:
            number = self._db.execute("SELECT COALESCE(MAX(number) + 1, ?) FROM cases", (FIRST_NUMBER,)).fetchone()[0]
            case.id = f"KYC-{number:04d}"
            self._db.execute("INSERT INTO cases VALUES (?, ?, ?)", (case.id, number, self._seal(case)))
            for (doc, page), image in (pages or {}).items():
                self._db.execute("INSERT INTO pages VALUES (?, ?, ?, ?)",
                                 (case.id, doc, page, self._vault.seal(f"pages/{case.id}/{doc}/{page}", image)))
        return case

    def get(self, case_id: str) -> Case | None:
        with self._lock:
            row = self._db.execute("SELECT body FROM cases WHERE id = ?", (case_id,)).fetchone()
        return self._open(case_id, row[0]) if row else None

    @contextmanager
    def edit(self, case_id: str) -> Iterator[Case | None]:
        """Load a case, let the caller change it, and save it if no error was raised."""
        with self._lock:
            case = self.get(case_id)
            yield case
            if case is not None:
                with self._db:
                    self._db.execute("UPDATE cases SET body = ? WHERE id = ?", (self._seal(case), case_id))

    def all(self) -> list[Case]:
        with self._lock:
            rows = self._db.execute("SELECT id, body FROM cases ORDER BY number DESC").fetchall()
        return [self._open(cid, body) for cid, body in rows]

    def page_image(self, case_id: str, doc: int, page: int) -> bytes | None:
        with self._lock:
            row = self._db.execute("SELECT image FROM pages WHERE case_id = ? AND doc = ? AND page = ?",
                                   (case_id, doc, page)).fetchone()
        return self._vault.open(f"pages/{case_id}/{doc}/{page}", row[0]) if row else None

    # --- language model answers, so the same document always gives the same result ---

    def answer(self, question: str) -> str | None:
        key = self._vault.fingerprint(question)
        with self._lock:
            row = self._db.execute("SELECT body FROM answers WHERE id = ?", (key,)).fetchone()
        return self._vault.open(f"answers/{key}", row[0]).decode() if row else None

    def remember(self, question: str, answer: str) -> None:
        key = self._vault.fingerprint(question)
        with self._lock, self._db:
            self._db.execute("INSERT OR IGNORE INTO answers VALUES (?, ?)",
                             (key, self._vault.seal(f"answers/{key}", answer.encode())))

    # --- users ---------------------------------------------------------------

    def set_password(self, user: str, password_hash: str) -> None:
        key = self._vault.fingerprint(f"user:{user}")
        with self._lock, self._db:
            self._db.execute("INSERT OR REPLACE INTO users VALUES (?, ?)",
                             (key, self._vault.seal(f"users/{key}", password_hash.encode())))

    def password_hash(self, user: str) -> str | None:
        key = self._vault.fingerprint(f"user:{user}")
        with self._lock:
            row = self._db.execute("SELECT body FROM users WHERE id = ?", (key,)).fetchone()
        return self._vault.open(f"users/{key}", row[0]).decode() if row else None

    # --- sealing and the audit chain -----------------------------------------

    @staticmethod
    def _content(entry: AuditEntry) -> str:
        return entry.model_dump_json(exclude={"seal"})

    def _seal(self, case: Case) -> bytes:
        previous = ""
        for entry in case.audit:
            expected = self._vault.chain(case.id, previous, self._content(entry))
            if entry.seal and not hmac.compare_digest(entry.seal, expected):
                raise Tampered(f"audit log of {case.id}")
            entry.seal = previous = expected
        return self._vault.seal(f"cases/{case.id}", case.model_dump_json().encode())

    def _open(self, case_id: str, body: bytes) -> Case:
        case = Case.model_validate_json(self._vault.open(f"cases/{case_id}", body))
        previous = ""
        for entry in case.audit:
            if not hmac.compare_digest(entry.seal or "", self._vault.chain(case_id, previous, self._content(entry))):
                raise Tampered(f"audit log of {case_id}")
            previous = entry.seal
        return case


def open_store() -> CaseStore:
    """The store for the configured mode. Anything unclear stops the application."""
    if settings.MODE == "demo":
        return CaseStore(Vault(new_master_key(), "demo"))
    if settings.MODE != "pilot":
        raise ValueError("KYC_MODE must be 'demo' or 'pilot'")
    missing = [n for n, v in (("KYC_MASTER_KEY", settings.MASTER_KEY), ("KYC_DEPLOYMENT", settings.DEPLOYMENT),
                              ("KYC_DATABASE", settings.DATABASE)) if not v]
    if missing:
        raise ValueError(f"Pilot mode needs {', '.join(missing)}")
    os.close(os.open(settings.DATABASE, os.O_CREAT | os.O_RDWR, 0o600))  # readable by this account only
    store = CaseStore(Vault(settings.MASTER_KEY, settings.DEPLOYMENT), settings.DATABASE)
    store.all()  # fails here, not later, if the key does not fit the data
    return store
