"""Compares the data with the checkpoints that the bank's log system kept.

    python -m scripts.check_audit CHECKPOINTS

CHECKPOINTS is the export of the "kyc" lines from the log system, one per line, not the file on the
application's server. Needs the application's KYC_* variables. Best run by somebody who does not
administer the server, on a copy of the database.

Finds what the encryption alone cannot show: history written anew by somebody who has the key,
an old copy of the database put back, and cases that disappeared.
"""

from __future__ import annotations

import json
import sys
from collections.abc import Iterable
from pathlib import Path

from app import anchors, settings
from app.crypto import Tampered
from app.store import CaseStore, open_store


def read_lines(texts: Iterable[str]) -> tuple[dict[int, dict], list[str]]:
    lines: dict[int, dict] = {}
    problems = []
    for text in texts:
        if not text.strip():
            continue
        try:
            entry = json.loads(text)
            number = int(entry["number"])
        except (ValueError, KeyError, TypeError):
            problems.append(f"A line cannot be read: {text.strip()[:60]}")
            continue
        if lines.setdefault(number, entry) != entry:  # the same line twice is normal after a crash
            problems.append(f"Checkpoint {number} exists in two versions")
    return lines, problems


def compare(store: CaseStore, lines: dict[int, dict]) -> list[str]:
    if not lines:
        return ["There are no checkpoints."]
    problems = [f"Checkpoint {n} is missing" for n in range(min(lines), max(lines) + 1) if n not in lines]
    if store.last_checkpoint() < max(lines):
        problems.append(f"The database is older than the checkpoints: it ends at {store.last_checkpoint()}, they go on to {max(lines)}")
    elif store.last_checkpoint() > max(lines):
        problems.append(f"The log system did not receive checkpoints {max(lines) + 1} to {store.last_checkpoint()}")

    history: dict[str, list[dict]] = {}
    gone: set[str] = set()
    for _, entry in sorted(lines.items()):
        if entry["event"] == anchors.NEW_KEY:
            problems.append(f"Note: the key was changed on {entry['at']}. Make sure that this was planned.")
            history.clear()  # every hash is new; checkpoints for all cases follow
        elif entry["event"] == anchors.CASE:
            history.setdefault(entry["case"], []).append(entry)
        elif entry["event"] == anchors.DELETED:
            gone.add(entry["case"])
            history.pop(entry["case"], None)

    present = {case.id: case for case in store.all()}
    for case_id, entries in history.items():
        case = present.get(case_id)
        if case is None:
            problems.append(f"{case_id} disappeared without being deleted by the application")
        elif any(len(case.audit) < e["entries"] or (case.audit[e["entries"] - 1].seal or "" if e["entries"] else "") != e["last"] for e in entries):
            problems.append(f"{case_id}: the audit log is not the one that was recorded")
        elif store.state(case_id) != entries[-1]["state"]:
            problems.append(f"{case_id}: the content is not the one that was last recorded")
    problems += [f"{case_id} is in the database, but was never recorded" for case_id in present if case_id not in history]
    problems += [f"{case_id} was deleted, but is in the database again" for case_id in present if case_id in gone]
    return problems


def main() -> int:
    if len(sys.argv) != 2 or settings.MODE == "demo":
        sys.exit(__doc__)
    try:
        store = open_store(only_look=True)
        store.check_everything()
    except Tampered as e:
        print(f"PROBLEM  A record was changed without the key: {e}")
        return 1
    with Path(sys.argv[1]).open(encoding="utf-8") as file:
        lines, problems = read_lines(file)
    problems += compare(store, lines)
    for problem in problems:
        print(problem if problem.startswith("Note") else f"PROBLEM  {problem}")
    serious = [p for p in problems if not p.startswith("Note")]
    print(f"{len(lines)} checkpoints and {len(store.all())} cases compared: {'no differences' if not serious else f'{len(serious)} problems'}.")
    return 1 if serious else 0


if __name__ == "__main__":
    sys.exit(main())
