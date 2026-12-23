# 0007: Two OCR engines read every line

Date: 23 Dec 2026 · Status: accepted · Replaces the OCR part of 0004

## Context

The German Tesseract model drops accents it does not know (Zoë, Kovač) and is confident about it. Extra passes with other language files found some of them. Tests with realistic layouts and phone photos showed that this was not enough. Meanwhile a much better free model has come out than the one compared in decision 0004.

## Compared

24 made-up documents in real layouts, once as a worn scan and once as a phone photo, straightened first. Share of printed words read exactly, 23 Dec 2026, two CPU cores:

| Option | Scan | Photo | Words with ä, ö, ü, ß, č, ë | Seconds per page | Cost and licence |
| --- | --- | --- | --- | --- | --- |
| Tesseract, small German model (used so far) | 96.9% | 97.1% | 94% | 0.4 | Free, Apache-2.0 |
| Tesseract, standard German model | 96.5% | 96.9% | 93% | 0.7 | Free, Apache-2.0 |
| Tesseract, "best" German model | 96.9% | 97.0% | 94% | 0.6 | Free, Apache-2.0 |
| RapidOCR 3.10 with PP-OCRv6 (complete) | 99.7% | 99.7% | 100% | 4.1 | Free, Apache-2.0; needs OpenCV |
| **Tesseract finds the lines, PP-OCRv6 reads them again** | | | | 0.7 more | Free, Apache-2.0 and MIT |

Cloud services were not tested: customer documents would have to leave the bank, and each page costs money.

## Decision

- Tesseract finds the lines and reads them. The recognition model of PP-OCRv6 reads every piece again, through ONNX Runtime, in 40 lines of our own code. That avoids OpenCV and most of the time.
- The second reading is used. Where the two engines differ, the line counts as uncertain, so a person looks at the value.
- The extra Tesseract language passes are gone.

## Consequences

- One 21 MB model file is needed: `python -m scripts.get_ocr_model`, checked by hash. On a server without internet it is copied by hand.
- Results by document type and scan quality are in the README.
- Handwriting is not supported.
