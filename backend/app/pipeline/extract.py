"""Layer 2 (extract): rules first, an LLM only for fields the rules missed.

Each rule is a regular expression on one line of one document type, so every
value points back to the exact line it came from. The LLM layer is the only
place a model may be called, and it is off unless configured.
"""

from __future__ import annotations

import re
from dataclasses import dataclass, replace
from typing import Callable, Protocol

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
    others: tuple[str, ...] | None = None  # for a name put together from two lines: its further readings


def _title(raw: str) -> str:
    """Capitalise words written in capitals, also after hyphens and apostrophes."""
    return re.sub(r"[^\W\d_]{2,}", lambda m: m[0].capitalize() if m[0].isupper() else m[0], raw)


def name_last_first(raw: str) -> str:
    """'HUBER, ANNA MARIA' or 'Huber, Anna Maria' -> 'Anna Maria Huber'."""
    if "," in raw:
        last, first = (part.strip() for part in raw.split(",", 1))
        raw = f"{first} {last}"
    return _title(" ".join(raw.split()))


def nationality(raw: str) -> str:
    """'ÖSTERREICH / AUSTRIA' -> 'Austria' (English part when bilingual)."""
    part = raw.split("/")[-1].strip()
    return "Austria" if part.casefold() == "österreich" else _title(part)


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
    ],
}


MONTHS = {m: n for n, names in enumerate(("jan jän", "feb", "mar mär mrz", "apr", "may mai", "jun", "jul", "aug", "sep", "oct okt", "nov", "dec dez"), 1)
          for m in names.split()}


def printed_date(raw: str) -> str | None:
    """'05.06.2003', '05 06 2003' or '05 JUN 2003' -> '05.06.2003'."""
    m = re.fullmatch(r"(\d{2})[. ]\s?(\d{2}|[^\W\d_]{3,9})[. /]\s?(?:[^\W\d_]{3}\s)?(\d{4})", raw.strip())
    if not m:
        return None
    month = int(m[2]) if m[2].isdigit() else MONTHS.get(m[2][:3].casefold())
    return f"{m[1]}.{month:02}.{m[3]}" if month else None


def _boxes(lines: list[Line]) -> list[Candidate]:
    """Values found by the position of their label, turned into candidates."""
    out, address, moving_out = [], {}, False
    abmeldung = [i for i, l in enumerate(lines) if l.text.casefold().startswith("abmeldung")]
    for name, text, line, at in values_by_position(lines):
        sure = min(0.95 if line.doc_type == "passport" else 0.9, line.confidence if line.confidence is not None else 1)
        value: str | None = text
        if name == "_surname":
            value = name_last_first(text.split(",")[0])  # an academic degree may follow the comma
        elif name in ("_given", "full_name"):
            value = name_last_first(text)
        elif name in ("dob", "id_expiry"):
            value = printed_date(text)
        elif name == "nationality":
            value = nationality(text)
        elif name == "id_number":
            value = text.replace(" ", "") if re.fullmatch(r"[A-Z0-9 ]{7,12}", text) else None
        elif name == "occupation":
            if re.search(r"[.;]\s", text):
                continue  # a sentence, see prose.py
            value, conf = job_title(text)
            sure = min(sure, conf)
        elif name in ("_street", "_house", "_stair", "_door", "_postal", "_city"):
            moving_out = any(i < at for i in abmeldung)  # the address the customer leaves
            if not moving_out and name not in address:
                address[name] = (text, line, sure)
            continue
        if value:
            out.append(Candidate(name, value, sure, line, printed=text))
    if {"_street", "_house", "_postal", "_city"} <= set(address):
        part = {k: v[0] for k, v in address.items()}
        number = "/".join(part[k] for k in ("_house", "_stair", "_door") if part.get(k))
        line = address["_street"][1]
        value = f"{part['_street']} {number}, {part['_postal']} {part['_city'].split(',')[0].strip()}"
        # A box that OCR overlooked would leave no trace, so on a scan a person compares.
        note = "Put together from several boxes. Check that no number is missing." if line.scanned else ""
        out.append(Candidate("address", value, min(v[2] for v in address.values()), line, note=note))
    return out


def _sentences(lines: list[Line]) -> list[Candidate]:
    out = []
    for field, text, line, note in values_in_sentences([l for l in lines if l.doc_type == "payslip"]):
        value, conf = job_title(text) if field == "occupation" else (name_last_first(text), 0.9) if field == "full_name" else (text, 0.9)
        out.append(Candidate(field, value, min(conf, line.confidence if line.confidence is not None else 1), line, printed=text, note=note))
    return out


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
            if line.confidence is not None:
                conf = min(conf, line.confidence)  # a scan is only as sure as its OCR
            out.append(Candidate(field, value, conf, line, printed=m.group(1).strip()))
    return out


def other_readings(name: Candidate) -> list[str]:
    """The name as the further OCR readings have it, taken through the same rules."""
    if name.others is not None:
        return list(name.others)
    if name.printed and not any(c.field == name.field for c in _labelled([name.line])):
        # The line holds the bare value, or it stands beside its label.
        bare = " ".join(name.line.text.split()) == name.printed
        return [name_last_first(text.split(",")[0] if name.field == "_surname" else text) for text in name.line.others] if bare else []
    again = [_labelled([replace(name.line, text=text, others=())]) for text in name.line.others]
    return [next((c.value for c in found if c.field == name.field), "") for found in again]


def _join_names(candidates: list[Candidate]) -> list[Candidate]:
    """Forms with separate surname and given-name lines: join them, per document."""
    out = [c for c in candidates if not c.field.startswith("_")]
    whole = {c.line.document for c in out if c.field == "full_name"}
    for last in (c for c in candidates if c.field == "_surname" and c.line.document not in whole):
        first = next((c for c in candidates if c.field == "_given" and c.line.document == last.line.document), None)
        if first:
            sure = min(first.confidence, last.confidence)
            readings = tuple(f"{a} {b}" if a and b else "" for a, b in zip(other_readings(first), other_readings(last)))
            out.append(Candidate("full_name", f"{first.value} {last.value}", sure, last.line, others=readings, printed=last.printed))
    return out


class LLMExtractor(Protocol):
    """The only component allowed to call a language model (see llm.py).

    It gets the lines of one document and the questionnaire fields the rules
    missed there. Every candidate must point at the line its value stands on.
    """

    def extract(self, lines: list[Line], missing: list[dict]) -> list[Candidate]: ...


class DisabledLLM:
    def extract(self, lines: list[Line], missing: list[dict]) -> list[Candidate]:
        return []
