"""Rules for letters: confirmations of employment say in sentences what payslips say in boxes.

A company is recognised by its legal form, a person by the words in front of the name, an
occupation by the words around it. Sentences can say anything, so a person checks what was
read from a letter. Compared with language models in docs/decisions/0008.
"""

from __future__ import annotations

import re

from .read import Line

LEGAL_FORM = r"(?:GmbH(?:\s?&\s?Co\.?\s?(?:KG|OG))?|Ges\.\s?m\.\s?b\.\s?H\.?|AG|KG|OG|SE|e\.\s?U\.|eGen|Aktiengesellschaft|Privatstiftung)"
COMPANY = re.compile(rf"((?:[A-ZÄÖÜ0-9][\w.&'’-]*|&|und)(?:\s(?:[A-ZÄÖÜ0-9][\w.&'’-]*|&|und|gemeinnützige))*?\s{LEGAL_FORM})(?![\w])")
WORD = r"(?!Frau\b|Herrn?\b)[A-ZÄÖÜ][^\W\d_]*(?:[-'’][^\W\d_]+)*"
TITLE = r"(?:(?:Mag|Dr|DI|Ing|Prof|Dipl|Dkfm|MMag|DDr)\b\.?(?:-Ing\.)?\s?(?:\([A-Z]+\)\s?)?)"
NAME = rf"{TITLE}*({WORD}(?:\s{WORD}){{1,3}})"
# A person the letter is about, never the one it greets.
PERSON = [
    re.compile(rf"(?<!geehrte )(?<!geehrter )\b(?:Frau|Herrn?|Fr\.|Hr\.)\s+{NAME}"),
    re.compile(rf"\b(?:Mitarbeiter|Dienstnehmer|Arbeitnehmer|Name des (?:Dienst|Arbeit)nehmers|Bestätigung für)(?:in)?:?\s+{NAME}"),
    re.compile(rf"\bdass\s+{NAME}"),
    re.compile(rf"\b(?:Dr|Mag|DI|Ing)\.?\s{NAME}\s+(?:ist|steht|arbeitet)\b"),
]
ROLE = r"((?:[a-zäöü]{4,}(?:er|e|en)\s)?(?:Senior\s|Junior\s)?[A-ZÄÖÜ][\w/-]{3,}(?:\s[A-ZÄÖÜ][a-zäöüß]{5,})?)"
OCCUPATION = [
    re.compile(rf"\bals\s+{ROLE}(?=\W|$)"),
    re.compile(rf"\b(?:Funktion|Position|Tätigkeit|Verwendung|Dienststellung)(?:\s(?:als|einer|eines|der|des|ist|laut|gemäß|Dienstvertrag|Arbeitsvertrag))*:?\s+{ROLE}(?=\W|$)"),
]
NOT_A_ROLE = re.compile(r"(?:Voll|Teil)zeit|Angestellter? (?:unserer|der)")


def _joined(lines: list[Line]) -> tuple[str, list[int]]:
    """The text as one string, because sentences run over line ends, and where each line starts in it."""
    text, starts, before = "", [], ""
    for line in lines:
        if text and (":" in line.text or ":" in before):
            text += "| "  # a new entry, not the same sentence
        starts.append(len(text))
        text, before = text + line.text + " ", line.text
    return text, starts


def is_letter(lines: list[Line]) -> bool:
    return any(re.search(r"bestätigung|dienstzettel", line.text, re.IGNORECASE) for line in lines[:12])


def values_in_sentences(lines: list[Line]) -> list[tuple[str, str, Line, str]]:
    """(field, text, line it starts on, what a person should know about it)."""
    text, starts = _joined(lines)
    letter = is_letter(lines)
    found = []

    def add(field: str, m: re.Match, note: str) -> None:
        found.append((field, m[1], lines[max(i for i, s in enumerate(starts) if s <= m.start(1))], note))

    if not letter:
        # A payslip: the employer prints its own name on top. Further down a company could be anybody.
        if lines and (m := COMPANY.search(lines[0].text)):
            found.append(("employer", m[1], lines[0], ""))
        return found

    note = "Read from the sentences of a letter. Check it against the document."
    if m := next((m for line in lines[:3] if (m := COMPANY.search(line.text))), None) or COMPANY.search(text):
        line = next(line for line in lines if m[1] in line.text) if any(m[1] in line.text for line in lines) else lines[0]
        found.append(("employer", re.sub(r"^(?:Der |Die |Firma )+", "", m[1]), line, note))
    elif lines and not re.match(r"(?:An|Betreff|Sehr)\b", lines[0].text) and not re.search(r"bestätigung|dienstzettel", lines[0].text, re.IGNORECASE):
        found.append(("employer", lines[0].text, lines[0], "Taken from the first line of the letter. Check that this is the employer."))
    if m := next((m for p in PERSON if (m := p.search(text))), None):
        add("full_name", m, note)
    roles = [m for p in OCCUPATION for m in p.finditer(text) if not NOT_A_ROLE.match(m[1])]
    if roles:
        several = len({m[1] for m in roles}) > 1
        add("occupation", roles[0], f"The letter names several: {', '.join(dict.fromkeys(m[1] for m in roles))}. Choose the current one." if several else note)
    return found
