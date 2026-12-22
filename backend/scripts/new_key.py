"""Prints a new master key. Keep it in the bank's secret store, never in a file here."""

from app.crypto import new_master_key

if __name__ == "__main__":
    print(new_master_key())
