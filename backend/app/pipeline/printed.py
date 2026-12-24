"""Looks for the zone's values in the printed text, without needing a label.

The machine-readable zone says what to look for; the printed text has the accents and is
the second source. This works for passports and ID cards of any country.
"""

from __future__ import annotations

import re

from .extract import Candidate, dates_in, tidy_name
from .mrz import name_words
from .read import Line, is_code_line

SURE = 0.97


def printed_value(field: str, value: str, lines: list[Line]) -> Candidate | None:
    """The same date or number somewhere else on the document."""
    found = _find(field, value, lines)
    if not found and field == "dob":  # the zone has two digits for the year: born in 2024, or a hundred years earlier
        found = _find(field, f"{value[:6]}{int(value[6:]) - 100}", lines)
    return found


def _find(field: str, value: str, lines: list[Line]) -> Candidate | None:
    for line in lines:
        if is_code_line(line.text):
            continue
        if field in ("dob", "id_expiry"):
            printed = next((raw for raw, date in dates_in(line.text) if date == value), None)
        else:
            printed = value if value in line.text.split() else None
        if printed:
            return Candidate(field, value, SURE, line, printed=printed)
    return None


def printed_name(name: str, lines: list[Line]) -> Candidate | None:
    """The name with its accents, put together from printed words that the zone spells the same way."""
    if any(len(w) == 1 for w in name_words(name)):
        return None  # OCR saw a letter in the filler of the zone
    lines = [line for line in lines if not is_code_line(line.text)]
    words = _cover(name_words(name), [(w.text, line) for line in lines for w in line.words])
    if not words:
        return None
    other = _cover(name_words(name), [(w, line) for line in lines for w in line.other.split()])
    return Candidate("full_name", _joined(words), SURE, words[-1][1], printed=words[-1][0], other=_joined(other) if other else None)


def _cover(wanted: list[str], printed: list[tuple[str, Line]]) -> list[tuple[str, Line]]:
    """Printed words that together spell the wanted ones in order. A word such as Harrison-Field covers two."""
    found = []
    while wanted:
        hit = next(((text, line, parts) for text, line in printed if (parts := name_words(text)) and parts == wanted[:len(parts)]), None)
        if not hit:
            return []
        text, line, parts = hit
        found.append((re.sub(r"^[^\w]+|[^\w]+$", "", text), line))
        wanted = wanted[len(parts):]
    return found


def _joined(words: list[tuple[str, Line]]) -> str:
    return tidy_name(" ".join(text for text, _ in words))
