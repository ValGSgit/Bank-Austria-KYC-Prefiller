"""In-memory case store for the MVP. Swap for PostgreSQL once the schema settles."""

from __future__ import annotations

from .models import Case


class CaseStore:
    def __init__(self) -> None:
        self._cases: dict[str, Case] = {}
        self._next = 143

    def new_id(self) -> str:
        cid = f"KYC-{self._next:04d}"
        self._next += 1
        return cid

    def put(self, case: Case) -> Case:
        self._cases[case.id] = case
        return case

    def get(self, case_id: str) -> Case | None:
        return self._cases.get(case_id)

    def all(self) -> list[Case]:
        return sorted(self._cases.values(), key=lambda c: c.id, reverse=True)
