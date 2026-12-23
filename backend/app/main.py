"""REST API for the KYC pre-filling MVP.

Run: uvicorn app.main:app --reload  (from backend/)
Docs: http://localhost:8000/docs (demo mode only)
"""

from __future__ import annotations

import csv
import io
import logging
import tempfile
from pathlib import Path
from typing import Annotated

from fastapi import Depends, FastAPI, File, Form, HTTPException, Path as PathParam, Request, UploadFile
from fastapi.concurrency import run_in_threadpool
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import JSONResponse, Response
from pydantic import BaseModel, Field

from . import auth, settings
from .crypto import Tampered
from .export_docx import TEMPLATES, case_values, fill_template
from .export_pdf import fill_pdf, not_showable
from .inputs import InvalidValue, spreadsheet_safe, validate_field
from .limits import BodyLimit
from .models import AuditEntry, Case, FieldRecord, Status
from .pipeline import document_warnings, load_questionnaire, run_pipeline
from .pipeline.check import value_notes
from .pipeline.llm import LocalLLM
from .pipeline.read import DocumentUnreadable
from .store import open_store
from .uploads import UploadRejected, validate_uploads

log = logging.getLogger(__name__)
SAMPLES = Path(__file__).resolve().parent.parent / "samples"
QUESTIONNAIRE = settings.QUESTIONNAIRES[settings.CUSTOMER_TYPES[0]]
DEMO = settings.MODE == "demo"

CaseId = Annotated[str, PathParam(pattern=r"^KYC-\d{4,}$", max_length=20, description="Case id, e.g. KYC-0142")]
FieldId = Annotated[str, PathParam(pattern=r"^[a-z_]{1,40}$")]
User = Annotated[str, Depends(auth.current_user)]
OWN_PAGE = [Depends(auth.require_own_page)]

app = FastAPI(
    title="KYC Pre-fill API", version="0.4.0",
    docs_url="/docs" if DEMO else None, redoc_url=None, openapi_url="/openapi.json" if DEMO else None,
)
app.add_middleware(BodyLimit)
app.add_middleware(
    CORSMiddleware,
    allow_origins=settings.CORS_ORIGINS,
    allow_methods=["GET", "POST", "PATCH", "DELETE"],
    allow_headers=["Content-Type", "X-KYC"],
)
store = open_store()
llm = LocalLLM(settings.LLM_URL, settings.LLM_MODEL, store.answer, store.remember, settings.LLM_HOSTS) if settings.LLM_URL else None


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


@app.exception_handler(Tampered)
async def tampered(_: Request, exc: Tampered) -> JSONResponse:
    log.critical("Integrity check failed: %s", exc)
    return JSONResponse(status_code=500, content={"detail": "This record failed its integrity check and was not opened."})


# --- sign-in -------------------------------------------------------------------

class Login(BaseModel):
    user: str = Field(min_length=1, max_length=80)
    password: str = Field(min_length=1, max_length=200)


@app.get("/api/session")
def session(user: User) -> dict:
    return {"user": user, "mode": settings.MODE}


@app.post("/api/session", dependencies=OWN_PAGE)
def sign_in(body: Login, response: Response) -> dict:
    if settings.MODE == "demo":
        raise HTTPException(404, "Not found")
    user = body.user.strip()
    token = auth.sessions.sign_in(user, body.password, store.password_hash(user))
    if token is None:
        raise HTTPException(401, "Name or password is wrong")
    auth.set_cookie(response, token)
    return {"user": user, "mode": settings.MODE}


@app.delete("/api/session", dependencies=OWN_PAGE)
def sign_out(request: Request, response: Response) -> dict:
    auth.sessions.sign_out(request.cookies.get(auth.COOKIE, ""))
    response.delete_cookie(auth.COOKIE, path="/api", secure=True, httponly=True, samesite="strict")
    return {}


# --- cases ---------------------------------------------------------------------

def _new_case(customer_type: str, paths: list[Path], user: str) -> Case:
    questionnaire = settings.QUESTIONNAIRES[customer_type]
    result = run_pipeline(paths, load_questionnaire(questionnaire), llm=llm)
    docs, fields = result.documents, result.fields
    case = Case(customer_type=customer_type, questionnaire=questionnaire, documents=docs, fields=fields, warnings=document_warnings(docs))
    filled = sum(1 for f in fields if f.value)
    flagged = sum(1 for f in fields if f.status == Status.FLAGGED)
    if user:
        case.audit.append(AuditEntry(actor=user, action="uploaded", new=", ".join(d.name for d in docs)))
    case.audit.append(AuditEntry(actor="Service", action="extracted",
                                 new=f"pre-filled {filled} of {len(fields)} fields from {len(docs)} document{'' if len(docs) == 1 else 's'}; {flagged} to check"))
    return store.add(case, result.images)


def _seed() -> None:
    _new_case(settings.CUSTOMER_TYPES[0], sorted((SAMPLES / "kyc-0142").glob("*.txt")), "")


if DEMO:
    _seed()


class FieldUpdate(BaseModel):
    value: str | None = Field(default=None, max_length=1000)
    checked: bool | None = None


def _found(case: Case | None) -> Case:
    if case is None:
        raise HTTPException(404, "Case not found")
    return case


