"""Layer 1 (read): turn uploaded files into numbered lines and document types.

The files themselves are opened in a separate, restricted process (app/reader).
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
from functools import cached_property
from pathlib import Path
from typing import Annotated

from pydantic import BaseModel, Field, ValidationError

from .. import settings

log = logging.getLogger(__name__)

DOC_TYPE_KEYWORDS = {
    "passport": ("reisepass", "passport", "personalausweis", "identity card", "passeport", "pasaporte", "passaporte", "passaporto", "paspoort",
                 "carte nationale d'identité", "documento nacional de identidad", "carta d'identità", "identiteitskaart"),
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
MAX_LINE = 500  # characters
BACKEND = Path(__file__).resolve().parents[2]
_slots = threading.BoundedSemaphore(2)  # documents of at most two cases are read at the same time


class DocumentUnreadable(Exception):
    def __init__(self, name: str, reason: str):
        super().__init__(f"{name}: {REASONS[reason]}")
        self.name, self.reason = name, reason


Box = tuple[float, float, float, float]  # left, top, right, bottom, as shares of the page


@dataclass(frozen=True)
class Word:
    text: str
    x0: float
    x1: float


@dataclass(frozen=True)
class Piece:
    """Words that stand together on a line, such as a label or a value."""

    words: tuple[Word, ...]
    confidence: float | None = None  # how sure OCR is; None when the text was stored in the file
    other: str = ""                  # what the other OCR engine read

    @property
    def text(self) -> str:
        return " ".join(w.text for w in self.words)


@dataclass(frozen=True)
class Line:
    document: str
    doc_type: str
    page: int
    number: int
    text: str
    box: Box | None = None
    pieces: tuple[Piece, ...] = ()
    visible: bool = True  # False: the file's stored text differs from what the page shows

    @cached_property
    def words(self) -> tuple[Word, ...]:
        return tuple(w for p in self.pieces for w in p.words)

    @property
    def scanned(self) -> bool:
        return any(p.confidence is not None for p in self.pieces)

    @property
    def other(self) -> str:
        """The whole line as the other OCR engine read it."""
        return " ".join(p.other for p in self.pieces)

    def _place_of(self, value: str) -> slice | None:
        wanted, texts = value.split(), [w.text for w in self.words]
        for i in range(len(texts) - len(wanted), -1, -1):  # from the right: the label comes first
            if wanted and texts[i:i + len(wanted)] == wanted:
                return slice(i, i + len(wanted))
        return None

    def pieces_of(self, value: str) -> tuple[Piece, ...]:
        """The pieces these words stand in; all of them if the words cannot be found."""
        place = self._place_of(value)
        if place is None:
            return self.pieces
        chosen = set(self.words[place])
        return tuple(p for p in self.pieces if chosen & set(p.words))

    def confidence_in(self, value: str) -> float | None:
        """How sure OCR is about these words. None if the text was stored in the file."""
        sure = [p.confidence for p in self.pieces_of(value) if p.confidence is not None]
        return min(sure) if sure else None

    def box_of(self, value: str) -> Box | None:
        """Where these words stand on the page. The whole line if they cannot be found."""
        if not self.box:
            return None
        x0, y0, x1, y1 = self.box
        if not self.visible:  # the page shows other words, which may be longer than the stored ones
            return x0, y0, min(1.0, max(x1, x0 + 0.6)), y1
        place = self._place_of(value)
        return (self.words[place][0].x0, y0, self.words[place][-1].x1, y1) if place else self.box


@dataclass
class ReadDocument:
    name: str
    lines: list[Line]
    images: list[bytes] = field(default_factory=list)

    @property
    def doc_type(self) -> str:
        return next((line.doc_type for line in self.lines if line.doc_type != "unknown"), "unknown")


# --- the reader process ------------------------------------------------------

Fraction = Annotated[float, Field(ge=-0.5, le=1.5)]


class _Piece(BaseModel):
    words: Annotated[list[tuple[str, Fraction, Fraction]], Field(min_length=1)]
    conf: Annotated[float, Field(ge=0, le=1)] | None
    other: str


class _Row(BaseModel):
    box: tuple[Fraction, Fraction, Fraction, Fraction]
    pieces: list[_Piece]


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
    except ValidationError:
        return None
    if not answer.offline:
        log.warning("The reader could not give up network access on this system. Block it from outside, for example with a container.")
    return answer.files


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
        for i, (path, result) in enumerate(zip(paths, results, strict=True)):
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


def has_code_lines(texts: list[str]) -> bool:
    """The machine-readable zone of passports and ID cards: long rows with many "<". Nothing else looks like that."""
    return any(is_code_line(t) for t in texts)


def is_code_line(text: str) -> bool:
    return len(text) >= 20 and text.count("<") >= 3


def _clean_line(raw: str) -> str:
    """NFC, no control or invisible formatting characters, single spaces."""
    text = unicodedata.normalize("NFC", raw)
    text = "".join(ch for ch in text if unicodedata.category(ch) not in ("Cc", "Cf"))
    return " ".join(text.split())[:MAX_LINE]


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


def _clean_piece(piece: _Piece) -> Piece | None:
    words = tuple(Word(text, x0, x1) for raw, x0, x1 in piece.words if (text := _clean_line(raw)))
    return Piece(words, piece.conf, _clean_line(piece.other)) if words else None


def _to_lines(name: str, pages: list[_Page]) -> list[Line]:
    budget, doc_type = settings.MAX_TEXT_CHARS, "unknown"
    lines: list[Line] = []
    for p, page in enumerate(pages, start=1):
        rows = [(row.box, tuple(piece for raw in row.pieces if (piece := _clean_piece(raw)))) for row in page.rows]
        texts = [" ".join(piece.text for piece in pieces)[:MAX_LINE] for _, pieces in rows]
        doc_type = _type_of_page(name, p, texts) or doc_type
        for n, ((box, pieces), text) in enumerate(zip(rows, texts, strict=True), start=1):
            budget -= len(text)
            if budget < 0:
                return lines  # far larger than any KYC document
            if text:
                visible = page.seen is None or _is_visible(text, page.seen)
                lines.append(Line(name, doc_type, p, n, text, box, pieces, visible))
    return lines


def _type_of_page(name: str, page: int, texts: list[str]) -> str | None:
    """One file can hold several documents. A later page changes the type only with a title of its own."""
    if has_code_lines(texts):
        return "passport"
    found = classify(name, "\n".join(texts)) if page == 1 else classify("", "\n".join(texts[:3]))
    return None if found == "unknown" else found


def _read_text(path: Path) -> list[Line]:
    text = path.read_text(encoding="utf-8", errors="strict")
    doc_type = classify(path.name, text)
    lines = [Line(path.name, doc_type, 1, n, _clean_line(t)) for n, t in enumerate(text[: settings.MAX_TEXT_CHARS].splitlines(), 1)]
    return [line for line in lines if line.text]


def read_documents(paths: list[Path]) -> list[ReadDocument]:
    binary = [p for p in paths if p.suffix.lower() != ".txt"]
    opened = dict(zip(binary, _open_files(binary), strict=True)) if binary else {}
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
