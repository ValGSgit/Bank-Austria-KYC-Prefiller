"""REST API for the KYC pre-filling MVP.

Run: uvicorn app.main:app --reload  (from backend/)
Docs: http://localhost:8000/docs
"""

from __future__ import annotations

import shutil
import tempfile
from pathlib import Path

from fastapi import FastAPI, File, Form, HTTPException, UploadFile
from fastapi.middleware.cors import CORSMiddleware
from pydantic import BaseModel

from .models import AuditEntry, Case, Status
from .pipeline import run_pipeline
from .store import CaseStore

SAMPLES = Path(__file__).resolve().parent.parent / "samples"
ACTOR = "Sample User"  # replaced by the bank's sign-in later

app = FastAPI(title="KYC Pre-fill API", version="0.1.0")
app.add_middleware(
    CORSMiddleware,
    allow_origins=["http://localhost:5173"],
    allow_methods=["*"],
    allow_headers=["*"],
)
store = CaseStore()


def _seed() -> None:
    folder = SAMPLES / "kyc-0142"
    paths = sorted(folder.glob("*.txt"))
    docs, fields = run_pipeline(paths)
    case = Case(id="KYC-0142", customer_type="New private customer", documents=docs, fields=fields)
    case.audit.append(AuditEntry(actor="service", action="extracted", new=f"{len(fields)} fields"))
    store.put(case)


_seed()


class FieldUpdate(BaseModel):
    value: str | None = None
    checked: bool | None = None


def _case_or_404(case_id: str) -> Case:
    case = store.get(case_id)
    if case is None:
        raise HTTPException(404, f"Case {case_id} not found")
    return case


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
async def create_case(files: list[UploadFile] = File(...), customer_type: str = Form("New private customer")) -> Case:
    with tempfile.TemporaryDirectory() as tmp:
        paths = []
        for f in files:
            target = Path(tmp) / Path(f.filename or "upload").name
            with target.open("wb") as out:
                shutil.copyfileobj(f.file, out)
            paths.append(target)
        try:
            docs, fields = run_pipeline(paths)
        except ValueError as e:
            raise HTTPException(422, str(e)) from e
    case = Case(id=store.new_id(), customer_type=customer_type, documents=docs, fields=fields)
    case.audit.append(AuditEntry(actor="service", action="extracted", new=f"{len(fields)} fields"))
    return store.put(case)


@app.get("/api/cases/{case_id}")
def get_case(case_id: str) -> Case:
    return _case_or_404(case_id)


@app.patch("/api/cases/{case_id}/fields/{field_id}")
def update_field(case_id: str, field_id: str, body: FieldUpdate) -> Case:
    case = _case_or_404(case_id)
    if case.status == "approved":
        raise HTTPException(409, "Case is approved and locked")
    field = next((f for f in case.fields if f.id == field_id), None)
    if field is None:
        raise HTTPException(404, f"Field {field_id} not found")

    if body.value is not None and body.value != field.value:
        case.audit.append(AuditEntry(actor=ACTOR, action="edited", field=field_id, old=field.value, new=body.value))
        field.value = body.value
        field.status = Status.EDITED if body.value.strip() else Status.MISSING
    elif body.checked and field.status == Status.FLAGGED:
        case.audit.append(AuditEntry(actor=ACTOR, action="checked", field=field_id, new=field.value))
        field.status = Status.CHECKED
    return case


@app.post("/api/cases/{case_id}/approve")
def approve(case_id: str) -> Case:
    case = _case_or_404(case_id)
    open_fields = case.unresolved()
    if open_fields:
        raise HTTPException(409, {"message": "Resolve all flagged and missing fields first", "fields": [f.id for f in open_fields]})
    for f in case.fields:
        f.status = Status.APPROVED
    case.status = "approved"
    case.audit.append(AuditEntry(actor=ACTOR, action="approved"))
    return case


@app.get("/api/cases/{case_id}/export")
def export(case_id: str) -> dict:
    """Filled questionnaire as JSON. A .docx export into the bank's template follows once we have it."""
    case = _case_or_404(case_id)
    if case.status != "approved":
        raise HTTPException(409, "Approve the case before exporting")
    return {
        "case": case.id,
        "questionnaire": {f.id: f.value for f in case.fields},
        "sources": {f.id: (f.source.model_dump() if f.source else None) for f in case.fields},
        "audit": [a.model_dump(mode="json") for a in case.audit],
    }
