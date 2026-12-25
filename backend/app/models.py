"""Data model shared by the pipeline, the API and the review screen.

Every questionnaire field travels as one FieldRecord: its value, how sure the
service is, where the value came from, and what a person has done with it.
"""

from __future__ import annotations

from datetime import UTC, datetime
from enum import StrEnum

from pydantic import BaseModel, Field


class Status(StrEnum):
    AUTO = "auto"          # filled by the service, no issue found
    FLAGGED = "flagged"    # filled, but a check needs a person's eye
    MISSING = "missing"    # not found in any document
    EDITED = "edited"      # changed by staff
    CHECKED = "checked"    # flagged value confirmed by staff


class Source(BaseModel):
    document: str      # file name of the uploaded document
    doc_type: str      # passport, meldezettel, payslip, unknown
    page: int          # 1-based
    line: int          # 1-based line number on that page
    text: str          # the full source line, shown in the viewer
    box: tuple[float, float, float, float] | None = None  # where the value is on the page, as fractions


class Suggestion(BaseModel):
    """What the service read. Never changes, so an edit can always be compared with it."""

    value: str
    confidence: float
    method: str        # "rule" or "llm"
    source: Source


class FieldRecord(BaseModel):
    """`source` and `confidence` describe the current value. A value typed by
    staff has method "staff" and no source: it must not claim a document line.
    """

    id: str
    label: str
    section: str
    value: str = ""
    confidence: float | None = None
    source: Source | None = None
    method: str | None = None  # "rule", "llm" or "staff"
    suggestion: Suggestion | None = None
    status: Status
    note: str | None = None
    placeholder: str | None = None
    format: str = "text"         # date, id_document, yes_no, name, text
    max_length: int | None = None


class DocLine(BaseModel):
    page: int
    line: int
    text: str


class DocumentView(BaseModel):
    name: str
    doc_type: str
    lines: list[DocLine]
    pages: int = 0       # page images available for the viewer
    scanned: bool = False


class AuditEntry(BaseModel):
    at: datetime = Field(default_factory=lambda: datetime.now(UTC))
    actor: str
    action: str              # uploaded, extracted, edited, checked, approved, exported
    field: str | None = None
    old: str | None = None
    new: str | None = None
    seal: str | None = None  # links this entry to the one before (see crypto.py)


class Case(BaseModel):
    id: str = ""  # given by the store
    customer_type: str
    questionnaire: str = "private_customer_v1"  # stays with the case when another form is introduced
    status: str = "in_review"  # in_review, approved
    documents: list[DocumentView]
    fields: list[FieldRecord]
    warnings: list[str] = []   # about whole documents, e.g. one that was not recognised
    audit: list[AuditEntry] = []

    @property
    def exported(self) -> bool:
        return any(entry.action == "exported" for entry in self.audit)

    def unresolved(self) -> list[FieldRecord]:
        return [f for f in self.fields if f.status in (Status.FLAGGED, Status.MISSING)]
