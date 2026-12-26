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

`pipeline/read.py` starts `app/reader` as a separate process, or asks the reader's container in production. It opens the files and returns rows of text with their position.

- **PDFs.** A PDF stores a form's labels and values as separate pieces, often one column after the other. The printed rows are rebuilt from character positions (PDFium). Each page is also read from its picture, to notice hidden or different text.
- **Photos.** The four sides of the page are found, the page is laid flat and the light evened. The page is only cut out if its text lies inside the four sides; otherwise it was a bright part of a document, such as a portrait. Ordinary scans pass unchanged.
- **Scans and photos.** The page is straightened and turned upright if needed. PP-OCRv6 finds the lines and reads them, Tesseract reads each one again. Where the two differ, the line is uncertain and its values are flagged ([decision 0007](decisions/0007-two-ocr-engines.md)).
- **Machine-readable zone.** `mrz.py` reads the two or three coded lines of passports and ID cards. Their check digits prove that the number and dates were read correctly. A proven value is then looked up in the printed text (`printed.py`), which also works when no label is recognised. A value that is only in the coded lines goes to a person.

## Finding values

Three kinds of rules, the most certain first. Each fills only what the one before did not find in that document.

1. **Label and value on one line** (`extract.py`): "Geburtsdatum: 14.03.1991".
2. **Boxes** (`layout.py`): the value stands beside or below its label, as on the official Meldezettel and in passports. Labels that look similar but mean something else are listed too, such as the name before the first marriage. An address put together from several boxes of a scan always goes to a person.
3. **Sentences** (`prose.py`): letters from employers. Everything read this way goes to a person.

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
- **Names from other countries** always go to a person, because the reading engines do not know every accent.
- **Expiry:** an ID valid-until date in the past flags the field, also when staff type it.
- **Format:** a value read in the wrong format is flagged and has to be corrected.
- **Spelling of names:** documents that spell a name differently, or print SS where ß may be meant, flag it.
- **Same customer:** different names across documents ask staff to check that the documents belong together.
- **Missing:** a field with no candidate is `missing`; fields with no document source (source of funds, PEP status) are always filled by staff.

## Code

`main.py` only puts the application together. `routes/` checks who asks and what was sent, `review.py` holds the rules of a review without anything about HTTP, `pipeline/` turns files into fields, and `reader/` is a program of its own. `sso.py`, `scan.py` and `anchors.py` connect the bank's sign-in server, virus scanner and log system; `retention.py` deletes what is due and `upkeep.py` runs it every six hours. How the parts are deployed: [operations.md](operations.md).

## API

Endpoints, errors and the case format: [api.md](api.md). Upload and input rules: [../SECURITY.md](../SECURITY.md).

## Consistency

The same documents give the same values: rules and OCR have no randomness, and a language model's first answer is stored and reused. The golden test runs one customer as text, as PDFs and as worn scans, and all three must give identical results.

## Storage

One SQLite file, every record encrypted (`crypto.py`, `store.py`). The interface is small on purpose, so PostgreSQL can replace it if several servers are needed.

## Not in the MVP

- The bank's own questionnaire form (`scripts/import_form.py` prepares one; today a placeholder form is filled)
- Writing back into the workflow tool
- Reporting on the audit log (links to the KYC reporting use case)
