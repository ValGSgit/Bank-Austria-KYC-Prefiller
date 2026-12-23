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
from dataclasses import dataclass, field, replace
from datetime import date, datetime
from typing import Any

from ..inputs import InvalidValue, validate_field
from ..models import FieldRecord, Source, Status, Suggestion
from .extract import Candidate, other_reading
from .mrz import Zone, begins_like, same_name, same_shape
from .printed import printed_name, printed_value
from .read import Line

LOW_CONFIDENCE = 0.85
FAMILIAR = {"AUT", "D"}  # both OCR engines know every letter of German names, but not every accent there is

DOC_NAMES = {"passport": "Passport", "meldezettel": "Meldezettel", "payslip": "Payslip"}


def _norm(v: str) -> str:
    return " ".join(v.lower().replace(",", " ").split())


def _same(field: str, a: str, b: str) -> bool:
    return same_name(a, b) if field == "full_name" else _norm(a) == _norm(b)


@dataclass
class Evidence:
    """What is known about one field: the readings, best first, and what the machine-readable zone says."""

    spec: dict
    readings: list[Candidate]
    zone: Zone = field(default_factory=Zone)
    notes: list[str] = field(default_factory=list)

    @property
    def id(self) -> str:
        return self.spec["id"]

    @property
    def best(self) -> Candidate:
        return self.readings[0]

    @property
    def others(self) -> list[Candidate]:
        return self.readings[1:]

    @property
    def zone_value(self) -> str | None:
        return self.zone.values[self.id][0] if self.id in self.zone.values else None

    @property
    def from_zone(self) -> bool:
        return self.id in self.zone.values and self.zone.values[self.id][1] == self.best.line

    @property
    def in_zone(self) -> bool:
        if self.zone_value is None or self.from_zone:
            return False
        if self.id == "dob" and self.zone_value[:6] == self.best.value[:6]:  # the zone has only two digits for the year
            return self.zone_value[-2:] == self.best.value[-2:]
        if self.name_is_cut:
            return begins_like(self.zone_value, self.best.value)
        return _same(self.id, self.zone_value, self.best.value)

    @property
    def name_is_cut(self) -> bool:
        return self.id == "full_name" and self.zone.name_is_cut

    @property
    def confirmed(self) -> bool:
        """A second source says the same: the zone, or another document."""
        return self.in_zone or any(o.line.document != self.best.line.document and _same(self.id, o.value, self.best.value) for o in self.others)


def _zone_of(document: str, zones: dict[str, Zone]) -> Zone:
    """The zone of this document, or of the other side of the card if that was uploaded as a file of its own."""
    filled = {name: zone for name, zone in zones.items() if zone.values}
    return filled.get(document) or (next(iter(filled.values())) if len(filled) == 1 else Zone())


def _from_zone(fid: str, zones: dict[str, Zone], lines: list[Line]) -> list[Candidate]:
    """No label led to a value. The zone knows it, and the printed text often has it too."""
    found = []
    for zone in (z for z in zones.values() if fid in z.values):
        value, line = zone.values[fid]
        printed = printed_name(value, lines) if fid == "full_name" else printed_value(fid, value, lines)
        if printed:  # one check digit and the same value in print are enough
            found.append(printed)
        elif zone.is_proven or fid == "full_name":
            found.append(Candidate(fid, value, 0.97, line))
    unproven = [z.unproven[fid] for z in zones.values() if fid in z.unproven]
    return found or [Candidate(fid, value, 0.5, line, note="The check digit does not fit, so a character was misread.") for value, line in unproven]


def _settle_with_zone(e: Evidence, lines: list[Line]) -> None:
    """The printed line and the zone differ on a scan. Often one was only misread, and the check digits tell."""
    best, value = e.best, e.zone_value
    if value is None or not best.line.scanned or e.from_zone or e.in_zone:
        return
    if e.id == "full_name":
        if printed := printed_name(value, lines):  # the label led to the wrong words, or to too many
            e.readings = [printed, *e.others]
    elif e.zone.is_proven:
        if e.id == "id_number" and same_shape(value, best.value):  # Z read as 2
            e.readings = [replace(best, value=value), *e.others]
        elif printed := printed_value(e.id, value, lines):
            e.readings = [printed, *e.others]
        else:  # the printed line was misread, or the two really differ
            e.readings = [Candidate(e.id, value, 0.8, e.zone.values[e.id][1], note=f"The printed line reads {best.value}."), *e.readings]


