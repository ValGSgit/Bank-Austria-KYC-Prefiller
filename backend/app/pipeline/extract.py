"""Layer 2 (extract): rules first, an LLM only for fields the rules missed.

Each rule is a regular expression on one line of one document type, so every
value points back to the exact line it came from. The LLM layer is the only
place a model may be called, and it is off unless configured.
"""

from __future__ import annotations

import re
from collections.abc import Callable
from dataclasses import dataclass, replace
from typing import Protocol

from .layout import values_by_position
from .prose import values_in_sentences
from .read import Line

DATE = r"(\d{2}\.\d{2}\.\d{4})"

# Abbreviations seen on payslips. Expanding one lowers confidence, so a
# person confirms the wording.
JOB_TITLES = {
    "softwareentw.": "Software developer",
    "buchh.": "Accountant",
}


@dataclass(frozen=True)
class Candidate:
    field: str
    value: str
    confidence: float
    line: Line
    method: str = "rule"
    printed: str = ""  # the value as it stands on the line, before any change
    note: str = ""     # a doubt that comes from the way it was found
    other: str | None = None  # for a name put together from two lines: its other reading


def tidy_name(raw: str) -> str:
    """Capitalise words written in capitals, also after hyphens and apostrophes."""
    return re.sub(r"[^\W\d_]{2,}", lambda m: m[0].capitalize() if m[0].isupper() else m[0], raw)


def name_last_first(raw: str) -> str:
    """'HUBER, ANNA MARIA' or 'Huber, Anna Maria' -> 'Anna Maria Huber'."""
    if "," in raw:
        last, first = (part.strip() for part in raw.split(",", 1))
        raw = f"{first} {last}"
    return tidy_name(" ".join(raw.split()))


def nationality(raw: str) -> str:
    """'ÖSTERREICH / AUSTRIA' -> 'Austria' (English part when bilingual)."""
    part = raw.split("/")[-1].strip()
    return "Austria" if part.casefold() == "österreich" else tidy_name(part)


def job_title(raw: str) -> tuple[str, float]:
    key = raw.split("(")[0].strip().lower()
    if key in JOB_TITLES:
        return JOB_TITLES[key], 0.74
    return raw, 0.9


Rule = tuple[str, str, Callable[[str], tuple[str, float]] | None]


def _plain(conf: float) -> Callable[[str], tuple[str, float]]:
    return lambda v: (v.strip(), conf)


def _with(fn: Callable[[str], str], conf: float) -> Callable[[str], tuple[str, float]]:
    return lambda v: (fn(v), conf)


def _label(*names: str) -> str:
    """A label at the start of the line or after a slash, as on bilingual forms."""
    return rf"(?:^|/\s*)(?:{'|'.join(names)})\s*[:;]\s*"


# doc_type -> list of (field id, pattern on one line, value transform)
RULES: dict[str, list[Rule]] = {
    "passport": [
        ("full_name", _label("Name") + r"(.+)$", _with(name_last_first, 0.99)),
        ("_surname", _label("Surname", "Familienname", "Nachname") + r"(.+)$", _with(name_last_first, 0.99)),
        ("_given", _label("Given names?", r"Vorname(?:n|\(n\))?") + r"(.+)$", _with(name_last_first, 0.99)),
        ("nationality", _label("Nationality", "Staatsangehörigkeit") + r"(.+)$", _with(nationality, 0.98)),
        ("dob", _label("Date of birth", "Geburtsdatum", "Geboren am") + DATE, _plain(0.99)),
        ("id_number", _label(r"Passport no\.?", r"Pass-?\s?(?:nummer|nr\.?)", r"Document no\.?") + r"([A-Z0-9]\d{7})\b", _plain(0.97)),
        ("id_expiry", _label("Date of expiry", "Gültig bis") + DATE, _plain(0.96)),
    ],
    "meldezettel": [
        ("full_name", _label("Name") + r"(.+)$", _with(name_last_first, 0.97)),
        ("_surname", _label("Familienname", "Nachname") + r"(.+)$", _with(name_last_first, 0.97)),
        ("_given", _label(r"Vorname(?:n|\(n\))?") + r"(.+)$", _with(name_last_first, 0.97)),
        ("dob", _label("Geburtsdatum", "Geboren am") + DATE, _plain(0.97)),
        ("address", _label("Adresse", "Anschrift", "Wohnadresse") + r"(.+)$", _plain(0.91)),
    ],
    "payslip": [
        ("full_name", _label("Dienstnehmer(?:in)?", "Arbeitnehmer(?:in)?") + r"(.+)$", _with(name_last_first, 0.9)),
        ("employer", _label("Dienstgeber", "Arbeitgeber") + r"(.+)$", _plain(0.95)),
        ("address", _label("Adresse", "Anschrift", "Wohnadresse") + r"(.+)$", _plain(0.88)),
        ("occupation", _label("Tätigkeit", "Beruf", "Position") + r"(.+)$", job_title),
        # The numbered points of a Dienstzettel, as in the template of the Austrian Economic Chamber.
        ("employer", r"^\d+\.\s*Name und Anschrift des Arbeitgebers\s*:\s*([^,]+),", _plain(0.95)),
        ("full_name", r"^\d+\.\s*Name und Anschrift des Arbeitnehmers\s*:\s*([^,]+),", _with(name_last_first, 0.9)),
        ("address", r"^\d+\.\s*Name und Anschrift des Arbeitnehmers\s*:\s*[^,]+,\s*(.+)$", _plain(0.88)),
        ("occupation", r"^\d+\.\s*Vorgesehene Verwendung[^:]*:\s*(.+)$", job_title),
    ],
}


