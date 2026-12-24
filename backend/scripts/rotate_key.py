"""Seals all data again with a new master key. Stop the application and make a backup first.

    export KYC_NEW_MASTER_KEY=...     # python -m scripts.new_key, straight into the secret store
    python -m scripts.rotate_key

Needs the application's KYC_* variables as well, with the current key. Either every
record is changed or none. Afterwards start the application with the new key.

The old key still opens old backups: keep it as long as they exist, then destroy both.
"""

import os
import sys

from app import settings
from app.crypto import Tampered, Vault
from app.store import open_store


def main() -> str:
    new_key = os.environ.pop("KYC_NEW_MASTER_KEY", "")
    if settings.MODE != "pilot" or not new_key:
        sys.exit(__doc__)
    try:
        new = Vault(new_key, settings.DEPLOYMENT)
        old = Vault(settings.MASTER_KEY, settings.DEPLOYMENT)
        if new.key_id == old.key_id:
            sys.exit("The new key is the same as the current one.")
        count = open_store(alone=True).rotate(new)
    except (Tampered, ValueError, RuntimeError) as e:
        sys.exit(f"Nothing was changed. {e}")
    return f"{count} records now use key {new.key_id.hex()} (before: {old.key_id.hex()}). Start the application with the new key."


if __name__ == "__main__":
    print(main())
