"""REST API for the KYC pre-filling MVP.

Run: uvicorn app.main:app --reload  (from backend/)
Docs: http://localhost:8000/docs
"""

from __future__ import annotations

import csv
import io
import tempfile
from pathlib import Path
from typing import Annotated

from fastapi import FastAPI, File, Form, HTTPException, Path as PathParam, Request, UploadFile
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import JSONResponse, Response
from pydantic import BaseModel, Field

from . import settings
from .inputs import InvalidValue, spreadsheet_safe, validate_field
from .models import AuditEntry, Case, Status
from .pipeline import load_questionnaire, run_pipeline
from .store import CaseStore
from .uploads import UploadRejected, validate_uploads

SAMPLES = Path(__file__).resolve().parent.parent / "samples"
ACTOR = "Sample User"  # replaced by the bank's sign-in later

CaseId = Annotated[str, PathParam(pattern=r"^KYC-\d{4}$", description="Case id, e.g. KYC-0142")]
FieldId = Annotated[str, PathParam(pattern=r"^[a-z_]{1,40}$")]

app = FastAPI(title="KYC Pre-fill API", version="0.2.0")
app.add_middleware(
    CORSMiddleware,
    allow_origins=settings.CORS_ORIGINS,
    allow_methods=["GET", "POST", "PATCH"],
    allow_headers=["Content-Type"],
)
store = CaseStore()
SPECS = {f["id"]: f for f in load_questionnaire()}


@app.middleware("http")
async def security_headers(request: Request, call_next):
    response = await call_next(request)
    response.headers["X-Content-Type-Options"] = "nosniff"
    response.headers["X-Frame-Options"] = "DENY"
    response.headers["Referrer-Policy"] = "no-referrer"
    response.headers["Permissions-Policy"] = "camera=(), microphone=(), geolocation=()"
    if request.url.path.startswith("/api/"):
        # Customer data must not be cached by browsers or proxies, and API answers are never pages.
        response.headers["Cache-Control"] = "no-store"
        response.headers["Content-Security-Policy"] = "default-src 'none'; frame-ancestors 'none'"
    return response


@app.exception_handler(UploadRejected)
async def upload_rejected(_: Request, exc: UploadRejected) -> JSONResponse:
    return JSONResponse(status_code=exc.status, content={"detail": {"message": str(exc), "file": exc.filename}})


def _new_case(case_id: str, customer_type: str, paths: list[Path]) -> Case:
    docs, fields = run_pipeline(paths)
    case = Case(id=case_id, customer_type=customer_type, documents=docs, fields=fields)
    filled = sum(1 for f in fields if f.value)
    flagged = sum(1 for f in fields if f.status == Status.FLAGGED)
    case.audit.append(AuditEntry(actor="Service", action="extracted",
                                 new=f"pre-filled {filled} of {len(fields)} fields from {len(docs)} documents; {flagged} need a check"))
    return case


def _seed() -> None:
    paths = sorted((SAMPLES / "kyc-0142").glob("*.txt"))
    store.put(_new_case("KYC-0142", settings.CUSTOMER_TYPES[0], paths))


_seed()


class FieldUpdate(BaseModel):
    value: str | None = Field(default=None, max_length=1000)
    checked: bool | None = None


def _case_or_404(case_id: str) -> Case:
    case = store.get(case_id)
    if case is None:
        raise HTTPException(404, "Case not found")
    return case


@app.get("/api/limits")
def limits() -> dict:
    """Upload limits, so the frontend can check files before sending them."""
    return {
        "max_files": settings.MAX_FILES,
        "max_file_bytes": settings.MAX_FILE_BYTES,
        "max_pdf_pages": settings.MAX_PDF_PAGES,
        "accepted": [".pdf", ".txt"],
        "customer_types": list(settings.CUSTOMER_TYPES),
    }


@app.get("/api/cases")
def list_cases() -> list[dict]:
    return [
        {
            "id": c.id,
            "customer_type": c.customer_type,
            "documents": len(c.documents),
            "status": c.status,
            "flagged": sum(f.status == Status.FLAGGED for f in c.fields),
            "missing": sum(f.status == Status.MISSING for f in c.fields),
        }
        for c in store.all()
    ]