def _zone_notes(e: Evidence) -> list[str]:
    """Doubts that come from the machine-readable zone, or from what it cannot tell."""
    notes = []
    if e.from_zone and e.id == "full_name":
        notes.append("Read from the machine-readable zone, which has no umlauts or accents. Check the spelling.")
    elif e.from_zone:
        notes.append("Taken from the machine-readable zone, whose check digits fit. Compare it with the printed line.")
    elif e.zone_value and not e.in_zone:
        notes.append(f"The machine-readable zone says {e.zone_value}. Compare it with the document.")
    if e.id == "full_name" and e.zone.country and e.zone.country not in FAMILIAR:
        notes.append("Document from another country. Compare the accents of the name with the image.")
    if e.name_is_cut:
        notes.append("The name is too long for the machine-readable zone. Check that no given name is missing.")
    return notes


def _reading_notes(e: Evidence) -> list[str]:
    """Doubts about how the value was read."""
    best, notes = e.best, _zone_notes(e)
    if e.id == "full_name" and not e.from_zone:
        notes += _spelling_notes(e)
    if best.line.scanned and e.spec.get("critical") and not e.confirmed and not e.from_zone:
        notes.append("Read from a scan and not confirmed by a second source. Compare it with the image.")
    if e.id == "id_number" and best.value[:1].isdigit() and not e.confirmed:
        notes.append("Austrian passport numbers start with a letter. Correct this value.")
    if not best.line.visible:
        notes.append("The text stored in this file differs from what the page shows. Compare it with the image.")
    if e.id == "address" and not re.search(r"\d.*\b\d{4,5}\b", best.value):
        notes.append("The address looks incomplete. Compare it with the document.")
    if best.note:
        notes.append(best.note)
    if best.method == "llm":
        notes.append("Suggested by the language model. Compare it with the document.")
    return notes


def _spelling_notes(e: Evidence) -> list[str]:
    """Letters of a name that other documents or the other OCR engine have differently."""
    best, notes = e.best, []
    same = [o for o in e.others if _same(e.id, o.value, best.value)]
    if different := sorted({o.value for o in same if o.line.doc_type != best.line.doc_type} - {best.value}):
        notes.append(f"Another document spells it {' or '.join(different)}.")
    elif "SS" in best.printed and best.printed.isupper() and all(o.printed.isupper() for o in same):
        notes.append("Printed in capitals, where SS can stand for ß. Check the spelling.")
    other = other_reading(best)
    if e.in_zone and other is not None and not same_name(other, best.value):
        other = None  # the zone confirms the letters, so only a difference in accents would matter
    if other and other != best.value:
        notes.append(f"It could also read {other}. Compare the letters with the image.")
    elif other == "":
        notes.append("Compare the name with the image.")
    return notes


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
    config: list[dict], candidates: list[Candidate], today: date | None = None, zones: dict[str, Zone] | None = None, lines: list[Line] | None = None
) -> list[FieldRecord]:
    """One record per questionnaire field. `lines` are all lines of the documents, to find the zone's values in print."""
    zones, printed = zones or {}, [line for line in lines or [] if line.doc_type == "passport"]
    return [_build(spec, candidates, zones, printed, today) for spec in config]


def _build(spec: dict, candidates: list[Candidate], zones: dict[str, Zone], printed: list[Line], today: date | None) -> FieldRecord:
    fid, priority = spec["id"], spec.get("sources", [])
    base: dict[str, Any] = dict(
        id=fid, label=spec["label"], section=spec["section"], placeholder=spec.get("placeholder"),
        format=spec.get("format", "text"), max_length=spec.get("max_length"),
    )
    readings = [c for c in candidates if c.field == fid and c.line.doc_type in priority]
    if not readings and "passport" in priority:
        readings = _from_zone(fid, zones, printed)
    if not readings:
        return FieldRecord(**base, status=Status.MISSING)
    readings.sort(key=lambda c: (priority.index(c.line.doc_type), -c.confidence))

    in_passport = readings[0].line.doc_type == "passport"
    e = Evidence(spec, readings, _zone_of(readings[0].line.document, zones) if in_passport else Zone())
    _settle_with_zone(e, printed)
    notes = _reading_notes(e) if e.from_zone else _conflict_notes(spec, e.best, e.others) + _reading_notes(e)
    best, sure = e.best, e.confirmed and e.best.line.scanned
    try:
        validate_field(spec, best.value)
    except InvalidValue as problem:
        notes.append(f"Correct this value. {problem}")
    if best.confidence < LOW_CONFIDENCE and not notes and not sure:
        notes.append("Low confidence: the source abbreviates or is unclear. Confirm the wording.")
    notes += value_notes(spec, best.value, today)

    read: dict[str, Any] = dict(
        value=best.value, confidence=max(best.confidence, 0.99) if sure else best.confidence, method=best.method,
        source=Source(document=best.line.document, doc_type=best.line.doc_type, page=best.line.page, line=best.line.number,
                      text=best.line.text, box=best.line.box_of(best.printed)),
    )
    return FieldRecord(**base, **read, suggestion=Suggestion(**read),
                       status=Status.FLAGGED if notes else Status.AUTO, note=" ".join(notes) or None)