MONTHS = {m: n for n, names in enumerate(("jan jän", "feb", "mar mär mrz", "apr", "may mai", "jun", "jul", "aug", "sep", "oct okt", "nov", "dec dez"), 1)
          for m in names.split()}


_DATE = re.compile(r"\b(\d{2})[. /]\s?(\d{2}|[^\W\d_]{3,9})[. /]\s?(?:[^\W\d_]{3}\s)?(\d{4})\b")


def dates_in(raw: str) -> list[tuple[str, str]]:
    """Dates as printed, and in the form's format: '05 JUN 2003' -> '05.06.2003'."""
    found = []
    for m in _DATE.finditer(raw):
        month = int(m[2]) if m[2].isdigit() else MONTHS.get(m[2][:3].casefold())
        if month and 1 <= month <= 12:
            found.append((m[0], f"{m[1]}.{month:02}.{m[3]}"))
    return found


ADDRESS_BOXES = ("_street", "_house", "_stair", "_door", "_postal", "_city")


def _only_date(text: str) -> str | None:
    """With several dates there is no telling which one is meant."""
    dates = dates_in(text)
    return dates[0][1] if len(dates) == 1 else None


def _document_number(text: str) -> str | None:
    return text.replace(" ", "") if re.fullmatch(r"[A-Z0-9 ]{7,12}", text) else None


# What the text of a box means. Fields that are not listed take it as it is.
BOX_VALUES: dict[str, Callable[[str], str | None]] = {
    "_surname": lambda text: name_last_first(text.split(",")[0]),       # an academic degree may follow the comma
    "_given": lambda text: name_last_first(text.replace(",", " ")),     # "Anna, Maria" are two given names
    "full_name": name_last_first,
    "dob": _only_date,
    "id_expiry": _only_date,
    "nationality": nationality,
    "id_number": _document_number,
}


def _boxes(lines: list[Line]) -> list[Candidate]:
    """Values found by the position of their label, turned into candidates."""
    out: list[Candidate] = []
    address: dict[str, tuple[str, Line, float]] = {}
    moving_out = next((i for i, line in enumerate(lines) if line.text.casefold().startswith("abmeldung")), len(lines))
    for name, text, line, at in values_by_position(lines):
        sure = min(0.95 if line.doc_type == "passport" else 0.9, _sure(line, text))
        if name in ADDRESS_BOXES:
            if at < moving_out:  # below it is the address the customer leaves
                address.setdefault(name, (text, line, sure))
        elif name == "occupation":
            if not re.search(r"[.;]\s", text):  # otherwise a sentence, see prose.py
                value, conf = job_title(text)
                out.append(Candidate(name, value, min(sure, conf), line, printed=text))
        elif meaning := BOX_VALUES.get(name, str)(text):
            out.append(Candidate(name, meaning, sure, line, printed=text))
    return [*out, *_address(address)]


