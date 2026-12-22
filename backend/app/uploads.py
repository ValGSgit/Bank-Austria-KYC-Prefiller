"""Upload validation: nothing reaches the pipeline unless it passes every check here.

Rules
- At most MAX_FILES documents per case, each at most MAX_FILE_BYTES, never empty.
- The type is decided by the file's first bytes (its signature), never by the
  client's content type. The file extension must agree with the signature.
- Accepted: PDF, and UTF-8 plain text (used for the synthetic samples).
  PNG and JPEG are recognised but refused until an approved OCR is wired in.
- PDFs must open, must not be encrypted, and may have at most MAX_PDF_PAGES pages.
- File names are reduced to a safe base name; the client's path is never used.
"""

from __future__ import annotations

import re
import unicodedata
from dataclasses import dataclass
from pathlib import Path

from fastapi import UploadFile

from . import settings

CHUNK = 64 * 1024

SIGNATURES = {
    "pdf": (b"%PDF-",),
    "png": (b"\x89PNG\r\n\x1a\n",),
    "jpeg": (b"\xff\xd8\xff",),
}
EXTENSIONS = {"pdf": {".pdf"}, "text": {".txt"}, "png": {".png"}, "jpeg": {".jpg", ".jpeg"}}
NOT_YET = {"png", "jpeg"}


class UploadRejected(Exception):
    """A document failed validation. `status` is the HTTP status to answer with."""

    def __init__(self, filename: str, reason: str, status: int = 422):
        super().__init__(f"{filename}: {reason}")
        self.filename, self.reason, self.status = filename, reason, status


@dataclass(frozen=True)
class AcceptedFile:
    name: str
    kind: str
    data: bytes


def safe_filename(raw: str | None, index: int) -> str:
    """Base name only, NFC, letters/digits/space/._- kept, at most 80 characters."""
    name = Path((raw or "").replace("\\", "/")).name
    name = unicodedata.normalize("NFC", name)
    name = "".join(ch for ch in name if unicodedata.category(ch)[0] != "C")
    name = re.sub(r"[^\w.\- ]", "_", name).strip(" .")
    stem, ext = Path(name).stem[:72], Path(name).suffix.lower()[:8]
    return (stem or f"document-{index + 1}") + ext


def sniff(data: bytes) -> str:
    for kind, sigs in SIGNATURES.items():
        if any(data.startswith(s) for s in sigs):
            return kind
    if b"\x00" in data[:4096]:
        return "binary"
    try:
        data.decode("utf-8")
    except UnicodeDecodeError:
        return "binary"
    return "text"


async def read_capped(upload: UploadFile, name: str) -> bytes:
    """Read in chunks and stop as soon as the limit is passed, so a huge upload never sits in memory."""
    buf = bytearray()
    while chunk := await upload.read(CHUNK):
        buf += chunk
        if len(buf) > settings.MAX_FILE_BYTES:
            mb = settings.MAX_FILE_BYTES // (1024 * 1024)
            raise UploadRejected(name, f"is larger than {mb} MB.", 413)
    return bytes(buf)


def check_pdf(name: str, data: bytes) -> None:
    import pymupdf as fitz

    try:
        with fitz.open(stream=data, filetype="pdf") as pdf:
            if pdf.needs_pass or pdf.is_encrypted:
                raise UploadRejected(name, "is password-protected. Ask for an unprotected copy.")
            if pdf.page_count == 0:
                raise UploadRejected(name, "has no pages.")
            if pdf.page_count > settings.MAX_PDF_PAGES:
                raise UploadRejected(name, f"has {pdf.page_count} pages; the limit is {settings.MAX_PDF_PAGES}.")
            if not any(page.get_text("text").strip() for page in pdf):
                raise UploadRejected(name, "has no readable text, so it is probably a scan. Scans need OCR, which is not enabled yet.")
    except UploadRejected:
        raise
    except Exception as e:  # PyMuPDF raises several types for damaged files
        raise UploadRejected(name, "could not be opened as a PDF. It may be damaged.") from e


async def validate_uploads(files: list[UploadFile]) -> list[AcceptedFile]:
    if not files:
        raise UploadRejected("upload", "no documents were sent.")
    if len(files) > settings.MAX_FILES:
        raise UploadRejected("upload", f"{len(files)} documents sent; the limit is {settings.MAX_FILES}.")

    accepted: list[AcceptedFile] = []
    seen: set[str] = set()
    for i, upload in enumerate(files):
        name = safe_filename(upload.filename, i)
        data = await read_capped(upload, name)
        if not data.strip():
            raise UploadRejected(name, "is empty.")

        kind = sniff(data)
        if kind == "binary":
            raise UploadRejected(name, "is not a supported document type. Use PDF.", 415)
        if kind in NOT_YET:
            raise UploadRejected(name, "is an image. Scanned images need OCR, which is not enabled yet. Use a PDF with text.", 415)
        if Path(name).suffix.lower() not in EXTENSIONS[kind]:
            raise UploadRejected(name, f"has the extension {Path(name).suffix or '(none)'}, but its content is {kind.upper()}.", 415)
        if kind == "pdf":
            check_pdf(name, data)

        base, n = name, 2
        while name.lower() in seen:
            name = f"{Path(base).stem}-{n}{Path(base).suffix}"
            n += 1
        seen.add(name.lower())
        accepted.append(AcceptedFile(name, kind, data))
    return accepted
