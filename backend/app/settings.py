"""Limits and settings. Each value can be overridden with an environment variable."""

from __future__ import annotations

import os


def _int(name: str, default: int) -> int:
    try:
        return int(os.environ.get(name, default))
    except ValueError:
        return default


# "demo": sample data, nothing written to disk, no sign-in.
# "pilot": encrypted database and sign-in; refuses to start without a key.
# "production": as pilot, and refuses to start unless every control in production_gaps() is in place.
MODE = os.environ.get("KYC_MODE", "demo")
DEPLOYMENT = os.environ.get("KYC_DEPLOYMENT", "")     # name of this installation, e.g. "bank-austria-pilot"
MASTER_KEY = os.environ.pop("KYC_MASTER_KEY", "")     # removed from the environment so no child process inherits it
DATABASE = os.environ.get("KYC_DATABASE", "")

MAX_FILE_BYTES = _int("KYC_MAX_FILE_BYTES", 10 * 1024 * 1024)   # 10 MiB per document
MAX_FILES = _int("KYC_MAX_FILES", 10)                            # documents per case
MAX_REQUEST_BYTES = _int("KYC_MAX_REQUEST_BYTES", 30 * 1024 * 1024)  # one whole upload
MAX_JSON_BYTES = 64 * 1024                                       # any other request body
MAX_PDF_PAGES = _int("KYC_MAX_PDF_PAGES", 30)
MAX_TEXT_CHARS = _int("KYC_MAX_TEXT_CHARS", 200_000)             # extracted text per document
MAX_FIELD_CHARS = _int("KYC_MAX_FIELD_CHARS", 300)               # any single field value

OCR_LANGUAGE = os.environ.get("KYC_OCR_LANGUAGE", "deu")
READ_TIMEOUT = _int("KYC_READ_TIMEOUT", 180)                     # seconds for all documents of one case

# Optional language model on the bank's own hardware. Empty means off.
LLM_URL = os.environ.get("KYC_LLM_URL", "")                      # e.g. http://127.0.0.1:8080/v1
LLM_MODEL = os.environ.get("KYC_LLM_MODEL", "")
LLM_HOSTS = {h.strip() for h in os.environ.get("KYC_LLM_HOSTS", "").split(",") if h.strip()}

# The bank's single sign-on (OpenID Connect). An issuer switches it on and the password sign-in off.
SSO_ISSUER = os.environ.get("KYC_SSO_ISSUER", "").rstrip("/")    # e.g. https://login.microsoftonline.com/<tenant>/v2.0
SSO_CLIENT_ID = os.environ.get("KYC_SSO_CLIENT_ID", "")
SSO_CLIENT_SECRET = os.environ.pop("KYC_SSO_CLIENT_SECRET", "")
PUBLIC_URL = os.environ.get("KYC_PUBLIC_URL", "").rstrip("/")    # address of this application, e.g. https://kyc.bank.example
SSO_ROLE_CLAIM = os.environ.get("KYC_SSO_ROLE_CLAIM", "roles")
SSO_ROLES = {                                                    # the bank's name for each role of roles.py
    "reviewer": os.environ.get("KYC_ROLE_REVIEWER", "kyc-reviewer"),
    "approver": os.environ.get("KYC_ROLE_APPROVER", "kyc-approver"),
    "auditor": os.environ.get("KYC_ROLE_AUDITOR", "kyc-auditor"),
}
FOUR_EYES = os.environ.get("KYC_FOUR_EYES", "") == "1"           # who worked on a case may not approve it

SCANNER = os.environ.get("KYC_SCANNER", "")                      # virus scanner: icaps://host/service or clamd:/path/to/socket
READER_SOCKET = os.environ.get("KYC_READER_SOCKET", "")          # the reader in its own container; empty: a process on this machine
ANCHOR_FILE = os.environ.get("KYC_ANCHOR_FILE", "")              # audit checkpoints, collected by the bank's log system

# Days until a case is deleted. 0 means never, which production does not accept.
KEEP_EXPORTED_DAYS = _int("KYC_KEEP_EXPORTED_DAYS", 0)           # after the last export: the bank's own system then has the record
KEEP_OPEN_DAYS = _int("KYC_KEEP_OPEN_DAYS", 0)                   # after the last change, if it was never exported

FIRST_NUMBER = _int("KYC_FIRST_NUMBER", 142)                      # raise it after restoring an older backup, see docs/operations.md

SESSION_IDLE = _int("KYC_SESSION_IDLE", 30 * 60)
SESSION_MAX = _int("KYC_SESSION_MAX", 8 * 60 * 60)

CORS_ORIGINS = [o.strip() for o in os.environ.get("KYC_CORS_ORIGINS", "http://localhost:5173").split(",") if o.strip()]

CUSTOMER_TYPES = ("New private customer", "Existing customer, change of details")

# Which questionnaire each customer type gets: app/config/<name>.json and app/templates/<name>.docx and/or .pdf
_NEW = os.environ.get("KYC_QUESTIONNAIRE", "private_customer_v1")
QUESTIONNAIRES = dict(zip(CUSTOMER_TYPES, (_NEW, os.environ.get("KYC_QUESTIONNAIRE_CHANGES", _NEW)), strict=True))
QUESTIONNAIRE = QUESTIONNAIRES[CUSTOMER_TYPES[0]]


def production_gaps() -> list[str]:
    """What is still missing for production mode."""
    needed = {
        "KYC_SSO_ISSUER": SSO_ISSUER, "KYC_SSO_CLIENT_ID": SSO_CLIENT_ID, "KYC_SSO_CLIENT_SECRET": SSO_CLIENT_SECRET, "KYC_PUBLIC_URL": PUBLIC_URL,
        "KYC_SCANNER": SCANNER, "KYC_READER_SOCKET": READER_SOCKET, "KYC_ANCHOR_FILE": ANCHOR_FILE,
        "KYC_KEEP_EXPORTED_DAYS": KEEP_EXPORTED_DAYS > 0, "KYC_KEEP_OPEN_DAYS": KEEP_OPEN_DAYS > 0,
    }
    return [name for name, value in needed.items() if not value]
