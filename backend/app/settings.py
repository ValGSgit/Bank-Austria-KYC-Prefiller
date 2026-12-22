"""Limits and settings. Each value can be overridden with an environment variable."""

from __future__ import annotations

import os


def _int(name: str, default: int) -> int:
    try:
        return int(os.environ.get(name, default))
    except ValueError:
        return default


MAX_FILE_BYTES = _int("KYC_MAX_FILE_BYTES", 10 * 1024 * 1024)   # 10 MiB per document
MAX_FILES = _int("KYC_MAX_FILES", 10)                            # documents per case
MAX_REQUEST_BYTES = _int("KYC_MAX_REQUEST_BYTES", 30 * 1024 * 1024)  # one whole upload
MAX_JSON_BYTES = 64 * 1024                                       # any other request body
MAX_PDF_PAGES = _int("KYC_MAX_PDF_PAGES", 30)
MAX_TEXT_CHARS = _int("KYC_MAX_TEXT_CHARS", 200_000)             # extracted text per document
MAX_FIELD_CHARS = _int("KYC_MAX_FIELD_CHARS", 300)               # any single field value

CORS_ORIGINS = [o.strip() for o in os.environ.get("KYC_CORS_ORIGINS", "http://localhost:5173").split(",") if o.strip()]

CUSTOMER_TYPES = ("New private customer", "Existing customer, change of details")
