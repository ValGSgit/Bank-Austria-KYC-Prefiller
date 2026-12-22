# Architecture

Staff upload documents and approve the result; the extraction service does everything in between. Every value carries its source, so a reviewer can check it in one glance and the bank can audit it later.

## Pipeline

| Step | Who | Module | Output |
| --- | --- | --- | --- |
| 1 Upload | Staff | `POST /api/cases`, `uploads.py` | Validated files for one case |
| 2 Read | Service | `pipeline/read.py` | Numbered lines per page, document type |
| 3 Extract | Service | `pipeline/extract.py` | Candidates: field, value, confidence, source line, method |
| 4 Check and map | Service | `pipeline/check.py` | One `FieldRecord` per questionnaire field, with status and note |
| 5 Review and edit | Staff | `ReviewView.vue`, `PATCH /fields/{id}`, `inputs.py` | Validated edits or confirmed fields, audit entries |
| 6 Approve and export | Staff | `POST /approve`, `GET /export` | Locked case, filled questionnaire, full audit log |

Staff corrections are the measure of accuracy: each one becomes a golden test case.

## Reading documents

`pipeline/read.py` starts `reader.py` as a separate process, which opens the files and returns rows of text with their position.

- **PDFs.** A PDF stores a form's labels and values as separate pieces, often one column after the other. The printed rows are rebuilt from character positions (PDFium). Each page is also read from its picture, to notice hidden or different text.
- **Scans and photos.** The page is straightened, turned upright if needed and read by Tesseract with the German model. Each row is as sure as its weakest word.
- **Names** are read again with two groups of European languages, because the German model drops accents it does not know (ž, ç, ł). Different readings flag the name.
- **Machine-readable zone.** `mrz.py` reads the two or three coded lines of passports and ID cards. Their check digits prove that the number and dates were read correctly.

If a value is printed below its label, `extract.py` reads both lines together and points at the one with the value.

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

Statuses: `auto`, `flagged`, `missing`, `edited`, `checked`. Approval is refused while any field is `flagged` or `missing`. A value typed by staff has method `staff` and no source; `suggestion` keeps what the service read ([decision 0003](decisions/0003-honest-value-origins.md)).

## Checks in step 4

- **Source priority** per field comes from the questionnaire config (the Meldezettel wins for the address).
- **Conflicts:** documents that disagree after normalisation flag the field and name both values.
- **Confidence** below 0.85 flags the field.
- **Scans:** name, date of birth, ID number and expiry date must be confirmed by the check digits or a second document. Otherwise a person compares them with the image.
- **Expiry:** an ID valid-until date in the past flags the field, also when staff type it.
- **Format:** a value read in the wrong format is flagged and has to be corrected.
- **Same customer:** different names across documents ask staff to check that the documents belong together.
- **Missing:** a field with no candidate is `missing`; fields with no document source (source of funds, PEP status) are always filled by staff.

## API

Endpoints, errors and the case format: [api.md](api.md). Upload and input rules: [../SECURITY.md](../SECURITY.md).

## Consistency

The same documents give the same values: rules and OCR have no randomness, and a language model's first answer is stored and reused. The golden test runs one customer as text, as PDFs and as worn scans, and all three must give identical results.

## Storage

One SQLite file, every record encrypted (`crypto.py`, `store.py`). The interface is small on purpose, so PostgreSQL can replace it if several servers are needed.

## Not in the MVP

- The bank's own questionnaire form (the Word export is ready for it; today it fills a placeholder form)
- Writing back into the workflow tool
- Single sign-on, malware scanning, retention rules (see SECURITY.md)
- Reporting on the audit log (links to the KYC reporting use case)
