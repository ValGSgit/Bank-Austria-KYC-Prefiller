"""What all requests share: the encrypted store, and the bank's services that are configured."""

from __future__ import annotations

from . import settings
from .pipeline.llm import LocalLLM
from .scan import Scanner
from .sso import SingleSignOn
from .store import open_store

store = open_store()
llm = LocalLLM(settings.LLM_URL, settings.LLM_MODEL, store.answer, store.remember, settings.LLM_HOSTS) if settings.LLM_URL else None
scanner = Scanner(settings.SCANNER) if settings.SCANNER else None
sso = SingleSignOn(settings.SSO_ISSUER, settings.SSO_CLIENT_ID, settings.SSO_CLIENT_SECRET, settings.PUBLIC_URL,
                   settings.SSO_ROLE_CLAIM, settings.SSO_ROLES) if settings.SSO_ISSUER else None
