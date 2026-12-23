"""Opens PDFs and images and hands their pages to the OCR."""

from __future__ import annotations

from collections.abc import Iterator
from dataclasses import dataclass
from pathlib import Path

import pypdfium2 as pdfium
import pypdfium2.raw as raw
from PIL import Image, ImageOps

from . import Unreadable
from .ocr import read_page
from .photo import even_light, find_page, lay_flat, share_inside
from .rows import Piece, Row, Word
from .tesseract import read_lines
from .text_model import GLANCE, TextModel

DPI = 300
MAX_PIXELS = 12_000_000        # one page prepared for OCR
MAX_IMAGE_PIXELS = 60_000_000  # an uploaded image, before scaling
MIN_SHORT_SIDE, MIN_LONG_SIDE = 100, 500  # below this, small print is guesswork
MAX_LONG_SIDE = 4000
MOST_TEXT = 0.95  # share of the text that has to lie on a page found in a photo


@dataclass
class Page:
    image: Image.Image              # as it was read, for the viewer
    rows: list[Row]
    seen: list[str] | None = None   # text visible on a page whose text was stored in the file


def read_file(path: Path, language: str, model: TextModel, max_pages: int) -> Iterator[Page]:
    if path.suffix.lower() == ".pdf":
        yield from _pdf_pages(path, language, model, max_pages)
    else:
        yield Page(*read_page(_open_image(path, model), language, model))


# --- images -------------------------------------------------------------------

def _open_image(path: Path, model: TextModel) -> Image.Image:
    Image.MAX_IMAGE_PIXELS = MAX_IMAGE_PIXELS // 2  # Pillow raises at twice this value
    try:
        with Image.open(path, formats=("PNG", "JPEG")) as picture:
            image = ImageOps.exif_transpose(picture)
            image.load()
    except Image.DecompressionBombError as e:
        raise Unreadable("large") from e
    except Exception as e:  # Pillow raises many types for damaged files
        raise Unreadable("damaged") from e
    if "A" in image.getbands() or "transparency" in image.info:
        image = Image.alpha_composite(Image.new("RGBA", image.size, "white"), image.convert("RGBA"))
    if min(image.size) < MIN_SHORT_SIDE:
        raise Unreadable("small")
    page, corners = image.convert("L"), find_page(image)
    if corners and share_inside(corners, [b.center for b in model.find(page, GLANCE)[0]]) > MOST_TEXT:
        page = lay_flat(page, corners)  # otherwise it is only a bright part of the document, such as a portrait
    if max(page.size) < MIN_LONG_SIDE:
        raise Unreadable("small")
    page.thumbnail((MAX_LONG_SIDE, MAX_LONG_SIDE), Image.Resampling.LANCZOS)
    return even_light(page)


# --- PDF ----------------------------------------------------------------------

def _pdf_pages(path: Path, language: str, model: TextModel, max_pages: int) -> Iterator[Page]:
    for page in _open_pdf(path, max_pages):
        width, height = page.get_size()
        scale = min(DPI / 72, (MAX_PIXELS / max(1.0, width * height)) ** 0.5)
        image = page.render(scale=scale, grayscale=True).to_pil().convert("L")
        stored = _stored_rows(page) if page.get_rotation() == 0 else []
        if stored:
            yield Page(image, stored, seen=[text for _, text in read_lines(image, language)])
        else:
            yield Page(*read_page(image, language, model))


def _open_pdf(path: Path, max_pages: int) -> pdfium.PdfDocument:
    try:
        pdf = pdfium.PdfDocument(path)
    except pdfium.PdfiumError as e:
        raise Unreadable("locked" if raw.FPDF_GetLastError() == raw.FPDF_ERR_PASSWORD else "damaged") from e
    if raw.FPDF_GetSecurityHandlerRevision(pdf.raw) != -1:
        raise Unreadable("locked")
    if not len(pdf):
        raise Unreadable("empty")
    if len(pdf) > max_pages:
        raise Unreadable("pages")
    return pdf


def _stored_rows(page: pdfium.PdfPage) -> list[Row]:
    """Rebuild the printed rows from character positions.

    A PDF stores a form's labels and values as separate pieces, often one column
    after the other. Reading by position puts "Name:" and its value back on one line.
    """
    rows: list[list[Word]] = []
    for word in sorted(_stored_words(page), key=lambda w: w.y0 + w.y1):
        middle, size = (word.y0 + word.y1) / 2, word.y1 - word.y0
        start = rows[-1][0] if rows else None
        if start and middle - (start.y0 + start.y1) / 2 < size * 0.4:
            rows[-1].append(word)
        else:
            rows.append([word])
    return [Row([Piece(sorted(row, key=lambda w: w.x0))]) for row in rows]


def _stored_words(page: pdfium.PdfPage) -> Iterator[Word]:
    text = page.get_textpage()
    left, bottom, right, top = page.get_bbox()
    width, height = right - left, top - bottom
    letters, boxes = "", []
    count = text.count_chars()
    for i in range(count + 1):
        code = raw.FPDFText_GetUnicode(text.raw, i) if i < count else ord(" ")
        letter = chr(code) if 0 < code < 0x110000 and not 0xD800 <= code < 0xE000 else " "
        if not letter.isspace():
            letters += letter
            boxes.append(text.get_charbox(i, loose=True))  # left, bottom, right, top
        elif letters:
            x0, y0, x1, y1 = (pick(b[k] for b in boxes) for k, pick in enumerate((min, min, max, max)))
            yield Word(letters, (x0 - left) / width, (x1 - left) / width, (top - y1) / height, (top - y0) / height)
            letters, boxes = "", []
