"""Layer 3 (check and map): pick one value per questionnaire field and flag doubts.

- Source priority comes from the questionnaire config (e.g. the Meldezettel is
  the authority for the address).
- Values that disagree across documents are flagged with a note naming both.
- Low confidence, expired IDs and values in the wrong format are flagged.
- Fields with no value are marked missing.
"""

from __future__ import annotations

from datetime import date, datetime

from ..inputs import InvalidValue, validate_field
from ..models import FieldRecord, Source, Status, Suggestion
from .extract import Candidate

LOW_CONFIDENCE = 0.85

DOC_NAMES = {"passport": "Passport", "meldezettel": "Meldezettel", "payslip": "Payslip"}


def _norm(v: str) -> str:
    return " ".join(v.lower().replace(",", " ").split())


def value_notes(spec: dict, value: str, today: date | None = None) -> list[str]:
    """Doubts about a valid value itself, whether the service read it or staff typed it."""
    if spec.get("check") == "not_expired":
        try:
            if datetime.strptime(value, "%d.%m.%Y").date() < (today or date.today()):
                return ["The document has expired."]
        except ValueError:
            pass
    return []


def _conflict_notes(spec: dict, best: Candidate, others: list[Candidate]) -> list[str]:
    notes, seen = [], {_norm(best.value)}
    for o in others:
        if _norm(o.value) in seen:
            continue
        seen.add(_norm(o.value))
        if o.line.doc_type == best.line.doc_type:  # e.g. two passports: neither has priority
            notes.append(f"{o.line.document} shows {o.value}, {best.line.document} shows {best.value}.")
        else:
            name, best_name = DOC_NAMES[o.line.doc_type], DOC_NAMES[best.line.doc_type]
            notes.append(f"The {name} shows {o.value}. The {best_name} has priority, so its value was used.")
    if notes and spec.get("check") == "same_person":
        notes.append("Check that all documents belong to the same customer.")
    return notes


def build_fields(config: list[dict], candidates: list[Candidate], today: date | None = None) -> list[FieldRecord]:
    records: list[FieldRecord] = []
    for spec in config:
        fid, priority = spec["id"], spec.get("sources", [])
        cands = [c for c in candidates if c.field == fid and c.line.doc_type in priority]
        cands.sort(key=lambda c: (priority.index(c.line.doc_type), -c.confidence))

        base = dict(
            id=fid, label=spec["label"], section=spec["section"], placeholder=spec.get("placeholder"),
            format=spec.get("format", "text"), max_length=spec.get("max_length"),
        )
        if not cands:
            records.append(FieldRecord(**base, status=Status.MISSING))
            continue

        best = cands[0]
        notes = _conflict_notes(spec, best, cands[1:])
        try:
            validate_field(spec, best.value)
        except InvalidValue as e:
            notes.append(f"Correct this value. {e}")
        if best.confidence < LOW_CONFIDENCE:
            notes.append("Low confidence: the source abbreviates or is unclear. Confirm the wording.")
        notes += value_notes(spec, best.value, today)

        read = dict(
            value=best.value,
            confidence=best.confidence,
            method=best.method,
            source=Source(
                document=best.line.document, doc_type=best.line.doc_type,
                page=best.line.page, line=best.line.number, text=best.line.text,
            ),
        )
        records.append(
            FieldRecord(
                **base, **read, suggestion=Suggestion(**read),
                status=Status.FLAGGED if notes else Status.AUTO, note=" ".join(notes) or None,
            )
        )
    return records
