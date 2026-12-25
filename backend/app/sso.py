"""Single sign-on with OpenID Connect: authorization code flow with PKCE.

Works with any standard server, such as Microsoft Entra ID or Keycloak. The bank's server
checks the person; this module only checks the signed answer:

- State, nonce and code verifier are random, used once, valid for ten minutes and tied to the browser.
- The ID token must be signed by the issuer with a public-key method from a fixed list, and be
  meant for this application. Its content comes over a direct, encrypted connection.
- Roles come from the token. Somebody without one of our roles gets no session.
"""

from __future__ import annotations

import base64
import hashlib
import logging
import secrets
import threading
import time
from collections import OrderedDict
from dataclasses import dataclass
from typing import Any
from urllib.parse import urlencode, urlsplit

import httpx
import jwt

from .roles import Person

log = logging.getLogger("kyc.access")

ALGORITHMS = ["RS256", "RS384", "RS512", "PS256", "PS384", "PS512", "ES256", "ES384"]  # never "none", never a shared secret
WAIT, MAX_WAITING, CLOCK_SKEW, RELOAD_AFTER = 600, 10_000, 60, 60
MAX_NAME = 120


class SignInFailed(Exception):
    """`problem` is what the sign-in page may show: "failed" or "role"."""

    def __init__(self, reason: str, problem: str = "failed"):
        super().__init__(reason)
        self.problem = problem


@dataclass(frozen=True)
class _Attempt:
    nonce: str
    verifier: str
    target: str
    started: float


def _checked(url: str) -> str:
    parts = urlsplit(url)
    if parts.scheme != "https" and parts.hostname not in ("127.0.0.1", "localhost", "::1"):
        raise ValueError(f"Single sign-on needs https: {url}")
    return url


class SingleSignOn:
    def __init__(self, issuer: str, client_id: str, client_secret: str, public_url: str, role_claim: str, roles: dict[str, str]) -> None:
        self.issuer, self._client_id, self._secret = _checked(issuer), client_id, client_secret
        self._home, self._callback = _checked(public_url), f"{public_url}/api/session/sso/callback"
        self._role_claim, self._roles = role_claim, roles
        self._http = httpx.Client(timeout=10, follow_redirects=False, trust_env=False)
        self._lock = threading.Lock()
        self._waiting: OrderedDict[str, _Attempt] = OrderedDict()
        self._server: dict[str, Any] = {}
        self._keys: dict[str, jwt.PyJWK] = {}
        self._keys_loaded = 0.0

    # --- the bank's server -----------------------------------------------------

    def _get(self, url: str) -> dict[str, Any]:
        response = self._http.get(_checked(url))
        response.raise_for_status()
        return response.json()

    def _find_server(self) -> dict[str, Any]:
        if not self._server:
            found = self._get(f"{self.issuer}/.well-known/openid-configuration")
            if str(found.get("issuer", "")).rstrip("/") != self.issuer:
                raise SignInFailed("The sign-in server names another issuer")
            self._server = found
        return self._server

    def _key(self, key_id: str | None) -> jwt.PyJWK:
        """The issuer changes its keys now and then, so an unknown one is looked up again, at most once a minute."""
        if key_id not in self._keys and time.time() - self._keys_loaded > RELOAD_AFTER:
            self._keys_loaded = time.time()
            listed = self._get(self._find_server()["jwks_uri"]).get("keys", [])
            self._keys = {k["kid"]: jwt.PyJWK(k) for k in listed if k.get("kid") and k.get("use", "sig") == "sig" and k.get("kty") in ("RSA", "EC")}
        if key_id is None or key_id not in self._keys:
            raise SignInFailed("The token is signed with an unknown key")
        return self._keys[key_id]

    # --- the flow ----------------------------------------------------------------

    def start(self, target: str) -> tuple[str, str]:
        """The address to send the browser to, and the state to keep in its cookie."""
        state, attempt = secrets.token_urlsafe(32), _Attempt(secrets.token_urlsafe(32), secrets.token_urlsafe(64), target, time.time())
        challenge = base64.urlsafe_b64encode(hashlib.sha256(attempt.verifier.encode()).digest()).rstrip(b"=").decode()
        try:
            address = self._find_server()["authorization_endpoint"]
        except (httpx.HTTPError, ValueError, KeyError) as e:
            raise SignInFailed(f"The sign-in server cannot be reached: {type(e).__name__}") from e
        with self._lock:
            self._waiting[state] = attempt
            while len(self._waiting) > MAX_WAITING:
                self._waiting.popitem(last=False)
        return f"{_checked(address)}?" + urlencode({
            "response_type": "code", "client_id": self._client_id, "redirect_uri": self._callback, "scope": "openid profile",
            "state": state, "nonce": attempt.nonce, "code_challenge": challenge, "code_challenge_method": "S256",
        }), state

    def finish(self, state: str, state_in_browser: str, code: str, issuer: str | None) -> tuple[Person, str]:
        """The person and the page they wanted. Raises SignInFailed."""
        if not state or not secrets.compare_digest(state.encode(), state_in_browser.encode()):
            raise SignInFailed("The answer does not belong to this browser")
        with self._lock:
            attempt = self._waiting.pop(state, None)
        if attempt is None or time.time() - attempt.started > WAIT:
            raise SignInFailed("The attempt is unknown or too old")
        if issuer is not None and issuer.rstrip("/") != self.issuer:
            raise SignInFailed("The answer names another issuer")
        try:
            return self._person(self._claims(code, attempt)), attempt.target
        except (httpx.HTTPError, jwt.PyJWTError, ValueError, KeyError) as e:
            raise SignInFailed(f"The token was not accepted: {type(e).__name__}") from e

    def _claims(self, code: str, attempt: _Attempt) -> dict[str, Any]:
        answer = self._http.post(_checked(self._find_server()["token_endpoint"]), auth=(self._client_id, self._secret), data={
            "grant_type": "authorization_code", "code": code, "redirect_uri": self._callback, "code_verifier": attempt.verifier})
        answer.raise_for_status()
        token = answer.json()["id_token"]
        claims = jwt.decode(token, self._key(jwt.get_unverified_header(token).get("kid")), algorithms=ALGORITHMS, audience=self._client_id,
                            issuer=self._find_server()["issuer"], leeway=CLOCK_SKEW, options={"require": ["exp", "iat", "aud", "iss", "sub"]})
        if not secrets.compare_digest(str(claims.get("nonce", "")).encode(), attempt.nonce.encode()):
            raise SignInFailed("The token belongs to another attempt")
        if claims.get("azp", self._client_id) != self._client_id:
            raise SignInFailed("The token was issued for another application")
        return claims

    def _person(self, claims: dict[str, Any]) -> Person:
        named = claims.get(self._role_claim) or []
        theirs = {named} if isinstance(named, str) else {str(r) for r in named}
        account = str(claims.get("preferred_username") or claims["sub"])
        name = f"{claims['name']} ({account})" if claims.get("name") else account
        name = "".join(ch for ch in name if ch.isprintable())[:MAX_NAME]
        roles = frozenset(ours for ours, bank in self._roles.items() if bank in theirs)
        if not roles:
            raise SignInFailed(f"{name} has no role in this application", "role")
        log.info("%s signed in as %s", name, ", ".join(sorted(roles)))
        return Person(name, roles)

    def sign_out_address(self) -> str | None:
        """Where the browser ends the session at the bank's server as well."""
        address = self._server.get("end_session_endpoint")
        return address and f"{_checked(address)}?" + urlencode({"client_id": self._client_id, "post_logout_redirect_uri": f"{self._home}/sign-in"})
