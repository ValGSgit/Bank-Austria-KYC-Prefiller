"""Layer 1 (read): turn uploaded files into numbered lines and document types.

The files themselves are opened in a separate, restricted process (app/reader.py).
This module starts it, checks what comes back and classifies the documents.
"""

from __future__ import annotations

import difflib
import logging
import os
import re
import shutil
import signal
import subprocess
import sys
import tempfile
import threading
import unicodedata
from dataclasses import dataclass, field
from pathlib import Path
from typing import Annotated

from pydantic import BaseModel, Field, ValidationError

from .. import settings

log = logging.getLogger(__name__)

DOC_TYPE_KEYWORDS = {
    "passport": ("reisepass", "passport", "personalausweis", "identity card", "p<aut"),
    "meldezettel": ("meldebestätigung", "meldezettel", "meldebestaetigung", "zentralen melderegister",
                    "anmeldung der unterkunft", "nachname (in blockschrift)"),
    "payslip": ("gehaltsabrechnung", "lohnzettel", "payslip", "lohnabrechnung", "bezugsabrechnung", "gehaltszettel", "entgeltabrechnung",
                "arbeitsbestätigung", "beschäftigungsbestätigung", "dienstbestätigung", "einkommensbestätigung", "dienstzettel"),
}

REASONS = {
    "locked": "is password-protected. Ask for an unprotected copy.",
    "damaged": "could not be opened. It may be damaged.",
    "empty": "has no pages.",
    "pages": f"has too many pages; the limit is {settings.MAX_PDF_PAGES}.",
    "large": "is too large an image. Scan it at 300 dpi.",
    "small": "is too small to read reliably. Scan it at 200 dpi or more.",
    "timeout": "took too long to read.",
    "crashed": "could not be read.",
    "no_text": "has no readable text. Scan it again, straight and in focus.",
}

MAX_RESULT, MAX_IMAGE = 32 * 1024 * 1024, 8 * 1024 * 1024  # bytes accepted from the reader: all text, one page image
BACKEND = Path(__file__).resolve().parents[2]
_slots = threading.BoundedSemaphore(2)  # documents of at most two cases are read at the same time


class DocumentUnreadable(Exception):
    def __init__(self, name: str, reason: str):
        super().__init__(f"{name}: {REASONS[reason]}")
        self.name, self.reason = name, reason


@dataclass(frozen=True)
class Line:
    document: str
    doc_type: str
    page: int
    number: int
    text: str
    box: tuple[float, float, float, float] | None = None  # position on the page, as fractions
    confidence: float | None = None  # how sure OCR is; None when the text was stored in the file
    words: tuple[tuple[str, float, float], ...] = ()  # each word with its left and right edge
    others: tuple[str, ...] = ()     # what the other OCR engine read
    visible: bool = True             # False: the file's stored text differs from what the page shows

    def box_of(self, value: str) -> tuple[float, float, float, float] | None:
        """Where these words stand on the line. The whole line if they cannot be found."""
        if self.box and not self.visible:  # the page shows other words, which may be longer than the stored ones
            x0, y0, x1, y1 = self.box
            return (x0, y0, min(1.0, max(x1, x0 + 0.6)), y1)
        wanted = value.split()
        texts = [_clean_line(w[0]) for w in self.words]
        for i in range(len(texts) - len(wanted), -1, -1):  # from the right: the label comes first
            if self.box and wanted and texts[i:i + len(wanted)] == wanted:
                return (self.words[i][1], self.box[1], self.words[i + len(wanted) - 1][2], self.box[3])
        return self.box

    @property
    def scanned(self) -> bool:
        return self.confidence is not None


@dataclass
class ReadDocument:
    name: str
    lines: list[Line]
    images: list[bytes] = field(default_factory=list)

    @property
    def doc_type(self) -> str:
        return next((l.doc_type for l in self.lines if l.doc_type != "unknown"), "unknown")


# --- the reader process ------------------------------------------------------

Fraction = Annotated[float, Field(ge=-0.5, le=1.5)]


class _Row(BaseModel):
    text: str
    box: tuple[Fraction, Fraction, Fraction, Fraction]
    conf: Annotated[float, Field(ge=0, le=1)] | None
    others: list[str] = []
    words: list[tuple[str, Fraction, Fraction]] = []


class _Page(BaseModel):
    rows: list[_Row]
    seen: list[str] | None


class _Result(BaseModel):
    pages: list[_Page] = []
    error: str | None = None


class _Answer(BaseModel):
    offline: bool
    files: list[_Result]