def _address(boxes: dict[str, tuple[str, Line, float]]) -> list[Candidate]:
    """'Beispielgasse', '7', '12', '1100', 'Wien' -> 'Beispielgasse 7/12, 1100 Wien'."""
    if not {"_street", "_house", "_postal", "_city"} <= set(boxes):
        return []
    part = {name: text for name, (text, _, _) in boxes.items()}
    line = boxes["_street"][1]
    number = "/".join(part[name] for name in ("_house", "_stair", "_door") if part.get(name))
    value = f"{part['_street']} {number}, {part['_postal']} {part['_city'].split(',')[0].strip()}"
    # A box that OCR overlooked would leave no trace, so on a scan a person compares.
    note = "Put together from several boxes. Check that no number is missing." if line.scanned else ""
    return [Candidate("address", value, min(sure for _, _, sure in boxes.values()), line, note=note)]


def _sentences(lines: list[Line]) -> list[Candidate]:
    out = []
    for field, text, line, note in values_in_sentences([line for line in lines if line.doc_type == "payslip"]):
        value, conf = job_title(text) if field == "occupation" else (name_last_first(text), 0.9) if field == "full_name" else (text, 0.9)
        out.append(Candidate(field, value, min(conf, _sure(line, text)), line, printed=text, note=note))
    return out


def _sure(line: Line, printed: str) -> float:
    """A scan is only as sure as its OCR; stored text is certain."""
    confidence = line.confidence_in(printed)
    return 1.0 if confidence is None else confidence


def extract_rules(lines: list[Line]) -> list[Candidate]:
    """Three kinds of rules, the most certain first: labels with a colon, boxes, sentences.

    A later kind only fills what an earlier one did not find in this document.
    """
    out = _join_names(_labelled(lines))
    for more in (_boxes, _sentences):
        have = {c.field for c in out}
        out += [c for c in _join_names(more(lines)) if c.field not in have]
    return out


def _labelled(lines: list[Line]) -> list[Candidate]:
    """Match every "label: value" rule against every line.

    Some forms print the label on one line and the value below it. A line that
    ends with a colon is therefore read together with the next one, unless that
    is a label itself. The source is the line that holds the value.
    """
    out: list[Candidate] = []
    for i, label in enumerate(lines):
        line, text = label, label.text
        if text.endswith(":") and i + 1 < len(lines):
            below = lines[i + 1]
            if (below.document, below.page) == (label.document, label.page) and ":" not in below.text:
                line, text = below, f"{text} {below.text}"
        for field, pattern, transform in RULES.get(line.doc_type, []):
            m = re.search(pattern, text, flags=re.IGNORECASE)
            if not m:
                continue
            value, conf = transform(m.group(1)) if transform else (m.group(1).strip(), 0.9)
            printed = m.group(1).strip()
            out.append(Candidate(field, value, min(conf, _sure(line, printed)), line, printed=printed))
    return out


def other_reading(name: Candidate) -> str | None:
    """The name as the other OCR engine has it. None if there is no other reading, "" if it makes no sense as a name."""
    if name.other is not None or not name.line.scanned:
        return name.other
    pieces = name.line.pieces_of(name.printed)
    if len(pieces) == 1 and pieces[0].text == name.printed:  # the bare value, without its label
        other = pieces[0].other
        return name_last_first({"_surname": other.split(",")[0], "_given": other.replace(",", " ")}.get(name.field, other))
    again = _labelled([replace(name.line, text=name.line.other)])
    return next((c.value for c in again if c.field == name.field), "")


def _join_names(candidates: list[Candidate]) -> list[Candidate]:
    """Forms with separate surname and given-name lines: join them, per document."""
    out = [c for c in candidates if not c.field.startswith("_")]
    whole = {c.line.document for c in out if c.field == "full_name"}
    for last in (c for c in candidates if c.field == "_surname" and c.line.document not in whole):
        first = next((c for c in candidates if c.field == "_given" and c.line.document == last.line.document), None)
        if first:
            sure = min(first.confidence, last.confidence)
            readings = other_reading(first), other_reading(last)
            other = None if None in readings else " ".join(r for r in readings if r) if all(readings) else ""
            out.append(Candidate("full_name", f"{first.value} {last.value}", sure, last.line, other=other, printed=last.printed))
    return out


class LLMExtractor(Protocol):
    """The only component allowed to call a language model (see llm.py).

    It gets the lines of one document and the questionnaire fields the rules
    missed there. Every candidate must point at the line its value stands on.
    """

    def extract(self, lines: list[Line], missing: list[dict]) -> list[Candidate]: ...
