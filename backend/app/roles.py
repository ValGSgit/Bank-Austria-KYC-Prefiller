"""Who may do what.

reviewer   uploads documents, corrects and confirms values
approver   approves cases
auditor    only looks, including at the audit log

Everybody signed in with at least one role can read cases. Reviewers and approvers can export
approved ones. A person can have several roles; without any role there is no access.
"""

from __future__ import annotations

from dataclasses import dataclass

REVIEWER, APPROVER, AUDITOR = "reviewer", "approver", "auditor"
ALL = frozenset({REVIEWER, APPROVER, AUDITOR})


@dataclass(frozen=True)
class Person:
    name: str  # as shown in the audit log
    roles: frozenset[str]

    def has(self, *roles: str) -> bool:
        return bool(self.roles & set(roles))
