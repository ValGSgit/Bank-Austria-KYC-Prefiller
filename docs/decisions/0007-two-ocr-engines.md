# 0007: Two OCR engines read every line

Date: 23 Dec 2026, revised the same day · Status: accepted · Replaces the OCR part of 0004

## Context

The German Tesseract model drops accents it does not know (Zoë, Kovač) and is confident about it. Meanwhile a much better free model has come out than the one compared in decision 0004.

The first version let Tesseract find the lines and PP-OCRv6 read them again. On this project's own made-up documents that looked excellent. Then it was tried on pictures made by others ([public data](../public-data.md)): only 6% of the values in photographed ID documents were right, because Tesseract did not find most lines on patterned backgrounds.

## Compared

Reading alone: 24 made-up documents, straightened, share of printed words read exactly, two CPU cores.

| Option | Scan | Photo | Seconds per page | Cost and licence |
| --- | --- | --- | --- | --- |
| Tesseract, German model | 96.9% | 97.1% | 0.4 | Free, Apache-2.0 |
| RapidOCR 3.10 with PP-OCRv6 (complete) | 99.7% | 99.7% | 4.1 | Free, Apache-2.0; needs OpenCV |

Finding and reading: photographed ID documents of the public set "DocXPand-25k", its part for tuning, share of the right values. The first two rows are from 35 documents, the last from 98.

| Option | Right |
| --- | --- |
| Tesseract finds the lines, PP-OCRv6 reads them again | 6% |
| PP-OCRv6 finds and reads, Tesseract reads again, before the rules were adapted | 35% |
| The same with the present rules | 81% |

Cloud services were not tested: customer documents would have to leave the bank, and each page costs money.

## Decision

- PP-OCRv6 finds the lines and reads them. Both networks run with ONNX Runtime, in our own code (`app/reader/text_model.py`). That avoids OpenCV; SciPy is needed instead.
- Tesseract reads every line again. Where the two differ, the line counts as uncertain, so a person looks at the value.
- The network knows many scripts, so it is limited to Latin letters. Otherwise it sometimes returns a Greek letter that looks like a Latin one.

## Consequences

- Two model files, 31 MB, are needed: `python -m scripts.get_ocr_model`, checked by hash. On a server without internet they are copied by hand.
- A page takes several seconds instead of about one.
- Results are in the README.
- Handwriting is not supported.
