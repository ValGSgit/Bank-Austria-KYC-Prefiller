# 0004: Open-source building blocks

Date: 22 Dec 2026 · Status: accepted; the choice of OCR was extended by [0007](0007-two-ocr-engines.md)

## Context

Scans, sign-in and storage were missing. The parts must be accurate, cheap to run without a GPU, usable inside a bank, and free of licences that would force the bank to publish its code.

## Decision

| Need | Chosen | Licence | Why |
| --- | --- | --- | --- |
| PDF reading | pypdfium2 (PDFium) | BSD-3 / Apache-2.0 | Replaces PyMuPDF, whose AGPL licence does not fit the MIT licence here or closed use at a bank |
| OCR | Tesseract 5 | Apache-2.0 | See the comparison below; runs offline on a plain CPU |
| Passport check | Own 100 lines after ICAO Doc 9303 | — | Small, and tested with the ICAO specimens |
| Images | Pillow, NumPy | MIT-CMU, BSD-3 | Straightening and turning pages |
| Encryption | cryptography | Apache-2.0 / BSD-3 | Standard algorithms, nothing home-made |
| Passwords | argon2-cffi | MIT | Argon2id |
| Storage | SQLite (part of Python) | Public domain | No server to run for a pilot |

Comparison on three German sample pages (16 lines), 22 Dec 2026:

| Engine | Lines exactly right, clean 300 dpi | Worn 200 dpi | Worn 150 dpi | Seconds per page |
| --- | --- | --- | --- | --- |
| Tesseract, German model | 15 of 16 | 15 of 16 | 15 of 16 | 0.3 to 0.7 |
| RapidOCR 1.2.3 with its bundled model | 9 of 16 | 0 of 16 | 0 of 16 | 0.8 to 2.4 |

The bundled RapidOCR model is made for Chinese and English and loses umlauts. Its Latin model could not be downloaded in the test environment, so it was **not** compared. It is worth trying if real documents, especially photos, turn out hard for Tesseract.

## Consequences

- Tesseract and its language files must be installed on the server.
- Every package is pinned by hash. New ones need a permissive licence.
