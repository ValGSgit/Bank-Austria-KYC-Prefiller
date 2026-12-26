"""Copies the database while the application runs, and tests a copy by opening every record in it.

    python -m scripts.backup FOLDER          # writes FOLDER/kyc-<time>.db and tests it
    python -m scripts.backup --test FILE     # tests an older copy, for example before a restore

Needs the application's KYC_* variables. A copy is encrypted with the master key: without the key it is
worthless, to a thief and to the bank. Keep the key somewhere else, and test that it is really there.
Copies still contain deleted cases, so keep them no longer than the bank's deletion rules allow.
Restoring is described in docs/operations.md.
"""

from __future__ import annotations

import shutil
import sys
import tempfile
from datetime import UTC, datetime
from pathlib import Path

from app import settings
from app.crypto import Tampered, Vault
from app.store import CaseStore, open_store


def test_copy(path: Path) -> str:
    """Works on a copy of the copy, so the file itself is never changed."""
    with tempfile.TemporaryDirectory() as tmp:
        shutil.copyfile(path, Path(tmp) / "copy.db")
        store = CaseStore(Vault(settings.MASTER_KEY, settings.DEPLOYMENT), str(Path(tmp) / "copy.db"))
        count, cases, last = store.check_everything(), store.all(), store.last_checkpoint()
    newest = f"newest {cases[0].id}" if cases else "no cases"
    return f"{path.name}: {count} records open correctly, {len(cases)} cases, {newest}, last checkpoint {last}"


def main() -> str:
    match sys.argv[1:]:
        case _ if settings.MODE == "demo":
            sys.exit(__doc__)
        case ["--test", file]:
            path = Path(file)
        case [folder] if Path(folder).is_dir():
            path = Path(folder) / f"kyc-{datetime.now(UTC):%Y%m%d-%H%M%S}.db"
            open_store(only_look=True).copy_to(str(path))
        case _:
            sys.exit(__doc__)
    try:
        return test_copy(path)
    except (Tampered, ValueError, OSError) as e:
        sys.exit(f"This copy cannot be used: {e}")


if __name__ == "__main__":
    print(main())
