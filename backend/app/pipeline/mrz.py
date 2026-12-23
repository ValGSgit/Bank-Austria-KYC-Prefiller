"""The machine-readable zone of passports and ID cards (ICAO Doc 9303).

The document number, date of birth and expiry date each carry a check digit.
One digit fits by chance once in ten times, so it only counts as proof together
with the printed line, or when all three fit (`Zone.is_proven`). That makes the zone
the cheapest accuracy check there is for a scan.
"""

from __future__ import annotations

import re
import unicodedata
from collections.abc import Callable
from dataclasses import dataclass, field
from datetime import date

from .read import Line, is_code_line

_DIGIT_LOOKALIKES = str.maketrans("OQDILZSBG", "000112586")
_LETTER_LOOKALIKES = {"2": "Z", "0": "O", "1": "I", "5": "S", "8": "B", "6": "G"}
_SPELLED_OUT = str.maketrans({"ä": "ae", "ö": "oe", "ü": "ue", "ß": "ss", "ø": "oe", "å": "aa", "æ": "ae", "ł": "l", "đ": "d", "ı": "i"})

Found = dict[str, tuple[str, Line]]  # field id -> value and the line it is on


@dataclass
class Zone:
    """What the coded lines say. Every value here fits its check digit; names have none."""

    values: Found = field(default_factory=dict)
    unproven: Found = field(default_factory=dict)  # as read, although the check digit does not fit
    country: str = ""                              # code of the issuing country
    name_is_cut: bool = False                      # the name fills its line, so more names may be missing

    @property
    def is_proven(self) -> bool:
        """All three check digits fit: the coded line was read correctly."""
        return all(f in self.values for f in ("id_number", "dob", "id_expiry"))


def check_digit(data: str) -> str:
    values = (0 if c == "<" else int(c) if c.isdigit() else ord(c) - 55 for c in data)
    return str(sum(v * (7, 3, 1)[i % 3] for i, v in enumerate(values)) % 10)


def name_words(name: str) -> list[str]:
    """A name the way the zone writes it (Müller-Lang -> mueller, lang)."""
    plain = unicodedata.normalize("NFD", unicodedata.normalize("NFC", name.lower()).translate(_SPELLED_OUT))
    return re.findall(r"[a-z]+", "".join(c for c in plain if unicodedata.category(c) != "Mn"))


def same_name(a: str, b: str) -> bool:
    """The same words in any order, whatever the accents."""
    return sorted(name_words(a)) == sorted(name_words(b))


def begins_like(cut: str, name: str) -> bool:
    """Whether a name that the zone cut short can be the beginning of this one."""
    words = name_words(name)
    return all(any(w.startswith(s) for w in words) for s in name_words(cut))


def same_shape(a: str, b: str) -> bool:
    """Equal apart from characters OCR confuses, such as Z and 2."""
    return a.translate(_DIGIT_LOOKALIKES) == b.translate(_DIGIT_LOOKALIKES)


def _fits(data: str, digit: str) -> bool:
    return check_digit(data) == digit.translate(_DIGIT_LOOKALIKES)


def _number(data: str, digit: str) -> str | None:
    """The document number. A leading letter is often read as a digit; the check digit tells which it is."""
    for candidate in (data, _LETTER_LOOKALIKES.get(data[:1], data[:1]) + data[1:]):
        if candidate.strip("<") and _fits(candidate, digit):
            return candidate.strip("<")
    return None


def _card_number(line: str) -> str | None:
    """On ID cards a number longer than nine characters goes on behind the place of its check digit."""
    if line[14:15] != "<":
        return _number(line[5:14], line[14:15] or "?")
    rest = line[15:].split("<")[0]
    return _number(line[5:14] + rest[:-1], rest[-1]) if len(rest) > 1 else None


def _date(data: str, digit: str, *, future: bool) -> str | None:
    data = data.translate(_DIGIT_LOOKALIKES)
    if not (len(data) == 6 and data.isdigit() and _fits(data, digit)):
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
    first = first.partition("<<")[0]  # behind it there is only filler, in which OCR sometimes sees letters
    words = [w for part in (first, last) for w in part.split("<") if w]
    return " ".join(w.capitalize() for w in words) if first.strip("<") and all(w.isalpha() for w in words) else None


def _readings(line: Line) -> list[str]:
    """What both OCR engines made of a coded line. The check digits decide which one is right."""
    texts = (re.sub(r"[^A-Z0-9<]", "", t.upper().replace("«", "<<")) for t in (line.text, line.other))
    return list(dict.fromkeys(t for t in texts if len(t) >= 28))


def _first_that_fits(line: Line, extract: Callable[[str], str | None]) -> str | None:
    return next((value for text in _readings(line) if (value := extract(text))), None)


def read_zone(lines: list[Line]) -> Zone:
    """Find the zone in one document's lines. An empty zone if there is none."""
    rows = [line for line in lines if any(is_code_line(t) or len(re.findall(r"\d", t)) >= 15 for t in _readings(line))]
    for i, line in enumerate(rows):
        start, below = _readings(line)[0], rows[i + 1:i + 3]
        if start[0] in "PIAC" and len(start) > 32 and below:
            return _two_lines(line, below[0])
        if start[0] in "IAC" and len(below) == 2:
            return _three_lines(line, *below)
    return Zone()


def _two_lines(names: Line, numbers: Line) -> Zone:
    """Passports and larger cards."""
    return _zone(first=names, names=(names, lambda t: _name(t[5:])),
                 number=(numbers, lambda t: _number(t[:9], t[9]), lambda t: t[:9]),
                 dob=(numbers, lambda t: _date(t[13:19], t[19], future=False)),
                 expiry=(numbers, lambda t: _date(t[21:27], t[27], future=True)))


def _three_lines(number: Line, dates: Line, names: Line) -> Zone:
    """Small cards."""
    return _zone(first=number, names=(names, _name),
                 number=(number, _card_number, lambda t: t[5:14]),
                 dob=(dates, lambda t: _date(t[:6], t[6], future=False)),
                 expiry=(dates, lambda t: _date(t[8:14], t[14], future=True)))


def _zone(first: Line, names: tuple, number: tuple, dob: tuple, expiry: tuple) -> Zone:
    zone = Zone(country=_first_that_fits(first, lambda t: t[2:5].strip("<")) or "")
    for fid, (line, extract, *_) in {"full_name": names, "id_number": number, "dob": dob, "id_expiry": expiry}.items():
        if value := _first_that_fits(line, extract):
            zone.values[fid] = (value, line)
    line, _, raw = number
    if "id_number" not in zone.values and (value := _first_that_fits(line, lambda t: raw(t).strip("<"))):
        zone.unproven["id_number"] = (value, line)
    zone.name_is_cut = "full_name" in zone.values and not any(t.endswith("<") for t in _readings(names[0]))
    return zone
