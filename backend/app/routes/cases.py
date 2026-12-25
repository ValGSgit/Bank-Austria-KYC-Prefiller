"""Cases: upload, list, review and approve."""

from __future__ import annotations

import logging
import tempfile
from pathlib import Path
from typing import Annotated

from fastapi import APIRouter, File, Form, HTTPException, Response, UploadFile
from fastapi import Path as PathParam
from fastapi.concurrency import run_in_threadpool
from pydantic import BaseModel, Field

from .. import retention, review, settings
from ..export_docx import TEMPLATES
from ..inputs import InvalidValue
from ..models import Case, Status
from ..pipeline import load_questionnaire
from ..pipeline.read import DocumentUnreadable
from ..state import llm, scanner, store
from ..uploads import AcceptedFile, UploadRejected, validate_uploads
from .common import MAY_APPROVE, MAY_EDIT, OWN_PAGE, SIGNED_IN, CaseId, FieldId, User, found

log = logging.getLogger("kyc.scan")
router = APIRouter(prefix="/api")


class FieldUpdate(BaseModel):
    value: str | None = Field(default=None, max_length=1000)
    checked: bool | None = None


@router.get("/limits", dependencies=SIGNED_IN)
def limits() -> dict:
    """Upload limits, so the frontend can check files before sending them."""
    return {
        "max_files": settings.MAX_FILES,
        "max_file_bytes": settings.MAX_FILE_BYTES,
        "max_request_bytes": settings.MAX_REQUEST_BYTES,
        "max_pdf_pages": settings.MAX_PDF_PAGES,
        "accepted": [".pdf", ".jpg", ".jpeg", ".png", ".txt"],
        "customer_types": list(settings.CUSTOMER_TYPES),
        "forms": [kind for kind in ("docx", "pdf") if (TEMPLATES / f"{settings.QUESTIONNAIRE}.{kind}").exists()],
    }


@router.get("/cases", dependencies=SIGNED_IN)
def list_cases() -> list[dict]:
    return [
        {
            "id": c.id,
            "customer_type": c.customer_type,
            "documents": len(c.documents),
            "status": c.status,
            "flagged": sum(f.status == Status.FLAGGED for f in c.fields),
            "missing": sum(f.status == Status.MISSING for f in c.fields),
            "delete_on": retention.delete_on(c),
        }
        for c in store.all()
    ]


def _stop_viruses(files: list[AcceptedFile], user: str) -> None:
    if scanner is None:
        return
    for f in files:
        if threat := scanner.threat(f.data):
            log.warning("Virus scanner stopped an upload by %s: %s", user, threat)
            raise UploadRejected(f.name, "was stopped by the virus scanner. Do not open it; tell your IT security.")


def _open_case(customer_type: str, paths: list[Path], user: str) -> Case:
    case, images = review.prefill(customer_type, paths, user, llm)
    return store.add(case, images)


@router.post("/cases", status_code=201, dependencies=[*OWN_PAGE, MAY_EDIT])
async def create_case(
    user: User,
    files: Annotated[list[UploadFile], File()],
    customer_type: Annotated[str, Form()] = settings.CUSTOMER_TYPES[0],
) -> Case:
    if customer_type not in settings.CUSTOMER_TYPES:
        raise HTTPException(422, "Unknown customer type")
    accepted = await validate_uploads(files)
    await run_in_threadpool(_stop_viruses, accepted, user)
    with tempfile.TemporaryDirectory() as tmp:
        paths = []
        for f in accepted:
            target = Path(tmp) / f.name
            target.write_bytes(f.data)
            paths.append(target)
        try:
            return await run_in_threadpool(_open_case, customer_type, paths, user)
        except DocumentUnreadable as e:
            raise HTTPException(422, {"message": str(e), "file": e.name}) from e


@router.get("/cases/{case_id}", dependencies=SIGNED_IN)
def get_case(case_id: CaseId) -> Case:
    return found(store.get(case_id))


@router.get("/cases/{case_id}/documents/{document}/pages/{page}", dependencies=SIGNED_IN)
def page_image(
    case_id: CaseId,
    document: Annotated[int, PathParam(ge=0, le=100)], page: Annotated[int, PathParam(ge=1, le=1000)],
) -> Response:
    """The page as the service saw it, straightened, for comparison with the values."""
    image = store.page_image(case_id, document, page)
    if image is None:
        raise HTTPException(404, "Page not found")
    return Response(image, media_type="image/jpeg")


@router.patch("/cases/{case_id}/fields/{field_id}", dependencies=[*OWN_PAGE, MAY_EDIT])
def update_field(case_id: CaseId, field_id: FieldId, body: FieldUpdate, user: User) -> Case:
    with store.edit(case_id) as entry:
        case = found(entry)
        if case.status == "approved":
            raise HTTPException(409, "Case is approved and locked")
        field = next((f for f in case.fields if f.id == field_id), None)
        if field is None:
            raise HTTPException(404, "Field not found")
        spec = next(f for f in load_questionnaire(case.questionnaire) if f["id"] == field_id)
        try:
            if body.value is not None:
                review.change_value(case, field, spec, body.value, user)
            elif body.checked:
                review.confirm_value(case, field, spec, user)
        except InvalidValue as e:
            raise HTTPException(422, {"message": str(e), "field": field_id}) from e
    return case


@router.post("/cases/{case_id}/approve", dependencies=[*OWN_PAGE, MAY_APPROVE])
def approve(case_id: CaseId, user: User) -> Case:
    with store.edit(case_id) as entry:
        case = found(entry)
        if case.status == "approved":
            raise HTTPException(409, "Case is already approved")
        if open_fields := case.unresolved():
            raise HTTPException(409, {"message": "Resolve all open fields first", "fields": [f.id for f in open_fields]})
        try:
            review.approve(case, user)
        except review.SecondPersonNeeded as e:
            raise HTTPException(409, str(e)) from e
    return case
