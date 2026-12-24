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

SESSION_IDLE = _int("KYC_SESSION_IDLE", 30 * 60)
SESSION_MAX = _int("KYC_SESSION_MAX", 8 * 60 * 60)

CORS_ORIGINS = [o.strip() for o in os.environ.get("KYC_CORS_ORIGINS", "http://localhost:5173").split(",") if o.strip()]

CUSTOMER_TYPES = ("New private customer", "Existing customer, change of details")

# Which questionnaire each customer type gets: app/config/<name>.json and app/templates/<name>.docx and/or .pdf
_NEW = os.environ.get("KYC_QUESTIONNAIRE", "private_customer_v1")
QUESTIONNAIRES = dict(zip(CUSTOMER_TYPES, (_NEW, os.environ.get("KYC_QUESTIONNAIRE_CHANGES", _NEW)), strict=True))
QUESTIONNAIRE = QUESTIONNAIRES[CUSTOMER_TYPES[0]]
