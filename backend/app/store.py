"""Case storage in SQLite, encrypted record by record.

The database file shows case numbers and nothing else. In demo mode it lives in
memory with a random key, so nothing is ever written to disk.

With an anchor file, every change also leaves a checkpoint outside (anchors.py). It is
stored together with the change and then handed over, so neither can exist alone.
"""

from __future__ import annotations

import contextlib
import hashlib
import hmac
import json
import os
import sqlite3
import threading
from collections.abc import Callable, Iterator
from contextlib import contextmanager
from datetime import UTC, datetime

from . import anchors, settings
from .crypto import Tampered, Vault, digest, new_master_key
from .models import AuditEntry, Case

SCHEMA = """
CREATE TABLE IF NOT EXISTS cases (id TEXT PRIMARY KEY, number INTEGER UNIQUE NOT NULL, body BLOB NOT NULL);
CREATE TABLE IF NOT EXISTS pages (case_id TEXT NOT NULL, doc INTEGER NOT NULL, page INTEGER NOT NULL, image BLOB NOT NULL,
                                  PRIMARY KEY (case_id, doc, page));
CREATE TABLE IF NOT EXISTS users (id TEXT PRIMARY KEY, body BLOB NOT NULL);
CREATE TABLE IF NOT EXISTS answers (id TEXT PRIMARY KEY, body BLOB NOT NULL);
CREATE TABLE IF NOT EXISTS deleted (number INTEGER PRIMARY KEY, body BLOB NOT NULL);
CREATE TABLE IF NOT EXISTS anchors (number INTEGER PRIMARY KEY AUTOINCREMENT, line TEXT);
"""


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
    def __init__(self, vault: Vault, path: str = ":memory:", alone: bool = False, anchor_file: str = "") -> None:
        self._anchor_file = anchor_file
        self._vault = vault
        self._in_use = None if path == ":memory:" else _claim(path, alone)
        self._lock = threading.RLock()
        self._db = sqlite3.connect(path, check_same_thread=False)
        self._db.execute("PRAGMA secure_delete = ON")
        self._db.executescript(SCHEMA)
        if anchor_file and self._last_anchor() == 0:  # switched on just now: start from what is there
            with self._writing():
                self._anchor_everything()

    # --- cases ---------------------------------------------------------------

    @contextmanager
    def _writing(self) -> Iterator[None]:
        """One change: all of it or nothing, and its checkpoints handed over. Refused if earlier ones could not be."""
        with self._lock:
            self.hand_over()
            with self._db:
                yield
            try:
                self.hand_over()
            except anchors.AnchorsUnavailable:
                anchors.log.critical("A change was saved, but its checkpoint could not be written. Further changes are refused until it is.")

    def add(self, case: Case, pages: dict[tuple[int, int], bytes] | None = None) -> Case:
        """Give the case the next number and store it with its page images."""
        with self._writing():
            # Numbers of deleted cases are never given to somebody else.
            used = self._db.execute("SELECT MAX(number) FROM (SELECT number FROM cases UNION ALL SELECT number FROM deleted)").fetchone()[0]
            number = max(settings.FIRST_NUMBER, (used or 0) + 1)
            case.id = f"KYC-{number:04d}"
            self._db.execute("INSERT INTO cases VALUES (?, ?, ?)", (case.id, number, self._seal(case)))
            for (doc, page), image in (pages or {}).items():
                self._db.execute("INSERT INTO pages VALUES (?, ?, ?, ?)",
                                 (case.id, doc, page, self._vault.seal(f"pages/{case.id}/{doc}/{page}", image)))
            self._anchor_case(case)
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
                with self._writing():
                    self._db.execute("UPDATE cases SET body = ? WHERE id = ?", (self._seal(case), case_id))
                    self._anchor_case(case)

    def delete(self, case_id: str, reason: str, still: Callable[[Case], bool]) -> bool:
        """Delete a case with its pages and leave a note without customer data. `still` is asked again just before."""
        with self._writing():
            case = self.get(case_id)
            if case is None or not still(case):
                return False
            number = self._db.execute("SELECT number FROM cases WHERE id = ?", (case_id,)).fetchone()[0]
            note = json.dumps({"case": case_id, "at": datetime.now(UTC).isoformat(timespec="seconds"), "reason": reason})
            self._db.execute("DELETE FROM pages WHERE case_id = ?", (case_id,))
            self._db.execute("DELETE FROM cases WHERE id = ?", (case_id,))
            self._db.execute("INSERT INTO deleted VALUES (?, ?)", (number, self._vault.seal(f"deleted/{number}", note.encode())))
            self._anchor(anchors.DELETED, case=case_id, reason=reason)
        return True

    def deletions(self) -> list[dict[str, str]]:
        with self._lock:
            rows = self._db.execute("SELECT number, body FROM deleted ORDER BY number").fetchall()
        return [json.loads(self._vault.open(f"deleted/{number}", body)) for number, body in rows]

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

    def forget_answers(self, before: datetime) -> None:
        with self._lock, self._db:
            for key, body in self._db.execute("SELECT id, body FROM answers").fetchall():
                record = json.loads(self._vault.open(f"answers/{key}", body))
                if len(record) < 3 or datetime.fromisoformat(record[2]) < before:  # stored before dates were kept
                    self._db.execute("DELETE FROM answers WHERE id = ?", (key,))

    # --- users ---------------------------------------------------------------

    def set_password(self, user: str, password_hash: str) -> None:
        self._file("users", f"user:{user}", password_hash, "REPLACE")

    def password_hash(self, user: str) -> str | None:
        return self._look_up("users", f"user:{user}")

    # --- records found by a text, without storing the text itself --------------

    def _file(self, table: str, name: str, value: str, if_present: str) -> None:
        with self._lock, self._db:
            self._put(self._vault, table, [digest(name), value, datetime.now(UTC).isoformat(timespec="seconds")], if_present)

    def _put(self, vault: Vault, table: str, record: list[str], if_present: str) -> None:
        key = vault.fingerprint(record[0])
        body = json.dumps(record).encode()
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
                with self._writing():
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
                            record = json.loads(old.open(f"{table}/{key}", body))
                            self._db.execute(f"DELETE FROM {table} WHERE id = ?", (key,))
                            self._put(new, table, record, "ABORT")
                            count += 1
                    for number, body in self._db.execute("SELECT number, body FROM deleted").fetchall():
                        place = f"deleted/{number}"
                        self._db.execute("UPDATE deleted SET body = ? WHERE number = ?", (new.seal(place, old.open(place, body)), number))
                        count += 1
                    self._vault = new
                    self._anchor(anchors.NEW_KEY, key=new.key_id.hex())
                    self._anchor_everything()
            except BaseException:
                self._vault = old
                raise
            self._db.execute("VACUUM")  # leave no old copies in unused parts of the file
        return count

    # --- checkpoints outside the application (anchors.py) -------------------------

    def _last_anchor(self) -> int:
        """The number of the newest checkpoint. SQLite keeps it after the lines were handed over."""
        row = self._db.execute("SELECT seq FROM sqlite_sequence WHERE name = 'anchors'").fetchone()
        return row[0] if row else 0

    def _anchor(self, event: str, **more: str | int) -> None:
        if self._anchor_file:
            number = self._db.execute("INSERT INTO anchors (line) VALUES (NULL)").lastrowid or 0
            self._db.execute("UPDATE anchors SET line = ? WHERE number = ?", (anchors.line(number, self._vault.deployment, event, **more), number))

    def _anchor_case(self, case: Case) -> None:
        if self._anchor_file:
            self._anchor(anchors.CASE, case=case.id, entries=len(case.audit), last=case.audit[-1].seal or "" if case.audit else "", state=self.state(case.id))

    def _anchor_everything(self) -> None:
        for case in self.all():
            self._anchor_case(case)

    def state(self, case_id: str) -> str:
        """Keyed hash over the whole case as it is stored, and its pages."""
        body = self._db.execute("SELECT body FROM cases WHERE id = ?", (case_id,)).fetchone()[0]
        content = hashlib.sha256(self._vault.open(f"cases/{case_id}", body))
        for doc, page, image in self._db.execute("SELECT doc, page, image FROM pages WHERE case_id = ? ORDER BY doc, page", (case_id,)):
            content.update(f"{doc}/{page}/{hashlib.sha256(image).hexdigest()}".encode())
        return self._vault.fingerprint(content.hexdigest())

    def hand_over(self) -> None:
        """Write waiting checkpoints to the file. If this stops halfway, the same lines are written again, never lost."""
        if not self._anchor_file:
            return
        with self._lock:
            waiting = self._db.execute("SELECT number, line FROM anchors ORDER BY number").fetchall()
            if waiting:
                anchors.write(self._anchor_file, [text for _, text in waiting])
                with self._db:
                    self._db.execute("DELETE FROM anchors WHERE number <= ?", (waiting[-1][0],))

    def check_everything(self) -> int:
        """Open every record. Raises Tampered if one was changed. Returns the number of records."""
        with self._lock:
            count = len(self.all()) + len(self.deletions())
            for cid, doc, page in self._db.execute("SELECT case_id, doc, page FROM pages").fetchall():
                self.page_image(cid, doc, page)
                count += 1
            for table in ("users", "answers"):
                for key, body in self._db.execute(f"SELECT id, body FROM {table}").fetchall():
                    self._vault.open(f"{table}/{key}", body)
                    count += 1
        return count

    def last_checkpoint(self) -> int:
        with self._lock:
            return self._last_anchor()

    def copy_to(self, path: str) -> None:
        """A complete copy while the application runs. It is as encrypted as the original."""
        os.close(os.open(path, os.O_CREAT | os.O_EXCL | os.O_WRONLY, 0o600))
        with self._lock, contextlib.closing(sqlite3.connect(path)) as target:
            self._db.backup(target)

    def sign_of_life(self) -> None:
        """A checkpoint without a change, so the log system notices if they stop coming."""
        with self._writing():
            self._anchor(anchors.ALIVE, cases=self._db.execute("SELECT COUNT(*) FROM cases").fetchone()[0])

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


