"""Rules for forms without "label: value": the value stands beside its label or in the box below.

Works with the position of every word. A label is known wording from Austrian forms, and
its column reaches to the next label on the same row. OTHER lists labels that hold no
wanted value; they end a column, and some of them are traps, such as the name before the
first marriage.
"""

from __future__ import annotations

import difflib
import re
import unicodedata
from collections.abc import Iterable
from dataclasses import dataclass

from .read import Line, Word

GAP = 0.015        # a wider space than this separates label and value (share of the page width)
MAX_DROP = 2.5     # the value is at most this many label heights below its label

NAMES = {
    "_surname": ["familienname oder nachname", "familienname", "nachname", "surname", "familien- oder nachname", "name / surname", "name/surname",
                 "apellidos", "cognome", "nom"],
    "_given": ["vorname", "vornamen", "given names", "given name", "prénoms", "prénom(s)", "nombre", "nome"],
    "dob": ["geburtsdatum", "geboren am", "date of birth", "birth date", "date de naissance", "né(e) le"],
}
LABELS: dict[str, dict[str, list[str]]] = {
    "passport": {
        **NAMES,
        "nationality": ["staatsangehörigkeit", "nationality", "nationalité"],
        "id_number": [
            "passnummer", "pass-nr.", "pass nr.", "passport no.", "passport no", "ausweisnummer", "dokumentennummer", "document no.", "document number",
        ],
        "id_expiry": ["gültig bis", "date of expiry", "expiry date", "date d'expiration"],
    },
    "meldezettel": {
        **NAMES,
        "address": ["hauptwohnsitz", "wohnadresse", "anschrift", "adresse"],
        "_street": ["straße (platz)", "straße"],
        "_house": ["haus nr.", "hausnummer"],
        "_stair": ["stiege"],
        "_door": ["tür nr.", "türnummer"],
        "_postal": ["postleitzahl"],
        "_city": ["ortsgemeinde"],
    },
    "payslip": {
        "full_name": ["dienstnehmer", "dienstnehmerin", "arbeitnehmer", "arbeitnehmerin", "mitarbeiter", "mitarbeiterin"],
        "employer": ["dienstgeber", "arbeitgeber"],
        "occupation": ["tätigkeit", "verwendung", "funktion", "berufsbezeichnung", "beruf", "beschäftigt als", "position"],
    },
}
OTHER = [
    "familienname vor der ersten", "sonstiger name", "geschlecht", "geburtsort", "sexe", "sex", "ausstellungsdatum", "date of issue",
    "behörde", "authority", "staatsangehörigkeit", "reisedokument", "religionsbekenntnis", "personenstand", "familienstand",
    "gemeldet seit", "nebenwohnsitz", "ist diese unterkunft", "zuzug aus", "wenn nein", "unterkunftgeber", "personalnummer", "sv-nummer",
    "eintritt", "austritt", "kostenstelle", "abteilung", "einstufung", "steuerklasse", "größe", "height", "place of birth",
    "lieu de naissance", "type", "code", "signature", "unterschrift", "geburtsname", "name at birth", "abrechnungsmonat", "bankverbindung",
    "iban",
]


def _plain(word: str) -> str:
    return unicodedata.normalize("NFC", word).casefold().strip(":;,|")


@dataclass(frozen=True)
class Label:
    name: str
    first: int  # index of its first word on the line
    after: int  # index of the first word behind it
    x: float


def _phrases(doc_type: str) -> list[tuple[list[str], str]]:
    known = [(p.casefold().split(), name) for name, phrases in LABELS.get(doc_type, {}).items() for p in phrases]
    taken = {" ".join(words) for words, _ in known}
    known += [(p.casefold().split(), "") for p in OTHER if p.casefold() not in taken]
    return sorted(known, key=lambda k: -len(k[0]))


PHRASES = {doc_type: _phrases(doc_type) for doc_type in LABELS}


def _alike(wanted: list[str], found: list[str]) -> bool:
    """Equal, or one slip of the OCR. Short words must fit exactly."""
    a, b = " ".join(wanted), " ".join(found)
    return a == b or (len(a) >= 8 and difflib.SequenceMatcher(None, a, b, autojunk=False).ratio() >= 0.9)


def labels_on(line: Line) -> list[Label]:
    words, i = [_plain(w.text) for w in line.words], 0
    found: list[Label] = []
    while i < len(words):
        # A label opens the line, follows a wide gap, or follows the slash of a bilingual label.
        opens = i == 0 or line.words[i].x0 - line.words[i - 1].x1 > GAP or words[i - 1] == "/"
        hit = next(((w, n) for w, n in PHRASES.get(line.doc_type, []) if opens and _alike(w, words[i:i + len(w)])), None)
        if hit:
            same = found and found[-1].name == hit[1] and words[i - 1] == "/"
            if not same:
                found.append(Label(hit[1], i, i + len(hit[0]), line.words[i].x0))
            i += len(hit[0])
        else:
            i += 1
    return found


def _text(words: Iterable[Word]) -> str:
    """The words up to the first wide gap; what follows belongs to something else."""
    kept: list[Word] = []
    for word in words:
        if kept and word.x0 - kept[-1].x1 > GAP:
            break
        kept.append(word)
    return " ".join(w.text for w in kept if re.search(r"\w|^[/&]$", w.text)).strip(" |_[]:;/")


def _beside(line: Line, label: Label, end: int) -> str:
    """Words behind the label on the same row, once a clear gap or a colon has been passed."""
    for i in range(label.after, end):
        if line.words[i].x0 - line.words[i - 1].x1 > GAP or line.words[i - 1].text.endswith(":"):
            return _text(line.words[i:end])
    return ""


def _below(lines: list[Line], marked: list[list[Label]], at: int, label: Label, right: float) -> tuple[str, Line] | None:
    """The words in the box under a label. Translations of the label ("/Expiry date/Date d'expiration") are passed over."""
    above = lines[at]
    for line, labels in zip(lines[at + 1:at + 4], marked[at + 1:at + 4], strict=True):
        if not (line.box and above.box) or line.page != above.page or line.box[1] - above.box[3] > MAX_DROP * (above.box[3] - above.box[1]):
            return None
        own = [w for w in line.words if label.x - 0.01 <= w.x0 < right]
        if own and own[0].text.startswith("/"):
            above = line
        elif labels:
            return None  # the box is empty, and this is the next label
        else:
            return _text(own), line
    return None


def values_by_position(lines: list[Line]) -> list[tuple[str, str, Line, int]]:
    """(label name, text, line the text stands on, index of the label's line), in reading order."""
    marked = [labels_on(line) for line in lines]
    out = []
    for i, (line, labels) in enumerate(zip(lines, marked, strict=True)):
        for k, label in enumerate(labels):
            if not label.name:
                continue
            following = labels[k + 1] if k + 1 < len(labels) else None
            value, source = _beside(line, label, following.first if following else len(line.words)), line
            if not value and (found := _below(lines, marked, i, label, following.x - 0.004 if following else 1.0)):
                value, source = found
            if value:
                out.append((label.name, value, source, i))
    return out
