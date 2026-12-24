"""What all requests share: the encrypted store and, if one is configured, the language model."""

from __future__ import annotations

from . import settings
from .pipeline.llm import LocalLLM
from .store import open_store

store = open_store()
llm = LocalLLM(settings.LLM_URL, settings.LLM_MODEL, store.answer, store.remember, settings.LLM_HOSTS) if settings.LLM_URL else None
