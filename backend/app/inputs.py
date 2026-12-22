"""Validation for values staff type into the questionnaire.

Every edit is normalised the same way before it is stored or logged:
Unicode NFC, control and invisible formatting characters removed (they can
hide text or flip its direction), whitespace collapsed, length capped.
Then the field's own format from the questionnaire config is checked.

The frontend shows values as text only (Vue escapes them), so markup in a
value is stored as typed and never executed. Values that a spreadsheet
would read as a formula are made safe on export (`spreadsheet_safe`).
"""

from __future__ import annotations

import re
import unicodedata
from datetime import date, datetime

from . import settings

# Bidirectional overrides and zero-width characters (Unicode category Cf) are
# removed along with control characters (Cc).
_DROP = {"Cc", "Cf"}

FORMATS: dict[str, tuple[re.Pattern[str], str]] = {
    "date": (re.compile(r"^\d{2}\.\d{2}\.\d{4}$"), "Use the format DD.MM.YYYY."),
    "id_document": (re.compile(r"^[A-Z0-9]{6,12}$"), "Use 6 to 12 capital letters or digits, no spaces."),
    "yes_no": (re.compile(r"^(Yes|No)$"), "Answer Yes or No."),
    "name": (re.compile(r"^(?:[^\W\d_]|[' .,\u2019-])+$"), "Use letters, spaces, apostrophes, hyphens and dots only."),
    "text": (re.compile(r"^.+$"), ""),
}


class InvalidValue(ValueError):
    pass


def clean_text(raw: str, max_len: int | None = None) -> str:
    max_len = max_len or settings.MAX_FIELD_CHARS
    text = unicodedata.normalize("NFC", raw)
    text = "".join(" " if ch in "\t\n\r" else ch for ch in text if unicodedata.category(ch) not in _DROP or ch in "\t\n\r")
    text = " ".join(text.split())
    if len(text) > max_len:
        raise InvalidValue(f"Too long: at most {max_len} characters.")
    return text


def validate_field(spec: dict, raw: str) -> str:
    """Clean a value and check it against the field's format. Empty means 'not filled'."""
    value = clean_text(raw, spec.get("max_length"))
    if not value:
        return ""
    fmt = spec.get("format", "text")
    if fmt == "yes_no":
        value = value.capitalize()
    if fmt == "id_document":
        value = value.upper().replace(" ", "")
    pattern, message = FORMATS.get(fmt, FORMATS["text"])
    if not pattern.match(value):
        raise InvalidValue(message)
    if fmt == "date":
        try:
            parsed = datetime.strptime(value, "%d.%m.%Y").date()
        except ValueError as e:
            raise InvalidValue("This date does not exist.") from e
        if spec.get("check") == "birth_date" and not date(1900, 1, 1) <= parsed <= date.today():
            raise InvalidValue("A date of birth must be in the past.")
    return value


def spreadsheet_safe(value: str) -> str:
    """Prefix values that Excel or LibreOffice would run as a formula."""
    return "'" + value if value[:1] in ("=", "+", "-", "@", "\t", "\r") else value
