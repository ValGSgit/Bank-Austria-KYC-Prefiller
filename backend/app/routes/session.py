"""Signing in and out."""

from __future__ import annotations

from fastapi import APIRouter, HTTPException, Request, Response
from pydantic import BaseModel, Field

from .. import auth, settings
from ..state import store
from .common import OWN_PAGE, User

router = APIRouter(prefix="/api/session")


class Login(BaseModel):
    user: str = Field(min_length=1, max_length=80)
    password: str = Field(min_length=1, max_length=200)


@router.get("")
def session(user: User) -> dict:
    return {"user": user, "mode": settings.MODE}


@router.post("", dependencies=OWN_PAGE)
def sign_in(body: Login, response: Response) -> dict:
    if settings.MODE == "demo":
        raise HTTPException(404, "Not found")
    user = body.user.strip()
    token = auth.sessions.sign_in(user, body.password, store.password_hash(user))
    if token is None:
        raise HTTPException(401, "Name or password is wrong")
    auth.set_cookie(response, token)
    return {"user": user, "mode": settings.MODE}


@router.delete("", dependencies=OWN_PAGE)
def sign_out(request: Request, response: Response) -> dict:
    auth.sessions.sign_out(request.cookies.get(auth.COOKIE, ""))
    response.delete_cookie(auth.COOKIE, path="/api", secure=True, httponly=True, samesite="strict")
    return {}
