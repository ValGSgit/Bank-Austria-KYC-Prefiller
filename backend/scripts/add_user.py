"""Adds a user to the pilot database or sets a new password.

Needs the same KYC_* variables as the application. Usage:
    python -m scripts.add_user "Name shown in the audit log"
"""

import getpass
import sys

from app.auth import hash_password
from app.store import open_store

if __name__ == "__main__":
    if len(sys.argv) != 2 or not sys.argv[1].strip():
        sys.exit(__doc__)
    password = getpass.getpass("Password: ")
    if password != getpass.getpass("Again: "):
        sys.exit("The passwords differ.")
    try:
        open_store().set_password(sys.argv[1].strip(), hash_password(password))
    except ValueError as e:
        sys.exit(str(e))
    print("Saved.")
