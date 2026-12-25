"""The rules of a review, without anything about HTTP or storage.

Every change keeps the origin of the value honest and leaves an entry in the audit log.
"""

from __future__ import annotations

from pathlib import Path

from . import settings
from .inputs import validate_field
from .models import AuditEntry, Case, FieldRecord, Status
from .pipeline import document_warnings, load_questionnaire, run_pipeline
from .pipeline.check import value_notes
from .pipeline.extract import LLMExtractor


def prefill(customer_type: str, paths: list[Path], user: str = "", llm: LLMExtractor | None = None) -> tuple[Case, dict[tuple[int, int], bytes]]:
    """A new case with everything the documents say, and the page images."""
    questionnaire = settings.QUESTIONNAIRES[customer_type]
    result = run_pipeline(paths, load_questionnaire(questionnaire), llm=llm)
    documents, fields = result.documents, result.fields
    case = Case(customer_type=customer_type, questionnaire=questionnaire, documents=documents, fields=fields, warnings=document_warnings(documents))
    if user:
        case.audit.append(AuditEntry(actor=user, action="uploaded", new=", ".join(d.name for d in documents)))
    filled = sum(1 for f in fields if f.value)
    flagged = sum(1 for f in fields if f.status == Status.FLAGGED)
    papers = "1 document" if len(documents) == 1 else f"{len(documents)} documents"
    summary = f"pre-filled {filled} of {len(fields)} fields from {papers}; {flagged} to check"
    case.audit.append(AuditEntry(actor="Service", action="extracted", new=summary))
    return case, result.images


def change_value(case: Case, field: FieldRecord, spec: dict, raw: str, user: str) -> None:
    """Staff typed a value. Raises InvalidValue if it does not fit the field."""
    value = validate_field(spec, raw)
    if value == field.value:
        return
    case.audit.append(AuditEntry(actor=user, action="edited", field=field.id, old=field.value, new=value))
    read = field.suggestion
    if read and value == read.value:  # typed back to what the document says
        field.source, field.confidence, field.method = read.source, read.confidence, read.method
    else:
        field.source, field.confidence, field.method = None, None, "staff" if value else None
    field.value = value
    notes = value_notes(spec, value)
    field.note = " ".join(notes) or None
    field.status = Status.MISSING if not value else Status.FLAGGED if notes else Status.EDITED


def confirm_value(case: Case, field: FieldRecord, spec: dict, user: str) -> None:
    """Staff compared a flagged value with the document. A value in the wrong format has to be corrected instead."""
    if field.status != Status.FLAGGED:
        return
    validate_field(spec, field.value)
    case.audit.append(AuditEntry(actor=user, action="checked", field=field.id, new=field.value))
    field.status = Status.CHECKED


class SecondPersonNeeded(Exception):
    """Four-eyes rule: whoever worked on the case may not approve it."""


def approve(case: Case, user: str) -> None:
    """The caller makes sure that nothing is open."""
    if settings.FOUR_EYES and user in {entry.actor for entry in case.audit}:
        raise SecondPersonNeeded("You worked on this case. Someone else has to approve it.")
    case.status = "approved"
    case.audit.append(AuditEntry(actor=user, action="approved"))
