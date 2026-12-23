"""First step with the bank's own form: which fields does it have, and which can be pre-filled?

    python -m scripts.import_form form.pdf          fillable PDF
    python -m scripts.import_form form.docx         Word file with {{placeholders}} or a table "label | empty cell"
    python -m scripts.import_form form.docx --save bank_form_v1

Prints every field with the known field it matches. With --save it writes
app/config/bank_form_v1.json as a draft and, for Word files without placeholders, a copy of
the form with placeholders. Read the draft before using it: labels are matched by wording.
"""

from __future__ import annotations

import difflib
import json
import re
import shutil
import sys
import unicodedata
from pathlib import Path

from docx import Document
from pypdf import PdfReader

from app.export_docx import PLACEHOLDER, TEMPLATES, _all_paragraphs
from app.pipeline import CONFIG_DIR, load_questionnaire

KNOWN = {f["id"]: f for f in load_questionnaire()}
WORDING = {
    "full_name": ["name", "full name", "vor- und nachname", "vorname und nachname", "name des kunden", "name der kundin", "kunde", "familienname, vorname"],
    "dob": ["geburtsdatum", "geboren am", "date of birth"],
    "nationality": ["staatsangehörigkeit", "staatsbürgerschaft", "nationality"],
    "id_number": ["ausweisnummer", "passnummer", "nummer des ausweises", "nr. des ausweisdokuments", "id document number"],
    "id_expiry": ["gültig bis", "ausweis gültig bis", "ablaufdatum", "id valid until"],
    "address": ["adresse", "wohnadresse", "anschrift", "wohnsitz", "hauptwohnsitz", "residential address"],
    "occupation": ["beruf", "tätigkeit", "berufliche tätigkeit", "beschäftigung", "occupation"],
    "employer": ["arbeitgeber", "dienstgeber", "employer"],
    "source_funds": ["mittelherkunft", "herkunft der mittel", "herkunft der vermögenswerte", "source of funds"],
    "pep": ["politisch exponierte person", "pep", "pep-status", "politically exposed person"],
}
FROM_CASE = {"case_id", "customer_type", "approved_by", "approved_on"}
NEW_FIELD = {"section": "Other", "sources": [], "placeholder": "To be filled by staff", "format": "text", "max_length": 200}


def _plain(text: str) -> str:
    return re.sub(r"[^\w\s,./-]", "", unicodedata.normalize("NFC", text).casefold().replace("_", " ")).strip()


def match(label: str) -> str | None:
    if label in KNOWN or label in FROM_CASE:
        return label
    wanted = _plain(label)
    best = max(((difflib.SequenceMatcher(None, wanted, _plain(w)).ratio(), fid) for fid, words in WORDING.items() for w in words))
    return best[1] if best[0] >= 0.85 else None


def new_id(label: str, taken: set[str]) -> str:
    plain = unicodedata.normalize("NFD", _plain(label).replace("ß", "ss"))
    base = re.sub(r"[^a-z]+", "_", "".join(c for c in plain if not unicodedata.combining(c))).strip("_")[:36] or "field"
    name, n = base, 0
    while name in taken:
        n += 1
        name = f"{base}_{chr(96 + n)}"
    return name


def labels_of(path: Path) -> tuple[list[str], object]:
    if path.suffix.lower() == ".pdf":
        fields = PdfReader(str(path)).get_fields()
        if not fields:
            sys.exit("This PDF has no form fields. Use the Word version, or add form fields to it once.")
        return list(fields), None
    doc = Document(str(path))
    found = [m for p in _all_paragraphs(doc) for m in PLACEHOLDER.findall(p.text)]
    if found:
        return found, None
    empty = [(row.cells[i], row.cells[i + 1]) for t in doc.tables for row in t.rows for i in range(0, len(row.cells) - 1, 2)
             if row.cells[i].text.strip() and not row.cells[i + 1].text.strip()]
    if not empty:
        sys.exit("No placeholders and no table with empty cells found.")
    return [a.text.strip().rstrip(":") for a, _ in empty], (doc, empty)


def main() -> None:
    args = [a for a in sys.argv[1:] if a != "--save"]
    save = "--save" in sys.argv
    if len(args) != (2 if save else 1) or not Path(args[0]).is_file():
        sys.exit(__doc__)
    path = Path(args[0])
    labels, word = labels_of(path)
    fields, ids, taken = [], [], set(KNOWN) | FROM_CASE
    for label in labels:
        fid = match(label)
        if fid in ids:
            fid = None  # a second field with the same wording is probably somebody else's
        known = fid is not None
        fid = fid or new_id(label, taken)
        taken.add(fid)
        ids.append(fid)
        if fid not in FROM_CASE:
            spec = KNOWN[fid] if known else NEW_FIELD | {"id": fid}
            fields.append({**spec, "label": spec["label"] if known and label == fid else label})
        origin = "from the case" if fid in FROM_CASE else "pre-filled" if known and KNOWN[fid]["sources"] else "filled by staff"
        print(f"  {label[:44]:46}{fid:30}{origin}")
    ready = sum(1 for f in fields if f["sources"])
    print(f"\n{len(fields)} fields, {ready} of them can be pre-filled.")
    if not save:
        return
    name = args[1]
    if not re.fullmatch(r"[a-z0-9_]{3,40}", name) or (CONFIG_DIR / f"{name}.json").exists():
        sys.exit("Choose a new name with small letters, digits and _.")
    if path.suffix.lower() == ".pdf" and set(labels) != set(ids):
        sys.exit("The PDF's form fields have other names. Rename them as listed above (any PDF editor), then run this again.")
    (CONFIG_DIR / f"{name}.json").write_text(json.dumps({"name": path.stem, "note": "Draft made by scripts/import_form.py. Check every field.",
                                                        "fields": fields}, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    target = TEMPLATES / f"{name}{path.suffix.lower()}"
    if word:
        doc, cells = word
        for (_, cell), fid in zip(cells, ids, strict=True):
            cell.paragraphs[0].add_run("{{" + fid + "}}")
        doc.save(str(target))
    else:
        shutil.copyfile(path, target)
    print(f"Saved app/config/{name}.json and {target.name}. Try it with KYC_QUESTIONNAIRE={name}.")


if __name__ == "__main__":
    main()
