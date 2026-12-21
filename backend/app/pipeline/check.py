"""Layer 3 (check and map): pick one value per questionnaire field and flag doubts.

- Source priority comes from the questionnaire config (e.g. the Meldezettel is
  the authority for the address).
- Values that disagree across documents are flagged with a note naming both.
- Low confidence and expired IDs are flagged.
- Required fields with no value are marked missing.
"""

from __future__ import annotations

from datetime import date, datetime

from ..models import FieldRecord, Source, Status
from .extract import Candidate

LOW_CONFIDENCE = 0.85

DOC_NAMES = {"passport": "Passport", "meldezettel": "Meldezettel", "payslip": "Payslip"}


def _norm(v: str) -> str:
    return " ".join(v.lower().replace(",", " ").split())


def _expired(value: str, today: date) -> bool:
    try:
        return datetime.strptime(value, "%d.%m.%Y").date() < today
    except ValueError:
        return False


def build_fields(config: list[dict], candidates: list[Candidate], today: date | None = None) -> list[FieldRecord]:
    today = today or date.today()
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
        notes: list[str] = []
        others = [c for c in cands[1:] if _norm(c.value) != _norm(best.value)]
        for o in others:
            notes.append(
                f"The {DOC_NAMES.get(o.line.doc_type, o.line.document)} shows {o.value}. "
                f"The {DOC_NAMES.get(best.line.doc_type, best.line.document)} has priority, so its value was used."
            )
        if best.confidence < LOW_CONFIDENCE:
            notes.append("Low confidence: the source abbreviates or is unclear. Confirm the wording.")
        if spec.get("check") == "not_expired" and _expired(best.value, today):
            notes.append("The document has expired.")

        records.append(
            FieldRecord(
                **base,
                value=best.value,
                confidence=best.confidence,
                method=best.method,
                source=Source(
                    document=best.line.document,
                    doc_type=best.line.doc_type,
                    page=best.line.page,
                    line=best.line.number,
                    text=best.line.text,
                ),
                status=Status.FLAGGED if notes else Status.AUTO,
                note=" ".join(notes) or None,
            )
        )
    return records
