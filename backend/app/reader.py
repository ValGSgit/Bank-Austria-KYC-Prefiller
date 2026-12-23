"""Opens uploaded documents. Runs only as a separate process: python -m app.reader

PDF and image parsers are the likeliest place for a hostile file to do harm, so
they run away from the application: no master key, no database, limited memory
and time. The parent (pipeline/read.py) treats everything printed here as untrusted.

PDFium reads PDFs, Pillow reads images, Tesseract does the OCR.
"""

from __future__ import annotations

import csv
import io
import json
import re
import subprocess
import sys
from pathlib import Path

import numpy as np
import pypdfium2 as pdfium
import pypdfium2.raw as raw
from PIL import Image, ImageOps

OCR_DPI = 300
MAX_PIXELS = 12_000_000      # one page prepared for OCR
MAX_IMAGE_PIXELS = 60_000_000  # an uploaded image, before scaling
MIN_LONG_SIDE = 900          # below this, small print is guesswork
VIEW_WIDTH = 1400
PAGE_TIMEOUT = 40            # seconds for one OCR pass; a readable page needs about one
ZONE_CHARACTERS = "ABCDEFGHIJKLMNOPQRSTUVWXYZ0123456789<"

Row = dict  # {"text", "box": [x0, y0, x1, y1] as fractions of the page, "words": [[text, x0, x1]], "conf": 0..1 or None, "others": more readings}


class Unreadable(Exception):
    """The message is one of the keys in pipeline/read.py REASONS."""


# --- OCR ---------------------------------------------------------------------

def _tesseract(image: Image.Image, language: str, *options: str) -> str:
    png = io.BytesIO()
    image.save(png, "PNG", compress_level=1)
    run = subprocess.run(["tesseract", "-", "-", "-l", language, "--dpi", str(OCR_DPI), *options],
                         input=png.getvalue(), capture_output=True, check=True, timeout=PAGE_TIMEOUT)
    return run.stdout.decode("utf-8", "replace")


def _straighten(image: Image.Image) -> Image.Image:
    """Undo a slight tilt: the right angle gives the sharpest contrast between text rows and gaps."""
    small = image.copy()
    small.thumbnail((900, 900))
    ink = Image.fromarray(255 - np.asarray(ImageOps.autocontrast(small)))

    def sharpness(angle: float) -> float:
        profile = np.asarray(ink.rotate(angle, resample=Image.BILINEAR), float).sum(axis=1)
        return float(np.square(np.diff(profile)).sum())

    best = max(np.arange(-5, 5.1, 0.5), key=sharpness)
    best = max(np.arange(best - 0.4, best + 0.41, 0.1), key=sharpness)
    return image if abs(best) < 0.15 else image.rotate(best, resample=Image.BICUBIC, fillcolor=255)


def _ocr_rows(image: Image.Image, language: str, *options: str) -> list[Row]:
    try:
        output = _tesseract(image, language, "--psm", "6", *options, "tsv")
    except subprocess.TimeoutExpired:
        return []
    table = csv.DictReader(io.StringIO(output), delimiter="\t", quoting=csv.QUOTE_NONE)
    lines: dict[tuple, list[dict]] = {}
    for w in table:
        if w["level"] == "5" and w["text"].strip() and float(w["conf"]) >= 0:
            lines.setdefault((w["block_num"], w["par_num"], w["line_num"]), []).append(w)
    rows = []
    for words in lines.values():
        x0, y0 = min(int(w["left"]) for w in words), min(int(w["top"]) for w in words)
        x1 = max(int(w["left"]) + int(w["width"]) for w in words)
        y1 = max(int(w["top"]) + int(w["height"]) for w in words)
        rows.append({
            "text": " ".join(w["text"] for w in words),
            "words": [[w["text"], int(w["left"]) / image.width, (int(w["left"]) + int(w["width"])) / image.width] for w in words],
            "box": [x0 / image.width, y0 / image.height, x1 / image.width, y1 / image.height],
            "conf": min(float(w["conf"]) for w in words) / 100,  # a row is as sure as its weakest word
        })
    return rows


