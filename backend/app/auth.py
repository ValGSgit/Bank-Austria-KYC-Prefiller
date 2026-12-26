"""Sign-in for the pilot. Demo mode has no sign-in and holds sample data only.

- Passwords are stored as Argon2id hashes inside the encrypted database.
- A session is a random token in an HttpOnly, Secure, SameSite=Strict cookie. The
  server keeps only its hash, and forgets it on sign-out, when idle, or on restart.
- Five wrong passwords lock that name for 15 minutes. Unknown names behave the
  same way, so nobody can find out who has an account.
- Requests that change something need the X-KYC header, which other websites
  cannot send (protection against cross-site request forgery).

With the bank's single sign-on (sso.py) the password part is off; sessions stay the same.
The rest of the application only uses `current_person` and `needs`.
"""

from __future__ import annotations

import hashlib
import secrets
import threading
import time
from collections import OrderedDict
from collections.abc import Callable
from typing import Annotated

from argon2 import PasswordHasher
from argon2.exceptions import InvalidHashError, VerificationError
from fastapi import Depends, HTTPException, Request, Response

from . import settings
from .roles import ALL, Person

COOKIE = "kyc_session"
MAX_FAILURES, LOCK_SECONDS = 5, 15 * 60
MIN_PASSWORD = 12

_hasher = PasswordHasher()
_unknown_user = _hasher.hash(secrets.token_hex(16))


def hash_password(password: str) -> str:
    if len(password) < MIN_PASSWORD:
        raise ValueError(f"Use at least {MIN_PASSWORD} characters.")
    return _hasher.hash(password)


class Sessions:
    def __init__(self) -> None:
        self._lock = threading.Lock()
        self._open: dict[str, tuple[Person, float, float]] = {}  # token hash -> person, started, last used
        self._failures: OrderedDict[str, list[float]] = OrderedDict()
        self._hashing = threading.BoundedSemaphore(2)  # Argon2 is costly on purpose; do not let it exhaust the server

    @staticmethod
    def _key(token: str) -> str:
        return hashlib.sha256(token.encode()).hexdigest()

    def sign_in(self, user: str, password: str, stored_hash: str | None) -> str | None:
        now = time.time()
        with self._lock:
            recent = [t for t in self._failures.get(user, []) if now - t < LOCK_SECONDS]
            if len(recent) >= MAX_FAILURES:
                raise HTTPException(429, "Too many attempts. Try again in 15 minutes.")
            self._failures[user] = [*recent, now]  # counted first, so parallel guesses cannot slip through
            self._failures.move_to_end(user)
            while len(self._failures) > 10_000:
                self._failures.popitem(last=False)
        try:
            with self._hashing:
                _hasher.verify(stored_hash or _unknown_user, password)
        except (VerificationError, InvalidHashError):
            return None
        if stored_hash is None:
            return None
        with self._lock:
            self._failures.pop(user, None)
        return self.open(Person(user, ALL))  # a pilot with a few people has no separate roles

    def open(self, person: Person) -> str:
        token, now = secrets.token_urlsafe(32), time.time()
        with self._lock:
            self._open = {k: s for k, s in self._open.items() if now - s[2] < settings.SESSION_IDLE}
            self._open[self._key(token)] = (person, now, now)
        return token

    def person(self, token: str) -> Person | None:
        now, key = time.time(), self._key(token)
        with self._lock:
            session = self._open.get(key)
            if session is None:
                return None
            person, started, used = session
            if now - used > settings.SESSION_IDLE or now - started > settings.SESSION_MAX:
                del self._open[key]
                return None
            self._open[key] = (person, started, now)
            return person

    def sign_out(self, token: str) -> None:
        with self._lock:
            self._open.pop(self._key(token), None)


sessions = Sessions()


def require_own_page(request: Request) -> None:
    """Dependency for requests that change something."""
    if request.headers.get("X-KYC") != "1":
        raise HTTPException(403, "Request refused")


def current_person(request: Request) -> Person:
    if settings.MODE == "demo":
        return Person("Sample User", ALL)
    person = sessions.person(request.cookies.get(COOKIE, ""))
    if person is None:
        raise HTTPException(401, "Please sign in")
    return person


def current_user(person: Annotated[Person, Depends(current_person)]) -> str:
    return person.name


def needs(*roles: str) -> Callable[[Person], None]:
    """Dependency: the signed-in person has at least one of these roles."""
    def check(person: Annotated[Person, Depends(current_person)]) -> None:
        if not person.has(*roles):
            raise HTTPException(403, "Your role does not allow this")
    return check


def set_cookie(response: Response, token: str) -> None:
    response.set_cookie(COOKIE, token, max_age=settings.SESSION_MAX, httponly=True, secure=True, samesite="strict", path="/api")
