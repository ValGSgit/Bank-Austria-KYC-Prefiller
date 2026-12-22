"""The machine-readable zone of passports and ID cards (ICAO Doc 9303).

The document number, date of birth and expiry date each carry a check digit.
One digit fits by chance once in ten times, so it only counts as proof together
with the printed line, or when all three fit (`is_proven`). That makes the zone
the cheapest accuracy check there is for a scan.
"""

from __future__ import annotations

import re
import unicodedata
from datetime import date

from .read import Line

_DIGIT_LOOKALIKES = str.maketrans("OQDILZSBG", "000112586")
_SPELLED_OUT = str.maketrans({"ä": "ae", "ö": "oe", "ü": "ue", "ß": "ss", "ø": "oe", "å": "aa", "æ": "ae", "ł": "l", "đ": "d", "ı": "i"})

_LETTERS = {"2": "Z", "0": "O", "1": "I", "5": "S", "8": "B", "6": "G"}

Zone = dict[str, tuple[str, Line]]  # field id -> value and the line it is on


def check_digit(data: str) -> str:
    values = (0 if c == "<" else int(c) if c.isdigit() else ord(c) - 55 for c in data)
    return str(sum(v * (7, 3, 1)[i % 3] for i, v in enumerate(values)) % 10)


def name_key(name: str) -> list[str]:
    """A name the way the zone writes it (Müller -> MUELLER), as sorted words."""
    plain = unicodedata.normalize("NFD", unicodedata.normalize("NFC", name.lower()).translate(_SPELLED_OUT))
    return sorted(re.findall(r"[a-z]+", "".join(c for c in plain if unicodedata.category(c) != "Mn")))


def is_proven(zone: Zone) -> bool:
    """All three check digits fit: the coded line was read correctly."""
    return all(f in zone for f in ("id_number", "dob", "id_expiry"))


def same_shape(a: str, b: str) -> bool:
    """Equal apart from characters OCR confuses, such as Z and 2."""
    return a.translate(_DIGIT_LOOKALIKES) == b.translate(_DIGIT_LOOKALIKES)


def _number(data: str, digit: str) -> str | None:
    """The document number. A leading letter is often read as a digit; the check digit tells which it is."""
    for candidate in (data, _LETTERS.get(data[0], data[0]) + data[1:]):
        if _checked(candidate, digit):
            return candidate.strip("<")
    return None


def _checked(data: str, digit: str) -> bool:
    return check_digit(data) == digit.translate(_DIGIT_LOOKALIKES)


def _date(data: str, digit: str, *, future: bool) -> str | None:
    data = data.translate(_DIGIT_LOOKALIKES)
    if not (data.isdigit() and _checked(data, digit)):
        return None
    year = 2000 + int(data[:2])
    if not future and year > date.today().year:
        year -= 100
    try:
        return date(year, int(data[2:4]), int(data[4:6])).strftime("%d.%m.%Y")
    except ValueError:
        return None


def _name(data: str) -> str | None:
    last, _, first = data.partition("<<")
    words = [w for part in (first, last) for w in part.split("<") if w]
    return " ".join(w.capitalize() for w in words) if first.strip("<") and all(w.isalpha() for w in words) else None


def read_zone(lines: list[Line]) -> Zone:
    """Find the zone in one document's lines. Only values whose check digit fits are returned."""
    rows = [(l, re.sub(r"\s", "", l.text.upper()).replace("«", "<<")) for l in lines]
    rows = [(l, t) for l, t in rows if len(t) >= 28 and re.fullmatch(r"[A-Z0-9<]+", t) and (t.count("<") >= 2 or t[-1].isdigit())]
    zone: Zone = {}

    def put(field: str, value: str | None, line: Line) -> None:
        if value:
            zone[field] = (value, line)

    for i, (line, text) in enumerate(rows):
        below = rows[i + 1] if i + 1 < len(rows) else None
        if text[0] == "P" and len(text) >= 40 and below:  # passport: two lines of 44
            second, data = below
            put("full_name", _name(text[5:]), line)
            put("id_number", _number(data[:9], data[9]), second)
            put("dob", _date(data[13:19], data[19], future=False), second)
            put("id_expiry", _date(data[21:27], data[27], future=True), second)
            break
        if text[0] in "IAC" and len(text) <= 34 and i + 2 < len(rows):  # ID card: three lines of 30
            (second, data), (third, names) = rows[i + 1], rows[i + 2]
            put("id_number", _number(text[5:14], text[14]), line)
            put("dob", _date(data[0:6], data[6], future=False), second)
            put("id_expiry", _date(data[8:14], data[14], future=True), second)
            put("full_name", _name(names), third)
            break
    return zone