def _read_zone_again(image: Image.Image, language: str, rows: list[Row]) -> list[Row]:
    """Second pass over a passport's machine-readable zone, allowing only the characters it can contain."""
    zone = [r for r in rows if r["text"].count("<") >= 3 and len(r["text"]) >= 20]
    if not zone:
        return rows
    y0 = max(0.0, min(r["box"][1] for r in zone) - 0.01)
    y1 = min(1.0, max(r["box"][3] for r in zone) + 0.01)
    band = image.crop((0, int(y0 * image.height), image.width, int(y1 * image.height)))
    again = _ocr_rows(band, language, "-c", f"tessedit_char_whitelist={ZONE_CHARACTERS}")
    if len(again) != len(zone):
        return rows
    part = band.height / image.height
    for row in again:
        x0, top, x1, bottom = row["box"]
        row["box"] = [x0, y0 + top * part, x1, y0 + bottom * part]
    return [r for r in rows if r not in zone] + again


NAME_LABEL = re.compile(r"name|nehmer", re.IGNORECASE)


def _read_names_again(image: Image.Image, rows: list[Row], groups: str) -> None:
    """The German model does not know letters such as ž, ç or ł and drops the accent without a doubt.

    So the lines that hold names are read again, once per group of European languages.
    The groups stay apart because one language can hide the letters of another.
    The parent compares all readings.
    """
    installed = set(subprocess.run(["tesseract", "--list-langs"], capture_output=True, text=True).stdout.split())
    usable = ["+".join(l for l in g.split("+") if l in installed) for g in groups.split(",")]
    for row in rows if any(usable) else []:
        if not NAME_LABEL.search(row["text"]):
            continue
        x0, y0, x1, y1 = row["box"]
        margin = (y1 - y0) * 0.35
        strip = image.crop((int(max(0, x0 - 0.01) * image.width), int(max(0, y0 - margin) * image.height),
                            int(min(1, x1 + 0.01) * image.width), int(min(1, y1 + margin) * image.height)))
        row["others"] = [" ".join(r["text"] for r in _ocr_rows(strip, languages)) for languages in usable if languages]


def _quality(rows: list[Row]) -> float:
    return sum(r["conf"] * len(r["text"]) for r in rows) / max(1, sum(len(r["text"]) for r in rows))


def _scan(image: Image.Image, language: str, names: str) -> tuple[Image.Image, list[Row]]:
    image = _straighten(image.convert("L"))
    rows = _ocr_rows(image, language)
    if _quality(rows) < 0.6:  # perhaps the page lies on its side or upside down
        for turn in (90, 180, 270):
            turned = _straighten(image.rotate(turn, expand=True))
            again = _ocr_rows(turned, language)
            if _quality(again) > max(0.6, _quality(rows)):
                image, rows = turned, again
    rows = _read_zone_again(image, language, rows)
    _read_names_again(image, rows, names)
    return image, rows


# --- PDF ---------------------------------------------------------------------

