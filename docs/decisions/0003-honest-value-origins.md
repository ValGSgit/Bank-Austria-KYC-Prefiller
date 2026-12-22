# 0003: A typed value never claims a document source

Date: 22 Dec 2026 · Status: accepted

## Context

When staff corrected a field, the record kept the source line and confidence of the old value. The export then said a typed value came from the Meldezettel with 91% confidence. For an audit that is worse than no source at all.

## Decision

- `source`, `confidence` and `method` always describe the current value. A value typed by staff has method `staff` and no source.
- `suggestion` keeps what the service read and never changes. Typing that value back restores its source.
- Approval locks the case but leaves each field's status, so the record shows whether it was filled, confirmed or edited.

## Consequences

- Exports can be trusted line by line, and the accuracy KPI is a direct comparison of `value` and `suggestion`.