@app.get("/api/limits")
def limits(user: User) -> dict:
    """Upload limits, so the frontend can check files before sending them."""
    return {
        "max_files": settings.MAX_FILES,
        "max_file_bytes": settings.MAX_FILE_BYTES,
        "max_request_bytes": settings.MAX_REQUEST_BYTES,
        "max_pdf_pages": settings.MAX_PDF_PAGES,
        "accepted": [".pdf", ".jpg", ".jpeg", ".png", ".txt"],
        "customer_types": list(settings.CUSTOMER_TYPES),
        "forms": [kind for kind in ("docx", "pdf") if (TEMPLATES / f"{QUESTIONNAIRE}.{kind}").exists()],
    }


@app.get("/api/cases")
def list_cases(user: User) -> list[dict]:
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


@app.post("/api/cases", status_code=201, dependencies=OWN_PAGE)
async def create_case(
    user: User,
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
            return await run_in_threadpool(_new_case, customer_type, paths, user)
        except DocumentUnreadable as e:
            raise HTTPException(422, {"message": str(e), "file": e.name}) from e


@app.get("/api/cases/{case_id}")
def get_case(case_id: CaseId, user: User) -> Case:
    return _found(store.get(case_id))


@app.get("/api/cases/{case_id}/documents/{document}/pages/{page}")
def page_image(
    case_id: CaseId, user: User,
    document: Annotated[int, PathParam(ge=0, le=100)], page: Annotated[int, PathParam(ge=1, le=1000)],
) -> Response:
    """The page as the service saw it, straightened, for comparison with the values."""
    image = store.page_image(case_id, document, page)
    if image is None:
        raise HTTPException(404, "Page not found")
    return Response(image, media_type="image/jpeg")


def _valid_or_422(spec: dict, raw: str) -> str:
    try:
        return validate_field(spec, raw)
    except InvalidValue as e:
        raise HTTPException(422, {"message": str(e), "field": spec["id"]}) from e


def _set_value(field: FieldRecord, spec: dict, value: str) -> None:
    """Store a value typed by staff and keep its origin honest."""
    read = field.suggestion
    if read and value == read.value:  # typed back to what the document says
        field.source, field.confidence, field.method = read.source, read.confidence, read.method
    else:
        field.source, field.confidence, field.method = None, None, "staff" if value else None
    field.value = value
    notes = value_notes(spec, value)
    field.note = " ".join(notes) or None
    field.status = Status.MISSING if not value else Status.FLAGGED if notes else Status.EDITED


@app.patch("/api/cases/{case_id}/fields/{field_id}", dependencies=OWN_PAGE)
def update_field(case_id: CaseId, field_id: FieldId, body: FieldUpdate, user: User) -> Case:
    with store.edit(case_id) as found:
        case = _found(found)
        if case.status == "approved":
            raise HTTPException(409, "Case is approved and locked")
        field = next((f for f in case.fields if f.id == field_id), None)
        if field is None:
            raise HTTPException(404, "Field not found")
        spec = next(f for f in load_questionnaire(case.questionnaire) if f["id"] == field_id)

        if body.value is not None:
            value = _valid_or_422(spec, body.value)
            if value != field.value:
                case.audit.append(AuditEntry(actor=user, action="edited", field=field_id, old=field.value, new=value))
                _set_value(field, spec, value)
        elif body.checked and field.status == Status.FLAGGED:
            _valid_or_422(spec, field.value)  # a value in the wrong format has to be corrected, not confirmed
            case.audit.append(AuditEntry(actor=user, action="checked", field=field_id, new=field.value))
            field.status = Status.CHECKED
    return case


@app.post("/api/cases/{case_id}/approve", dependencies=OWN_PAGE)
def approve(case_id: CaseId, user: User) -> Case:
    with store.edit(case_id) as found:
        case = _found(found)
        if case.status == "approved":
            raise HTTPException(409, "Case is already approved")
        open_fields = case.unresolved()
        if open_fields:
            raise HTTPException(409, {"message": "Resolve all open fields first", "fields": [f.id for f in open_fields]})
        case.status = "approved"
        case.audit.append(AuditEntry(actor=user, action="approved"))
    return case


# --- export --------------------------------------------------------------------

def _export(case_id: str, user: str, kind: str) -> Case:
    """The approved case, with the export itself on record."""
    with store.edit(case_id) as found:
        case = _found(found)
        if case.status != "approved":
            raise HTTPException(409, "Approve the case before exporting")
        case.audit.append(AuditEntry(actor=user, action="exported", new=kind))
    return case


@app.get("/api/cases/{case_id}/export")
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


@app.get("/api/cases/{case_id}/export.csv")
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


@app.get("/api/cases/{case_id}/export.docx")
def export_docx(case_id: CaseId, user: User) -> Response:
    """Questionnaire as an editable Word document, filled from the template."""
    if not (TEMPLATES / f"{_found(store.get(case_id)).questionnaire}.docx").exists():
        raise HTTPException(404, "There is no Word form for this questionnaire")
    case = _export(case_id, user, "Word")
    return Response(
        content=fill_template(case.questionnaire, case_values(case)),
        media_type="application/vnd.openxmlformats-officedocument.wordprocessingml.document",
        headers={"Content-Disposition": f'attachment; filename="{case.id}.docx"'},
    )


@app.get("/api/cases/{case_id}/export.pdf")
def export_pdf(case_id: CaseId, user: User) -> Response:
    """Questionnaire as a PDF form whose fields stay editable."""
    case = _found(store.get(case_id))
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
