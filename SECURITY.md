# Security

This prototype is built to handle KYC documents, so it treats every upload and every typed value as untrusted. This page lists what is checked, where, and what is still missing before any real customer data could be used.

## Reporting a problem

Open a GitHub issue **without** sensitive details and ask for a contact, or email the maintainer through the address on the GitHub profile. Never attach real customer documents.

## Data

- Only synthetic data lives in this repository. `.gitignore` blocks `uploads/` and `real-data/`.
- Uploaded files are written to a temporary folder for reading and deleted as soon as the pipeline finishes. Cases are kept in memory only.
- API responses carry `Cache-Control: no-store`, so customer data is not cached by browsers or proxies.

## Uploads

Implemented in `backend/app/uploads.py`, mirrored for instant feedback in `frontend/src/validation.js`. The API check is the one that counts.

| Check | Rule | Answer |
| --- | --- | --- |
| Count | At most `KYC_MAX_FILES` (10) per case, at least one | 422 |
| Request size | Counted while the request arrives, before the framework stores it (`app/limits.py`): 30 MiB for an upload, 64 KiB for anything else | 413 |
| File size | At most `KYC_MAX_FILE_BYTES` (10 MiB) per document, checked once the request is in | 413 |
| Empty | Files with no content are refused | 422 |
| Type | Decided by the file's signature (first bytes), never by the browser's content type | 415 |
| Extension | Must agree with the signature (a PDF must end in `.pdf`) | 415 |
| Accepted | PDF; UTF-8 plain text (samples). PNG and JPEG are recognised but refused until an approved OCR exists | 415 |
| PDF integrity | Must open; encrypted PDFs and PDFs over `KYC_MAX_PDF_PAGES` (30) pages are refused, and so are PDFs without any text (scans) | 422 |
| File name | Base name only (no folders), Unicode NFC, control and direction-override characters removed, unsafe characters replaced, at most 80 characters, duplicates renamed | — |
| Text volume | At most `KYC_MAX_TEXT_CHARS` read per document, 500 characters per line, control characters removed | — |
| Customer type | Must be one of the configured types | 422 |

## Typed values

Implemented in `backend/app/inputs.py`; formats are set per field in `backend/app/config/*.json`.

- Every value is normalised before it is stored or logged: Unicode NFC; control characters and invisible formatting characters (zero-width, bidirectional overrides) removed; whitespace collapsed.
- Length: per-field `max_length`, a global cap of `KYC_MAX_FIELD_CHARS`, and a 1000-character limit on the raw value.
- Formats: `date` (DD.MM.YYYY and a real date), `id_document` (6 to 12 capital letters or digits), `yes_no`, `name` (letters, spaces, apostrophes, hyphens, dots), `text`.
- Values read from documents go through the same checks. One in the wrong format is flagged and must be corrected; it cannot be confirmed as is.
- A date of birth must be in the past. An expired ID date is flagged, whether it was read or typed.
- A rejected value never replaces the stored one; the answer is 422 with a message the screen shows next to the field.
- Path parameters are pattern-checked (`KYC-` plus four digits; field ids in lower case), so ids cannot carry paths or other syntax.

## Output

- The frontend renders values as text only. There is no `v-html` or `innerHTML` anywhere; reviews must keep it that way.
- The CSV export prefixes values that start with `=`, `+`, `-`, `@`, tab or carriage return with `'`, so Excel or LibreOffice cannot run them as formulas.
- The Word export fills placeholders in one pass, so a typed `{{placeholder}}` stays plain text.
- Fonts are bundled. The page makes no request to any other server, so no visitor data reaches a font provider.
- API responses carry `X-Content-Type-Options: nosniff`, `X-Frame-Options: DENY`, `Referrer-Policy: no-referrer`, a restrictive `Permissions-Policy` and `Content-Security-Policy: default-src 'none'`.
- The frontend page sets its own Content-Security-Policy (scripts from the same origin only, no plugins, no foreign form targets).
- CORS allows only the configured origins and only `GET`, `POST` and `PATCH`.

## Not done yet (required before real data)

- Sign-in and roles; today every action is logged as "Sample User".
- Persistent, encrypted storage with retention rules; today cases live in memory.
- Malware scanning of uploads with the bank's scanner.
- Rate limiting per user.
- Running inside the bank's network with TLS, behind its gateway.
- A review of the LLM layer's data flow once a service is approved.
