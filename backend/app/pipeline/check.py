"""Layer 3 (check and map): pick one value per questionnaire field and flag doubts.

- Source priority comes from the questionnaire config (e.g. the Meldezettel is
  the authority for the address).
- Values that disagree across documents are flagged with a note naming both.
- A passport's machine-readable zone confirms or contradicts what was read.
- Numbers and dates from a scan need a second source, or a person looks at them.
- Low confidence, expired IDs and values in the wrong format are flagged.
- Fields with no value are marked missing.
"""

from __future__ import annotations

import re
from dataclasses import replace
from datetime import date, datetime

from ..inputs import InvalidValue, validate_field
from ..models import FieldRecord, Source, Status, Suggestion
from .extract import Candidate, other_readings
from .mrz import Zone, is_proven, name_key, same_shape

LOW_CONFIDENCE = 0.85

DOC_NAMES = {"passport": "Passport", "meldezettel": "Meldezettel", "payslip": "Payslip"}


def _norm(v: str) -> str:
    return " ".join(v.lower().replace(",", " ").split())


def _same(field: str, a: str, b: str) -> bool:
    return name_key(a) == name_key(b) if field == "full_name" else _norm(a) == _norm(b)


def _from_zone(fid: str, zones: dict[str, Zone]) -> list[Candidate]:
    """Fall back to the machine-readable zone when the printed text gave nothing."""
    return [Candidate(fid, z[fid][0], 0.97, z[fid][1]) for z in zones.values() if fid in z and (is_proven(z) or fid == "full_name")]


def _evidence_notes(spec: dict, best: Candidate, others: list[Candidate], zones: dict[str, Zone]) -> tuple[list[str], bool]:
    """Doubts about how the value was read, and whether a second source confirms it."""
    fid, notes = spec["id"], []
    zone_value = zones.get(best.line.document, {}).get(fid)
    from_zone = bool(zone_value and zone_value[1] == best.line)
    in_zone = bool(zone_value and _same(fid, zone_value[0], best.value))
    if from_zone and fid == "full_name":
        notes.append("Read from the machine-readable zone, which has no umlauts or accents. Check the spelling.")
    elif zone_value and not in_zone:
        notes.append(f"The passport's machine-readable zone says {zone_value[0]}. Compare it with the document.")
    confirmed = in_zone or any(o.line.document != best.line.document and _same(fid, o.value, best.value) for o in others)
    if fid == "full_name" and not from_zone:
        spellings = {o.value for o in others if o.line.doc_type != best.line.doc_type and _same(fid, o.value, best.value)}
        if different := sorted(spellings - {best.value}):
            notes.append(f"Another document spells it {' or '.join(different)}.")
        elif "SS" in best.printed and best.printed.isupper() and all(o.printed.isupper() for o in others if _same(fid, o.value, best.value)):
            notes.append("Printed in capitals, where SS can stand for ß. Check the spelling.")
    if best.line.scanned and spec.get("critical") and not confirmed:
        notes.append("Read from a scan and not confirmed by a second source. Compare it with the image.")
    if fid == "full_name" and not from_zone:
        different = sorted({o for o in other_readings(best) if o and o != best.value})
        if different:
            notes.append(f"It could also read {' or '.join(different)}. Compare the letters with the image.")
        elif best.line.others and not any(other_readings(best)):
            notes.append("Compare the name with the image.")
    if fid == "id_number" and best.value[:1].isdigit() and not confirmed:
        notes.append("Austrian passport numbers start with a letter. Correct this value.")
    if not best.line.visible:
        notes.append("The text stored in this file differs from what the page shows. Compare it with the image.")
    if fid == "address" and not re.search(r"\d.*\b\d{4,5}\b", best.value):
        notes.append("The address looks incomplete. Compare it with the document.")
    if best.note:
        notes.append(best.note)
    if best.method == "llm":
        notes.append("Suggested by the language model. Compare it with the document.")
    return notes, confirmed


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


def build_fields(
    config: list[dict], candidates: list[Candidate], today: date | None = None, zones: dict[str, Zone] | None = None
) -> list[FieldRecord]:
    zones = zones or {}
    records: list[FieldRecord] = []
    for spec in config:
        fid, priority = spec["id"], spec.get("sources", [])
        cands = [c for c in candidates if c.field == fid and c.line.doc_type in priority]
        if not cands and "passport" in priority:
            cands = _from_zone(fid, zones)
        cands.sort(key=lambda c: (priority.index(c.line.doc_type), -c.confidence))

        base = dict(
            id=fid, label=spec["label"], section=spec["section"], placeholder=spec.get("placeholder"),
            format=spec.get("format", "text"), max_length=spec.get("max_length"),
        )
        if not cands:
            records.append(FieldRecord(**base, status=Status.MISSING))
            continue

        best = cands[0]
        zone = zones.get(best.line.document, {})
        proven = zone.get(fid) if is_proven(zone) and fid != "full_name" else None
        if best.line.scanned and proven and fid == "id_number" and same_shape(proven[0], best.value):
            best = cands[0] = replace(best, value=proven[0])  # Z read as 2: the check digit settles it
        if best.line.scanned and proven and not _same(fid, proven[0], best.value):
            # The zone was read correctly, so the printed line was misread or the two really differ. A person decides.
            cands = [Candidate(fid, proven[0], 0.8, proven[1]), *cands]
            printed, best = best, cands[0]
        else:
            printed = None
        notes = _conflict_notes(spec, best, cands[1:])
        evidence, confirmed = _evidence_notes(spec, best, cands[1:], zones)
        notes += evidence
        if printed:
            notes = [f"Taken from the machine-readable zone, whose check digits fit. The printed line reads {printed.value}. Compare them."]
        try:
            validate_field(spec, best.value)
        except InvalidValue as e:
            notes.append(f"Correct this value. {e}")
        if best.confidence < LOW_CONFIDENCE and not notes and not (confirmed and best.line.scanned):
            notes.append("Low confidence: the source abbreviates or is unclear. Confirm the wording.")
        notes += value_notes(spec, best.value, today)

        read = dict(
            value=best.value,
            confidence=max(best.confidence, 0.99) if confirmed and best.line.scanned else best.confidence,
            method=best.method,
            source=Source(
                document=best.line.document, doc_type=best.line.doc_type,
                page=best.line.page, line=best.line.number, text=best.line.text, box=best.line.box_of(best.printed),
            ),
        )
        records.append(
            FieldRecord(
                **base, **read, suggestion=Suggestion(**read),
                status=Status.FLAGGED if notes else Status.AUTO, note=" ".join(notes) or None,
            )
        )
    return records
