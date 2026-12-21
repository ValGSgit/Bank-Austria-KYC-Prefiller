"""Layer 1 (read): turn an uploaded file into numbered lines and a document type.

PDFs with a text layer are read with PyMuPDF. Plain-text files stand in for
OCR output in the synthetic samples. Scanned images need an OCR step, which
is a roadmap item until the bank confirms which OCR it allows.
"""

from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path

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


def _pages(path: Path) -> list[str]:
    if path.suffix.lower() == ".pdf":
        import fitz  # PyMuPDF

        with fitz.open(path) as pdf:
            return [page.get_text("text") for page in pdf]
    if path.suffix.lower() in (".txt", ".md"):
        return [path.read_text(encoding="utf-8")]
    raise ValueError(f"Unsupported file type for {path.name}: OCR for images is not enabled yet")


def classify(name: str, text: str) -> str:
    """Rule-based document type from the first lines and the file name."""
    head = (name + "\n" + text[:400]).lower()
    for doc_type, words in DOC_TYPE_KEYWORDS.items():
        if any(w in head for w in words):
            return doc_type
    return "unknown"


def read_document(path: Path) -> list[Line]:
    pages = _pages(path)
    doc_type = classify(path.name, pages[0] if pages else "")
    lines: list[Line] = []
    for p, page_text in enumerate(pages, start=1):
        for n, raw in enumerate(page_text.splitlines(), start=1):
            text = raw.strip()
            if text:
                lines.append(Line(path.name, doc_type, p, n, text))
    return lines
