"""Case storage in SQLite, encrypted record by record.

The database file shows case numbers and nothing else. In demo mode it lives in
memory with a random key, so nothing is ever written to disk.
"""

from __future__ import annotations

import hmac
import json
import os
import sqlite3
import threading
from collections.abc import Iterator
from contextlib import contextmanager

from . import settings
from .crypto import Tampered, Vault, digest, new_master_key
from .models import AuditEntry, Case

SCHEMA = """
CREATE TABLE IF NOT EXISTS cases (id TEXT PRIMARY KEY, number INTEGER UNIQUE NOT NULL, body BLOB NOT NULL);
CREATE TABLE IF NOT EXISTS pages (case_id TEXT NOT NULL, doc INTEGER NOT NULL, page INTEGER NOT NULL, image BLOB NOT NULL,
                                  PRIMARY KEY (case_id, doc, page));
CREATE TABLE IF NOT EXISTS users (id TEXT PRIMARY KEY, body BLOB NOT NULL);
CREATE TABLE IF NOT EXISTS answers (id TEXT PRIMARY KEY, body BLOB NOT NULL);
"""

FIRST_NUMBER = 142


def _claim(path: str, alone: bool):
    """Mark the database as in use for as long as the store lives. `alone`: refuse if anyone else uses it."""
    try:
        import fcntl
    except ImportError:  # Windows has no such lock; the operator has to stop the application
        return None
    # Stays open on purpose: the lock ends when the file is closed.
    file = open(os.open(f"{path}.lock", os.O_CREAT | os.O_RDWR, 0o600), "r+")  # noqa: SIM115
    try:
        fcntl.flock(file, (fcntl.LOCK_EX if alone else fcntl.LOCK_SH) | fcntl.LOCK_NB)
    except BlockingIOError as e:
        file.close()
        raise RuntimeError("The database is in use. Stop the application first." if alone else "The key is being changed. Try again shortly.") from e
    return file


class CaseStore:
    def __init__(self, vault: Vault, path: str = ":memory:", alone: bool = False) -> None:
        self._vault = vault
        self._in_use = None if path == ":memory:" else _claim(path, alone)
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

    def _stored(self, case_id: str) -> Case:
        case = self.get(case_id)
        if case is None:
            raise KeyError(case_id)
        return case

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
        return self._look_up("answers", question)

    def remember(self, question: str, answer: str) -> None:
        self._file("answers", question, answer, "IGNORE")

    # --- users ---------------------------------------------------------------

    def set_password(self, user: str, password_hash: str) -> None:
        self._file("users", f"user:{user}", password_hash, "REPLACE")

    def password_hash(self, user: str) -> str | None:
        return self._look_up("users", f"user:{user}")

    # --- records found by a text, without storing the text itself --------------

    def _file(self, table: str, name: str, value: str, if_present: str) -> None:
        with self._lock, self._db:
            self._put(self._vault, table, digest(name), value, if_present)

    def _put(self, vault: Vault, table: str, name_digest: str, value: str, if_present: str) -> None:
        key = vault.fingerprint(name_digest)
        body = json.dumps([name_digest, value]).encode()
        self._db.execute(f"INSERT OR {if_present} INTO {table} VALUES (?, ?)", (key, vault.seal(f"{table}/{key}", body)))

    def _look_up(self, table: str, name: str) -> str | None:
        key = self._vault.fingerprint(digest(name))
        with self._lock:
            row = self._db.execute(f"SELECT body FROM {table} WHERE id = ?", (key,)).fetchone()
        return json.loads(self._vault.open(f"{table}/{key}", row[0]))[1] if row else None

    # --- a new key -------------------------------------------------------------

    def rotate(self, new: Vault) -> int:
        """Seal every record again with another key, or none at all if anything goes wrong.

        Everything is opened and checked first, including each audit chain, so
        damaged data is noticed here and not carried over. Returns the number of records.
        """
        old, count = self._vault, 0
        with self._lock:
            try:
                with self._db:
                    for cid in [r[0] for r in self._db.execute("SELECT id FROM cases")]:
                        case = self._stored(cid)
                        for entry in case.audit:
                            entry.seal = None
                        self._vault = new
                        self._db.execute("UPDATE cases SET body = ? WHERE id = ?", (self._seal(case), cid))
                        self._vault = old
                        count += 1
                    for cid, doc, page, sealed in self._db.execute("SELECT case_id, doc, page, image FROM pages"):
                        place = f"pages/{cid}/{doc}/{page}"
                        image = old.open(place, sealed)
                        self._db.execute("UPDATE pages SET image = ? WHERE case_id = ? AND doc = ? AND page = ?",
                                         (new.seal(place, image), cid, doc, page))
                        count += 1
                    for table in ("users", "answers"):
                        for key in [r[0] for r in self._db.execute(f"SELECT id FROM {table}")]:
                            body = self._db.execute(f"SELECT body FROM {table} WHERE id = ?", (key,)).fetchone()[0]
                            name_digest, value = json.loads(old.open(f"{table}/{key}", body))
                            self._db.execute(f"DELETE FROM {table} WHERE id = ?", (key,))
                            self._put(new, table, name_digest, value, "ABORT")
                            count += 1
            except BaseException:
                self._vault = old
                raise
            self._vault = new
            self._db.execute("VACUUM")  # leave no old copies in unused parts of the file
        return count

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
            previous = entry.seal or ""
        return case


def open_store(alone: bool = False) -> CaseStore:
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
    store = CaseStore(Vault(settings.MASTER_KEY, settings.DEPLOYMENT), settings.DATABASE, alone)
    store.all()  # fails here, not later, if the key does not fit the data
    return store