def _run_reader(folder: Path) -> list[_Result] | None:
    """None if the process crashed. Its environment holds nothing but the search path."""
    command = [sys.executable, "-m", "app.reader", str(folder), settings.OCR_LANGUAGE,
               str(settings.MAX_PDF_PAGES), str(settings.READ_TIMEOUT)]
    env = {k: os.environ[k] for k in ("PATH", "TESSDATA_PREFIX", "SYSTEMROOT", "LD_LIBRARY_PATH") if k in os.environ}
    result = folder / "result.json"  # a file, not a pipe: its size is limited in the reader and checked here
    with _slots, result.open("wb") as output:
        process = subprocess.Popen(command, cwd=BACKEND, env={**env, "OMP_THREAD_LIMIT": "1"}, stdin=subprocess.DEVNULL,
                                   stdout=output, stderr=subprocess.DEVNULL, start_new_session=True)
        try:
            process.communicate(timeout=settings.READ_TIMEOUT)
        except subprocess.TimeoutExpired:
            if hasattr(os, "killpg"):
                os.killpg(process.pid, signal.SIGKILL)  # Tesseract as well
            process.kill()
            process.communicate()
            raise
    if process.returncode != 0 or result.stat().st_size > MAX_RESULT:
        return None
    try:
        answer = _Answer.model_validate_json(result.read_bytes())
        if not answer.offline:
            log.warning("The reader could not give up network access on this system. Block it from outside, for example with a container.")
        return answer.files
    except ValidationError:
        return None


def _open_files(paths: list[Path]) -> list[tuple[list[_Page], list[bytes]]]:
    with tempfile.TemporaryDirectory() as tmp:
        folder = Path(tmp)
        (folder / "in").mkdir()
        (folder / "out").mkdir()
        for i, path in enumerate(paths):
            shutil.copyfile(path, folder / "in" / f"{i:03d}{path.suffix.lower()}")
        try:
            results = _run_reader(folder)
        except subprocess.TimeoutExpired as e:
            raise DocumentUnreadable("The upload", "timeout") from e
        if results is None or len(results) != len(paths):
            if len(paths) == 1:
                raise DocumentUnreadable(paths[0].name, "crashed")
            return [_open_files([p])[0] for p in paths]  # one by one, to name the file at fault
        opened = []
        for i, (path, result) in enumerate(zip(paths, results)):
            if result.error:
                raise DocumentUnreadable(path.name, result.error if result.error in REASONS else "crashed")
            files = [folder / "out" / f"{i}-{p}.jpg" for p in range(1, len(result.pages) + 1)]
            if any(f.is_symlink() or f.stat().st_size > MAX_IMAGE for f in files):
                raise DocumentUnreadable(path.name, "crashed")
            images = [f.read_bytes() for f in files]
            if not all(image.startswith(b"\xff\xd8\xff") for image in images):
                raise DocumentUnreadable(path.name, "crashed")
            opened.append((result.pages, images))
        return opened


# --- lines and types ---------------------------------------------------------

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
    return " ".join(text.split())[:500]


def _letters(text: str) -> str:
    plain = unicodedata.normalize("NFD", text.casefold())
    return "".join(ch for ch in plain if ch.isalnum())


def _is_visible(text: str, seen: list[str]) -> bool:
    """Is this stored text also what a person sees on the page?

    A PDF can carry text that is hidden or differs from the picture. Every number
    must appear exactly; words may differ slightly, because OCR is not perfect.
    """
    if not set(re.findall(r"\d+", text)) <= set(re.findall(r"\d+", " ".join(seen))):
        return False
    wanted = _letters(text)
    return not wanted or any(
        wanted in _letters(s) or difflib.SequenceMatcher(None, wanted, _letters(s), autojunk=False).ratio() > 0.75 for s in seen
    )


def _to_lines(name: str, pages: list[_Page]) -> list[Line]:
    budget, doc_type, lines = settings.MAX_TEXT_CHARS, "unknown", []
    for p, page in enumerate(pages, start=1):
        texts = [_clean_line(r.text) for r in page.rows]
        # One file can hold several documents. A later page changes the type only with a title of its own.
        found = classify(name if p == 1 else "", "\n".join(texts if p == 1 else texts[:3]))
        doc_type = found if found != "unknown" else doc_type
        for n, (row, text) in enumerate(zip(page.rows, texts), start=1):
            budget -= len(text)
            if budget < 0:
                return lines  # far larger than any KYC document
            if text:
                visible = page.seen is None or _is_visible(text, page.seen)
                lines.append(Line(name, doc_type, p, n, text, row.box, row.conf, tuple(row.words),
                                  tuple(_clean_line(o) for o in row.others), visible))
    return lines


def _read_text(path: Path) -> list[Line]:
    text = path.read_text(encoding="utf-8", errors="strict")
    doc_type = classify(path.name, text)
    lines = [Line(path.name, doc_type, 1, n, _clean_line(t)) for n, t in enumerate(text[: settings.MAX_TEXT_CHARS].splitlines(), 1)]
    return [l for l in lines if l.text]


def read_documents(paths: list[Path]) -> list[ReadDocument]:
    binary = [p for p in paths if p.suffix.lower() != ".txt"]
    opened = dict(zip(binary, _open_files(binary))) if binary else {}
    documents = []
    for path in paths:
        if path in opened:
            pages, images = opened[path]
            doc = ReadDocument(path.name, _to_lines(path.name, pages), images)
        else:
            doc = ReadDocument(path.name, _read_text(path))
        if not doc.lines:
            raise DocumentUnreadable(path.name, "no_text")
        documents.append(doc)
    return documents
