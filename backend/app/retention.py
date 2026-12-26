"""Deletes cases when the bank's periods are over.

This tool holds a working copy. The record the law wants kept for years (Austria: FM-GwG section 21) is the
one in the bank's own system, so a case can leave here soon after it was exported there.

- Exported: KYC_KEEP_EXPORTED_DAYS after the last export.
- Never exported: KYC_KEEP_OPEN_DAYS after the last change.
- Stored answers of a language model contain text from documents and go after the longer of the two periods.

What remains is an encrypted note with the case number, time and reason, without anything about the customer.
"""

from __future__ import annotations

import logging
from datetime import UTC, datetime, timedelta

from . import settings
from .models import Case
from .store import CaseStore

log = logging.getLogger("kyc.retention")


def delete_on(case: Case) -> datetime | None:
    """When the case will be deleted, or None if no period is set."""
    if not case.audit:
        return None
    days = settings.KEEP_EXPORTED_DAYS if case.exported else settings.KEEP_OPEN_DAYS
    return case.audit[-1].at + timedelta(days=days) if days > 0 else None


def apply(store: CaseStore, now: datetime | None = None) -> list[str]:
    """Delete everything that is due. Returns the case numbers."""
    now, deleted = now or datetime.now(UTC), []
    for case in store.all():
        due = delete_on(case)
        if due and due <= now and store.delete(case.id, "exported" if case.exported else "never exported", lambda c: (delete_on(c) or now) <= now):
            deleted.append(case.id)
    if min(settings.KEEP_EXPORTED_DAYS, settings.KEEP_OPEN_DAYS) > 0:
        store.forget_answers(now - timedelta(days=max(settings.KEEP_EXPORTED_DAYS, settings.KEEP_OPEN_DAYS)))
    if deleted:
        log.info("Deleted because their period is over: %s", ", ".join(deleted))
    return deleted
