"""Signing in and out: with the bank's single sign-on or, in a pilot without it, with a password."""

from __future__ import annotations

import logging
import re
from typing import Annotated

from fastapi import APIRouter, Depends, HTTPException, Query, Request, Response
from fastapi.responses import RedirectResponse
from pydantic import BaseModel, Field

from .. import auth, settings
from ..roles import Person
from ..sso import WAIT, SignInFailed
from ..state import sso, store
from .common import OWN_PAGE

log = logging.getLogger("kyc.access")
router = APIRouter(prefix="/api/session")
STATE_COOKIE, STATE_PATH = "kyc_sign_in", "/api/session/sso"
Text = Annotated[str, Query(max_length=4096)]


class Login(BaseModel):
    user: str = Field(min_length=1, max_length=80)
    password: str = Field(min_length=1, max_length=200)


def _about(person: Person) -> dict:
    return {"user": person.name, "roles": sorted(person.roles), "mode": settings.MODE}


@router.get("")
def session(person: Annotated[Person, Depends(auth.current_person)]) -> dict:
    return _about(person)


@router.get("/method")
def method() -> dict:
    """What the sign-in page has to offer. Open to everybody."""
    return {"sso": sso is not None}


@router.post("", dependencies=OWN_PAGE)
def sign_in(body: Login, response: Response) -> dict:
    if settings.MODE == "demo" or sso:
        raise HTTPException(404, "Not found")
    user = body.user.strip()
    token = auth.sessions.sign_in(user, body.password, store.password_hash(user))
    if token is None:
        raise HTTPException(401, "Name or password is wrong")
    auth.set_cookie(response, token)
    return _about(auth.sessions.person(token) or Person(user, frozenset()))


@router.delete("", dependencies=OWN_PAGE)
def sign_out(request: Request, response: Response) -> dict:
    auth.sessions.sign_out(request.cookies.get(auth.COOKIE, ""))
    response.delete_cookie(auth.COOKIE, path="/api", secure=True, httponly=True, samesite="strict")
    return {"continue_at": sso.sign_out_address() if sso else None}


@router.get("/sso")
def sso_start(target: Annotated[str, Query(max_length=200)] = "/") -> Response:
    """Sends the browser to the bank's sign-in page."""
    if sso is None:
        raise HTTPException(404, "Not found")
    try:
        address, state = sso.start(target if re.fullmatch(r"/(cases/KYC-\d{4,12})?", target) else "/")
    except SignInFailed as e:
        return _refused(e)
    response = RedirectResponse(address, 303)
    # Lax, not Strict: the browser comes back from another website and has to bring this cookie along.
    response.set_cookie(STATE_COOKIE, state, max_age=WAIT, httponly=True, secure=True, samesite="lax", path=STATE_PATH)
    return response


@router.get("/sso/callback")
def sso_finish(request: Request, state: Text = "", code: Text = "", iss: Text | None = None) -> Response:
    if sso is None:
        raise HTTPException(404, "Not found")
    try:
        person, target = sso.finish(state, request.cookies.get(STATE_COOKIE, ""), code, iss)
    except SignInFailed as e:
        return _refused(e)
    response = RedirectResponse(target, 303)
    auth.set_cookie(response, auth.sessions.open(person))
    response.delete_cookie(STATE_COOKIE, path=STATE_PATH, secure=True, httponly=True, samesite="lax")
    return response


def _refused(problem: SignInFailed) -> Response:
    log.warning("Sign-in refused: %s", problem)
    return RedirectResponse(f"/sign-in?problem={problem.problem}", 303)
