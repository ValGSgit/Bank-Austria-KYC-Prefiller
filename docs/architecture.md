# Architecture

Staff upload documents and approve the result; the extraction service does everything in between. Every value carries its source, so a reviewer can check it in one glance and the bank can audit it later.

## Pipeline

| Step | Who | Module | Output |
| --- | --- | --- | --- |
| 1 Upload | Staff | `POST /api/cases` | Files for one case |
| 2 Read | Service | `pipeline/read.py` | Numbered lines per page, document type |
| 3 Extract | Service | `pipeline/extract.py` | Candidates: field, value, confidence, source line, method |
| 4 Check and map | Service | `pipeline/check.py` | One `FieldRecord` per questionnaire field, with status and note |
| 5 Review and edit | Staff | `ReviewView.vue`, `PATCH /fields/{id}` | Edited or checked fields, audit entries |
| 6 Approve and export | Staff | `POST /approve`, `GET /export` | Locked case, filled questionnaire, full audit log |

Staff corrections are the measure of accuracy: each one becomes a golden test case.

## The field record

```json
{
  "id": "address",
  "label": "Residential address",
  "value": "Praterstraße 21/4, 1020 Wien",
  "confidence": 0.91,
  "method": "rule",
  "source": {"document": "meldezettel.txt", "doc_type": "meldezettel", "page": 1, "line": 4, "text": "Adresse: Praterstraße 21/4, 1020 Wien"},
  "status": "flagged",
  "note": "The Payslip shows Taborstraße 8, 1020 Wien. The Meldezettel has priority, so its value was used."
}
```

Statuses: `auto`, `flagged`, `missing`, `edited`, `checked`, `approved`. Approval is refused while any field is `flagged` or `missing`.

## Checks in step 4

- **Source priority** per field comes from the questionnaire config (the Meldezettel wins for the address).
- **Conflicts:** documents that disagree after normalisation flag the field and name both values.
- **Confidence** below 0.85 flags the field.
- **Expiry:** an ID valid-until date in the past flags the field.
- **Missing:** a field with no candidate is `missing`; fields with no document source (source of funds, PEP status) are always filled by staff.

## API

| Endpoint | Purpose |
| --- | --- |
| `GET /api/cases` | Case list with flagged and missing counts |
| `POST /api/cases` | Upload documents, run the pipeline, create a case |
| `GET /api/cases/{id}` | Case with documents, fields and audit log |
| `PATCH /api/cases/{id}/fields/{field}` | `{"value": ...}` edits, `{"checked": true}` confirms a flagged value |
| `POST /api/cases/{id}/approve` | Locks the case; 409 while fields are unresolved |
| `GET /api/cases/{id}/export` | Filled questionnaire, sources and audit log (JSON; the bank's template later) |

## Roadmap items deliberately left out of the MVP

- OCR for scanned images (depends on the OCR the bank allows)
- LLM extraction (interface ready: `LLMExtractor`)
- Export into the bank's questionnaire template
- Writing back into the workflow tool
- Persistent storage and sign-in
- Reporting on the audit log (links to the KYC reporting use case)
