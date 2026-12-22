"""Sign-in for the pilot. Demo mode has no sign-in and holds sample data only.

- Passwords are stored as Argon2id hashes inside the encrypted database.
- A session is a random token in an HttpOnly, Secure, SameSite=Strict cookie. The
  server keeps only its hash, and forgets it on sign-out, when idle, or on restart.
- Five wrong passwords lock that name for 15 minutes. Unknown names behave the
  same way, so nobody can find out who has an account.
- Requests that change something need the X-KYC header, which other websites
  cannot send (protection against cross-site request forgery).

For production the bank's own single sign-on should replace this module; the
rest of the application only uses `current_user`.
"""

from __future__ import annotations

import hashlib
import secrets
import threading
import time
from collections import OrderedDict

from argon2 import PasswordHasher
from argon2.exceptions import InvalidHashError, VerificationError
from fastapi import HTTPException, Request, Response

from . import settings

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
        self._open: dict[str, tuple[str, float, float]] = {}  # token hash -> user, started, last used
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
            self._failures[user] = recent + [now]  # counted first, so parallel guesses cannot slip through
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
        token = secrets.token_urlsafe(32)
        with self._lock:
            self._failures.pop(user, None)
            self._open = {k: s for k, s in self._open.items() if now - s[2] < settings.SESSION_IDLE}
            self._open[self._key(token)] = (user, now, now)
        return token

    def user(self, token: str) -> str | None:
        now, key = time.time(), self._key(token)
        with self._lock:
            session = self._open.get(key)
            if session is None:
                return None
            user, started, used = session
            if now - used > settings.SESSION_IDLE or now - started > settings.SESSION_MAX:
                del self._open[key]
                return None
            self._open[key] = (user, started, now)
            return user

    def sign_out(self, token: str) -> None:
        with self._lock:
            self._open.pop(self._key(token), None)


sessions = Sessions()


def require_own_page(request: Request) -> None:
    """Dependency for requests that change something."""
    if request.headers.get("X-KYC") != "1":
        raise HTTPException(403, "Request refused")


def current_user(request: Request) -> str:
    if settings.MODE == "demo":
        return "Sample User"
    user = sessions.user(request.cookies.get(COOKIE, ""))
    if user is None:
        raise HTTPException(401, "Please sign in")
    return user


def set_cookie(response: Response, token: str) -> None:
    response.set_cookie(COOKIE, token, max_age=settings.SESSION_MAX, httponly=True, secure=True, samesite="strict", path="/api")
