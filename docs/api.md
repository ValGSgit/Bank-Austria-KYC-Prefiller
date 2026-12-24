# API

Base path `/api`. JSON in and out unless stated. Interactive docs run at `http://localhost:8000/docs`.

Requests that change something need the header `X-KYC: 1`. In pilot mode every route except `POST` and `DELETE /session` answers 401 without a session.

Errors answer `{"detail": "message"}` or `{"detail": {"message": "...", ...}}`. Validation of request shape answers 422 with FastAPI's standard list.

| Method and path | Purpose | Success | Errors |
| --- | --- | --- | --- |
| `GET /session` | Who is signed in, and the mode | 200 | 401 |
| `POST /session` | Sign in (`{"user", "password"}`); sets the cookie | 200 | 401 · 429 locked · 404 in demo mode |
| `DELETE /session` | Sign out | 200 | — |
| `GET /limits` | Upload limits, customer types and available form files | 200 | — |
| `GET /cases` | Case list with flagged and missing counts | 200 | — |
| `POST /cases` | Create a case from documents (multipart: `files`, `customer_type`) | 201, the case | 413 too large · 415 wrong type · 422 empty, damaged, encrypted, unreadable, too many files or pages, unknown customer type |
| `GET /cases/{id}` | Case with documents, fields and audit log | 200 | 404 · 422 malformed id |
| `GET /cases/{id}/documents/{n}/pages/{p}` | Page image as the service read it (document from 0, page from 1) | 200 JPEG | 404 |
| `PATCH /cases/{id}/fields/{field}` | `{"value": "..."}` edits a value; `{"checked": true}` confirms a flagged one | 200, the case | 404 · 409 case approved · 422 value rejected (`detail.message`, `detail.field`) |
| `POST /cases/{id}/approve` | Lock the case | 200, the case | 409 open fields (`detail.fields`) or already approved |
| `GET /cases/{id}/export.docx` | Filled questionnaire as an editable Word file | 200 Word file | 409 not approved |
| `GET /cases/{id}/export.pdf` | Filled questionnaire as a PDF form with editable fields | 200 PDF | 404 no PDF template · 409 not approved, or a letter the form cannot show |
| `GET /cases/{id}/export` | Filled questionnaire, origin of every value and audit log | 200 JSON | 409 not approved |
| `GET /cases/{id}/export.csv` | Questionnaire as semicolon CSV for Excel, formulas neutralised | 200 `text/csv` | 409 not approved |

## Case

```json
{
  "id": "KYC-0142",
  "customer_type": "New private customer",
  "questionnaire": "private_customer_v1",
  "status": "in_review",
  "documents": [{"name": "meldezettel.txt", "doc_type": "meldezettel", "lines": [{"page": 1, "line": 4, "text": "Adresse: Praterstraße 21/4, 1020 Wien"}]}],
  "warnings": [],
  "fields": [{
    "id": "address", "label": "Residential address", "section": "Address",
    "value": "Praterstraße 21/4, 1020 Wien", "confidence": 0.91, "method": "rule",
    "source": {"document": "meldezettel.txt", "doc_type": "meldezettel", "page": 1, "line": 4, "text": "Adresse: Praterstraße 21/4, 1020 Wien"},
    "status": "flagged", "note": "The Payslip shows Taborstraße 8, 1020 Wien. ...",
    "suggestion": {"value": "Praterstraße 21/4, 1020 Wien", "confidence": 0.91, "method": "rule", "source": {"...": "as above"}},
    "placeholder": null, "format": "text", "max_length": 160
  }],
  "audit": [{"at": "2026-12-21T09:12:00Z", "actor": "Service", "action": "extracted", "field": null, "old": null, "new": "pre-filled 8 of 10 fields ..."}]
}
```

Field statuses: `auto`, `flagged`, `missing`, `edited`, `checked`. Approval is refused while any field is `flagged` or `missing`; afterwards the case is `approved` and each field keeps the status that shows how it was settled.

`source` and `confidence` belong to the current value. When staff type a different one, `method` becomes `staff` and both are `null`. `suggestion` keeps what the service read and never changes.