@app.post("/api/cases", status_code=201)
async def create_case(
    files: list[UploadFile] = File(...),
    customer_type: str = Form(settings.CUSTOMER_TYPES[0]),
) -> Case:
    if customer_type not in settings.CUSTOMER_TYPES:
        raise HTTPException(422, "Unknown customer type")
    accepted = await validate_uploads(files)
    with tempfile.TemporaryDirectory() as tmp:
        paths = []
        for f in accepted:
            target = Path(tmp) / f.name
            target.write_bytes(f.data)
            paths.append(target)
        try:
            case = _new_case(store.new_id(), customer_type, paths)
        except (ValueError, UnicodeDecodeError) as e:
            raise HTTPException(422, "A document could not be read.") from e
    return store.put(case)


@app.get("/api/cases/{case_id}")
def get_case(case_id: CaseId) -> Case:
    return _case_or_404(case_id)


@app.patch("/api/cases/{case_id}/fields/{field_id}")
def update_field(case_id: CaseId, field_id: FieldId, body: FieldUpdate) -> Case:
    case = _case_or_404(case_id)
    if case.status == "approved":
        raise HTTPException(409, "Case is approved and locked")
    field = next((f for f in case.fields if f.id == field_id), None)
    if field is None:
        raise HTTPException(404, "Field not found")

    if body.value is not None:
        try:
            value = validate_field(SPECS.get(field_id, {}), body.value)
        except InvalidValue as e:
            raise HTTPException(422, {"message": str(e), "field": field_id}) from e
        if value != field.value:
            case.audit.append(AuditEntry(actor=ACTOR, action="edited", field=field_id, old=field.value, new=value))
            field.value = value
            field.status = Status.EDITED if value else Status.MISSING
    elif body.checked and field.status == Status.FLAGGED:
        case.audit.append(AuditEntry(actor=ACTOR, action="checked", field=field_id, new=field.value))
        field.status = Status.CHECKED
    return case


@app.post("/api/cases/{case_id}/approve")
def approve(case_id: CaseId) -> Case:
    case = _case_or_404(case_id)
    if case.status == "approved":
        raise HTTPException(409, "Case is already approved")
    open_fields = case.unresolved()
    if open_fields:
        raise HTTPException(409, {"message": "Resolve all open fields first", "fields": [f.id for f in open_fields]})
    for f in case.fields:
        f.status = Status.APPROVED
    case.status = "approved"
    case.audit.append(AuditEntry(actor=ACTOR, action="approved"))
    return case


def _approved_or_409(case_id: str) -> Case:
    case = _case_or_404(case_id)
    if case.status != "approved":
        raise HTTPException(409, "Approve the case before exporting")
    return case


@app.get("/api/cases/{case_id}/export")
def export(case_id: CaseId) -> dict:
    """Filled questionnaire as JSON. Export into the bank's template follows once we have it."""
    case = _approved_or_409(case_id)
    return {
        "case": case.id,
        "questionnaire": {f.id: f.value for f in case.fields},
        "sources": {f.id: (f.source.model_dump() if f.source else None) for f in case.fields},
        "audit": [a.model_dump(mode="json") for a in case.audit],
    }


@app.get("/api/cases/{case_id}/export.csv")
def export_csv(case_id: CaseId) -> Response:
    """Questionnaire as CSV for Excel, with formula-like values neutralised."""
    case = _approved_or_409(case_id)
    out = io.StringIO()
    writer = csv.writer(out, delimiter=";")
    writer.writerow(["field", "label", "value", "source document", "page", "line"])
    for f in case.fields:
        src = f.source
        writer.writerow([f.id, f.label, spreadsheet_safe(f.value),
                         src.document if src else "", src.page if src else "", src.line if src else ""])
    return Response(
        content="\ufeff" + out.getvalue(),
        media_type="text/csv; charset=utf-8",
        headers={"Content-Disposition": f'attachment; filename="{case.id}.csv"'},
    )
