"""Downloads of an approved case. Every export is on record."""

from __future__ import annotations

import csv
import io

from fastapi import APIRouter, HTTPException, Response

from ..export_docx import TEMPLATES, case_values, fill_template
from ..export_pdf import fill_pdf, not_showable
from ..inputs import spreadsheet_safe
from ..models import AuditEntry, Case
from ..state import store
from .common import MAY_EXPORT, CaseId, User, found

router = APIRouter(prefix="/api/cases")


def _export(case_id: str, user: str, kind: str) -> Case:
    """The approved case, with the export itself on record."""
    with store.edit(case_id) as entry:
        case = found(entry)
        if case.status != "approved":
            raise HTTPException(409, "Approve the case before exporting")
        case.audit.append(AuditEntry(actor=user, action="exported", new=kind))
    return case


@router.get("/{case_id}/export", dependencies=[MAY_EXPORT])
def export(case_id: CaseId, user: User) -> dict:
    """Filled questionnaire as JSON, with the origin of every value and the audit log."""
    case = _export(case_id, user, "JSON")
    return {
        "case": case.id,
        "questionnaire": {f.id: f.value for f in case.fields},
        "origins": {
            f.id: {"method": f.method, "status": f.status.value, "source": f.source.model_dump() if f.source else None}
            for f in case.fields
        },
        "audit": [a.model_dump(mode="json") for a in case.audit],
    }


@router.get("/{case_id}/export.csv", dependencies=[MAY_EXPORT])
def export_csv(case_id: CaseId, user: User) -> Response:
    """Questionnaire as CSV for Excel, with formula-like values neutralised."""
    case = _export(case_id, user, "CSV")
    out = io.StringIO()
    writer = csv.writer(out, delimiter=";")
    writer.writerow(["field", "label", "value", "origin", "source document", "page", "line"])
    for f in case.fields:
        src = f.source
        writer.writerow([f.id, f.label, spreadsheet_safe(f.value), "staff" if f.method == "staff" else "document",
                         spreadsheet_safe(src.document) if src else "", src.page if src else "", src.line if src else ""])
    return Response(
        content="\ufeff" + out.getvalue(),
        media_type="text/csv; charset=utf-8",
        headers={"Content-Disposition": f'attachment; filename="{case.id}.csv"'},
    )


@router.get("/{case_id}/export.docx", dependencies=[MAY_EXPORT])
def export_docx(case_id: CaseId, user: User) -> Response:
    """Questionnaire as an editable Word document, filled from the template."""
    if not (TEMPLATES / f"{found(store.get(case_id)).questionnaire}.docx").exists():
        raise HTTPException(404, "There is no Word form for this questionnaire")
    case = _export(case_id, user, "Word")
    return Response(
        content=fill_template(case.questionnaire, case_values(case)),
        media_type="application/vnd.openxmlformats-officedocument.wordprocessingml.document",
        headers={"Content-Disposition": f'attachment; filename="{case.id}.docx"'},
    )


@router.get("/{case_id}/export.pdf", dependencies=[MAY_EXPORT])
def export_pdf(case_id: CaseId, user: User) -> Response:
    """Questionnaire as a PDF form whose fields stay editable."""
    case = found(store.get(case_id))
    if not (TEMPLATES / f"{case.questionnaire}.pdf").exists():
        raise HTTPException(404, "There is no PDF form for this questionnaire")
    if letters := not_showable({f.id: f.value for f in case.fields}):
        raise HTTPException(409, f"The PDF form cannot show {' '.join(letters)} reliably. Download the Word form instead.")
    case = _export(case_id, user, "PDF")
    return Response(
        content=fill_pdf(case.questionnaire, case_values(case)),
        media_type="application/pdf",
        headers={"Content-Disposition": f'attachment; filename="{case.id}.pdf"'},
    )
