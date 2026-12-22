# 0002: Validate every upload and value at the API boundary

Date: 21 Dec 2026 · Status: accepted

## Context

KYC documents come from customers and values are typed by staff. Both are untrusted input. A file's name, extension and declared content type can all lie; text can hide characters that change how it reads (zero-width or bidirectional overrides); a value that starts with `=` can run as a formula when someone opens an export in Excel.

## Decision

- The API is the single place where input is accepted or refused. The frontend repeats the same checks only for faster feedback.
- File type is decided by the file's signature; the extension must agree; size is enforced while streaming.
- Every value is normalised (NFC, invisible and control characters removed, whitespace collapsed) and checked against a per-field format from the questionnaire config.
- Output is safe by construction: text-only rendering in Vue, formula prefixes in CSV, restrictive security headers.

## Consequences

- Rules for a new document type or field go into config and one validator, not into screens.
- Images are refused until an OCR is approved, which keeps the MVP honest about what it can read.
- Limits are configurable per environment without code changes.