def open_store(alone: bool = False, only_look: bool = False) -> CaseStore:
    """The store for the configured mode. Anything unclear stops the application. `only_look`: writes no checkpoints."""
    if settings.MODE == "demo":
        return CaseStore(Vault(new_master_key(), "demo"))
    if settings.MODE not in ("pilot", "production"):
        raise ValueError("KYC_MODE must be 'demo', 'pilot' or 'production'")
    missing = [n for n, v in (("KYC_MASTER_KEY", settings.MASTER_KEY), ("KYC_DEPLOYMENT", settings.DEPLOYMENT),
                              ("KYC_DATABASE", settings.DATABASE)) if not v]
    if missing:
        raise ValueError(f"{settings.MODE.capitalize()} mode needs {', '.join(missing)}")
    if settings.MODE == "production" and (gaps := settings.production_gaps()):
        raise ValueError(f"Production mode needs {', '.join(gaps)}")
    os.close(os.open(settings.DATABASE, os.O_CREAT | os.O_RDWR, 0o600))  # readable by this account only
    store = CaseStore(Vault(settings.MASTER_KEY, settings.DEPLOYMENT), settings.DATABASE, alone, "" if only_look else settings.ANCHOR_FILE)
    store.all()  # fails here, not later, if the key does not fit the data
    return store
