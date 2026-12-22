"""Upload validation: nothing reaches the pipeline unless it passes every check here.

Rules
- At most MAX_FILES documents per case, each at most MAX_FILE_BYTES, never empty.
- The type is decided by the file's first bytes (its signature), never by the
  client's content type. The file extension must agree with the signature.
- Accepted: PDF, JPEG, PNG, and UTF-8 plain text (used for the synthetic samples).
- Files are only looked at here, never opened. Opening them happens in a separate
  process without access to keys or data (app/reader.py).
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
    """Read in chunks and stop at the per-file limit."""
    buf = bytearray()
    while chunk := await upload.read(CHUNK):
        buf += chunk
        if len(buf) > settings.MAX_FILE_BYTES:
            mb = settings.MAX_FILE_BYTES // (1024 * 1024)
            raise UploadRejected(name, f"is larger than {mb} MB.", 413)
    return bytes(buf)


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
            raise UploadRejected(name, "is not a supported document type. Use PDF, JPEG or PNG.", 415)
        if Path(name).suffix.lower() not in EXTENSIONS[kind]:
            raise UploadRejected(name, f"has the extension {Path(name).suffix or '(none)'}, but its content is {kind.upper()}.", 415)

        base, n = name, 2
        while name.lower() in seen:
            name = f"{Path(base).stem}-{n}{Path(base).suffix}"
            n += 1
        seen.add(name.lower())
        accepted.append(AcceptedFile(name, kind, data))
    return accepted