def _pdf_rows(page: pdfium.PdfPage) -> list[Row]:
    """Rebuild the printed rows from character positions.

    A PDF stores a form's labels and values as separate pieces, often one column
    after the other. Reading by position puts "Name:" and its value back on one line.
    """
    text = page.get_textpage()
    left, bottom, right, top = page.get_bbox()
    width, height = right - left, top - bottom
    words, chars, box = [], [], None
    for i in range(text.count_chars() + 1):
        code = raw.FPDFText_GetUnicode(text.raw, i) if i < text.count_chars() else 32
        char = chr(code) if 0 < code < 0x110000 and not 0xD800 <= code < 0xE000 else " "
        if char.isspace():
            if chars:
                words.append(("".join(chars), *box))
            chars, box = [], None
            continue
        x0, y0, x1, y1 = text.get_charbox(i, loose=True)
        chars.append(char)
        box = (x0, y0, x1, y1) if box is None else (min(box[0], x0), min(box[1], y0), max(box[2], x1), max(box[3], y1))

    rows: list[tuple[float, list[tuple]]] = []
    for w in sorted(words, key=lambda w: -(w[2] + w[4])):
        middle, size = (w[2] + w[4]) / 2, w[4] - w[2]
        if rows and rows[-1][0] - middle < size * 0.4:
            rows[-1][1].append(w)
        else:
            rows.append((middle, [w]))
    return [{
        "text": " ".join(w[0] for w in sorted(row, key=lambda w: w[1])),
        "words": [[w[0], (w[1] - left) / width, (w[3] - left) / width] for w in sorted(row, key=lambda w: w[1])],
        "box": [(min(w[1] for w in row) - left) / width, (top - max(w[4] for w in row)) / height,
                (max(w[3] for w in row) - left) / width, (top - min(w[2] for w in row)) / height],
        "conf": None,
    } for _, row in rows]


def _open_pdf(path: Path, max_pages: int):
    try:
        pdf = pdfium.PdfDocument(path)
    except pdfium.PdfiumError as e:
        raise Unreadable("locked" if pdfium.raw.FPDF_GetLastError() == raw.FPDF_ERR_PASSWORD else "damaged") from e
    if raw.FPDF_GetSecurityHandlerRevision(pdf.raw) != -1:
        raise Unreadable("locked")
    if not len(pdf):
        raise Unreadable("empty")
    if len(pdf) > max_pages:
        raise Unreadable("pages")
    return pdf


def _pages(path: Path, language: str, names: str, max_pages: int):
    """Yield (image for the viewer, rows, rows seen on the rendered page or None if they are the same)."""
    if path.suffix.lower() == ".pdf":
        for page in _open_pdf(path, max_pages):
            w, h = page.get_size()
            scale = min(OCR_DPI / 72, (MAX_PIXELS / max(1.0, w * h)) ** 0.5)
            image = page.render(scale=scale, grayscale=True).to_pil()
            stored = _pdf_rows(page) if page.get_rotation() == 0 else []
            if stored:
                yield image, stored, _ocr_rows(image, language)
            else:
                yield *_scan(image, language, names), None
        return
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
    image = image.convert("L")
    long_side = max(image.size)
    if long_side < MIN_LONG_SIDE:
        raise Unreadable("small")
    scale = 3000 / long_side if long_side < 2000 or long_side > 4000 else 1
    if scale != 1:
        image = image.resize((max(1, round(image.width * scale)), max(1, round(image.height * scale))), Image.LANCZOS)
    yield *_scan(image, language, names), None


def _limit_resources(seconds: int) -> None:
    try:
        import resource
    except ImportError:  # Windows: the parent's time limit still applies
        return
    resource.setrlimit(resource.RLIMIT_AS, (3 * 1024**3,) * 2)
    resource.setrlimit(resource.RLIMIT_CPU, (seconds,) * 2)
    resource.setrlimit(resource.RLIMIT_FSIZE, (64 * 1024**2,) * 2)
    resource.setrlimit(resource.RLIMIT_CORE, (0, 0))


def main(folder: str, language: str, names: str, max_pages: str, seconds: str) -> None:
    _limit_resources(int(seconds))
    out = []
    for i, path in enumerate(sorted((Path(folder) / "in").iterdir())):
        entry: dict = {"pages": []}
        try:
            for p, (image, rows, seen) in enumerate(_pages(path, language, names, int(max_pages)), start=1):
                image.thumbnail((VIEW_WIDTH, VIEW_WIDTH * 4))
                image.save(Path(folder) / "out" / f"{i}-{p}.jpg", quality=70)
                entry["pages"].append({"rows": rows, "seen": None if seen is None else [r["text"] for r in seen]})
        except Unreadable as e:
            entry = {"error": str(e)}
        out.append(entry)
    json.dump(out, sys.stdout)


if __name__ == "__main__":
    main(*sys.argv[1:])
