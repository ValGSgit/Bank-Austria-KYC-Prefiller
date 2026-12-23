"""Layer 2 (extract): rules first, an LLM only for fields the rules missed.

Each rule is a regular expression on one line of one document type, so every
value points back to the exact line it came from. The LLM layer is the only
place a model may be called, and it is off unless configured.
"""

from __future__ import annotations

import re
from dataclasses import dataclass, replace
from typing import Callable, Protocol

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
    return _title(part)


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


def extract_rules(lines: list[Line]) -> list[Candidate]:
    """Match every rule against every line.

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
    return _join_names(out)


def other_readings(name: Candidate) -> list[str]:
    """The name as the further OCR readings have it, taken through the same rules."""
    again = [extract_rules([replace(name.line, text=text, others=())]) for text in name.line.others]
    return [next((c.value for c in found if c.field == name.field), "") for found in again]


def _join_names(candidates: list[Candidate]) -> list[Candidate]:
    """Forms with separate surname and given-name lines: join them, per document."""
    out = [c for c in candidates if not c.field.startswith("_")]
    whole = {c.line.document for c in out if c.field == "full_name"}
    for last in (c for c in candidates if c.field == "_surname" and c.line.document not in whole):
        first = next((c for c in candidates if c.field == "_given" and c.line.document == last.line.document), None)
        if first:
            sure = min(first.confidence, last.confidence)
            out.append(Candidate("full_name", f"{first.value} {last.value}", sure, last.line))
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
