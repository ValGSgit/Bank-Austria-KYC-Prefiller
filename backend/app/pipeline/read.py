"""Layer 1 (read): turn an uploaded file into numbered lines and a document type.

PDFs with a text layer are read with PyMuPDF. Plain-text files stand in for
OCR output in the synthetic samples. Scanned images need an OCR step, which
is a roadmap item until the bank confirms which OCR it allows.
"""

from __future__ import annotations

import unicodedata
from dataclasses import dataclass
from pathlib import Path

from .. import settings

DOC_TYPE_KEYWORDS = {
    "passport": ("reisepass", "passport", "personalausweis", "identity card"),
    "meldezettel": ("meldebestätigung", "meldezettel", "meldebestaetigung"),
    "payslip": ("gehaltsabrechnung", "lohnzettel", "payslip", "lohnabrechnung"),
}


@dataclass(frozen=True)
class Line:
    document: str
    doc_type: str
    page: int
    number: int
    text: str


def _rows(words: list[tuple]) -> list[str]:
    """Rebuild the printed rows of a page from its words and their positions.

    A PDF stores a form's labels and values as separate pieces, often one column
    after the other. Reading by position puts "Name:" and its value back on one line.
    """
    rows: list[tuple[float, list[tuple]]] = []
    for w in sorted(words, key=lambda w: (w[1] + w[3]) / 2):
        middle, height = (w[1] + w[3]) / 2, w[3] - w[1]
        if rows and middle - rows[-1][0] < height * 0.4:
            rows[-1][1].append(w)
        else:
            rows.append((middle, [w]))
    return [" ".join(w[4] for w in sorted(row, key=lambda w: w[0])) for _, row in rows]


def _pages(path: Path) -> list[str]:
    if path.suffix.lower() == ".pdf":
        import pymupdf as fitz

        with fitz.open(path) as pdf:
            return ["\n".join(_rows(page.get_text("words"))) for page in pdf]
    if path.suffix.lower() in (".txt", ".md"):
        return [path.read_text(encoding="utf-8", errors="strict")]
    raise ValueError(f"Unsupported file type for {path.name}: OCR for images is not enabled yet")


def classify(name: str, text: str) -> str:
    """Document type from the first keyword in the text; the file name only if there is none.

    The first keyword wins because it is the title: a Meldezettel can mention a
    Reisepass further down, and a file name can be wrong.
    """
    for haystack in (text[:400].lower(), name.lower()):
        hits = [(haystack.find(w), t) for t, words in DOC_TYPE_KEYWORDS.items() for w in words if w in haystack]
        if hits:
            return min(hits)[1]
    return "unknown"


def _clean_line(raw: str) -> str:
    """NFC, no control or invisible formatting characters, single spaces."""
    text = unicodedata.normalize("NFC", raw)
    text = "".join(ch for ch in text if unicodedata.category(ch) not in ("Cc", "Cf"))
    return " ".join(text.split())


def read_document(path: Path) -> list[Line]:
    pages = _pages(path)
    budget = settings.MAX_TEXT_CHARS
    doc_type = classify(path.name, pages[0] if pages else "")
    lines: list[Line] = []
    for p, page_text in enumerate(pages, start=1):
        for n, raw in enumerate(page_text.splitlines(), start=1):
            text = _clean_line(raw)[:500]
            if not text:
                continue
            budget -= len(text)
            if budget < 0:
                return lines  # stop reading; the document is far larger than any KYC form
            lines.append(Line(path.name, doc_type, p, n, text))
    return lines
