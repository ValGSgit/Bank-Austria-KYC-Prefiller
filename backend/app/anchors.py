"""Checkpoints of the audit log for a place outside the application.

The audit chain shows changes made by somebody without the key. Whoever controls the server and the key
could still write a new, valid history. So every change also produces one line for a file that the bank's
log system collects at once and keeps where this application cannot reach it. scripts/check_audit.py
later compares the data with those lines.

A line holds a running number, the time, the case number and keyed hashes: no customer data. The numbers
must have no gaps, and a line at least every six hours shows that the sender still works.
"""

from __future__ import annotations

import json
import logging
import os
from datetime import UTC, datetime

log = logging.getLogger("kyc.audit")

CASE, DELETED, NEW_KEY, ALIVE = "case", "deleted", "new key", "alive"


class AnchorsUnavailable(Exception):
    """Checkpoints cannot be written, so nothing may be changed."""


def line(number: int, installation: str, event: str, **more: str | int) -> str:
    at = datetime.now(UTC).isoformat(timespec="seconds")
    return json.dumps({"kyc": 1, "number": number, "at": at, "installation": installation, "event": event, **more}, separators=(",", ":"))


def write(path: str, lines: list[str]) -> None:
    """Append and make sure it is on the disk. The file is never opened for anything but adding."""
    try:
        fd = os.open(path, os.O_WRONLY | os.O_APPEND | os.O_CREAT, 0o640)
        try:
            data = ("\n".join(lines) + "\n").encode()
            if os.write(fd, data) != len(data):
                raise OSError("only part of the lines was written")
            os.fsync(fd)
        finally:
            os.close(fd)
    except OSError as e:
        raise AnchorsUnavailable(str(e)) from e
