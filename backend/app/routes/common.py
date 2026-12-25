"""What the routes have in common: the shape of ids in the address, the signed-in user, a case or 404."""

from __future__ import annotations

from typing import Annotated

from fastapi import Depends, HTTPException
from fastapi import Path as PathParam

from .. import auth
from ..models import Case
from ..roles import APPROVER, REVIEWER

CaseId = Annotated[str, PathParam(pattern=r"^KYC-\d{4,}$", max_length=20, description="Case id, e.g. KYC-0142")]
FieldId = Annotated[str, PathParam(pattern=r"^[a-z_]{1,40}$")]
User = Annotated[str, Depends(auth.current_user)]
SIGNED_IN = [Depends(auth.current_user)]
MAY_EDIT = Depends(auth.needs(REVIEWER))
MAY_APPROVE = Depends(auth.needs(APPROVER))
MAY_EXPORT = Depends(auth.needs(REVIEWER, APPROVER))
OWN_PAGE = [Depends(auth.require_own_page)]


def found(case: Case | None) -> Case:
    if case is None:
        raise HTTPException(404, "Case not found")
    return case
