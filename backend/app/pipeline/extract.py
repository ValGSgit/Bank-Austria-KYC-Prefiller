"""Layer 2 (extract): rules first, an LLM only for fields the rules missed.

Each rule is a regular expression on one line of one document type, so every
value points back to the exact line it came from. The LLM layer is the only
place a model may be called, and it is off unless configured.
"""

from __future__ import annotations

import re
from dataclasses import dataclass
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


# doc_type -> list of (field id, pattern on one line, value transform)
RULES: dict[str, list[Rule]] = {
    "passport": [
        ("full_name", r"^Name:\s*(.+)$", _with(name_last_first, 0.99)),
        ("nationality", r"Nationality:\s*(.+)$", _with(nationality, 0.98)),
        ("dob", rf"Date of birth:\s*{DATE}", _plain(0.99)),
        ("id_number", r"Passport no\.:\s*([A-Z]\d{7})\b", _plain(0.97)),
        ("id_expiry", rf"Date of expiry:\s*{DATE}", _plain(0.96)),
    ],
    "meldezettel": [
        ("full_name", r"^Name:\s*(.+)$", _with(name_last_first, 0.97)),
        ("dob", rf"^Geburtsdatum:\s*{DATE}", _plain(0.97)),
        ("address", r"^Adresse:\s*(.+)$", _plain(0.91)),
    ],
    "payslip": [
        ("full_name", r"^Dienstnehmer:\s*(.+)$", _with(name_last_first, 0.9)),
        ("employer", r"^Dienstgeber:\s*(.+)$", _plain(0.95)),
        ("address", r"^Adresse:\s*(.+)$", _plain(0.88)),
        ("occupation", r"^Tätigkeit:\s*(.+)$", job_title),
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
            out.append(Candidate(field, value, conf, line))
    return out


class LLMExtractor(Protocol):
    """The only component allowed to call a language model.

    It receives the lines of one document and the field ids still missing,
    and must return candidates that point at a real line, so a person can
    check the source. Plug in the service the bank approves.
    """

    def extract(self, lines: list[Line], missing: list[str]) -> list[Candidate]: ...


class DisabledLLM:
    def extract(self, lines: list[Line], missing: list[str]) -> list[Candidate]:
        return []
