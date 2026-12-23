"""Opens uploaded documents. Runs only as a separate process: python -m app.reader

PDF and image parsers are the likeliest place for a hostile file to do harm, so
they run away from the application: no master key, no database, limited memory
and time. The parent (pipeline/read.py) treats everything printed here as untrusted.

PDFium reads PDFs, Pillow reads images. Tesseract and PP-OCRv6 both read every scanned line.
"""

from __future__ import annotations

import csv
import difflib
import io
import json
import subprocess
import sys
from pathlib import Path

import numpy as np
import pypdfium2 as pdfium
import pypdfium2.raw as raw
from PIL import Image, ImageDraw, ImageFilter, ImageOps

OCR_DPI = 300
MAX_PIXELS = 12_000_000      # one page prepared for OCR
MAX_IMAGE_PIXELS = 60_000_000  # an uploaded image, before scaling
MIN_LONG_SIDE = 900          # below this, small print is guesswork
VIEW_WIDTH = 1400
PAGE_TIMEOUT = 25            # seconds for one OCR pass; a readable page needs about one
ZONE_CHARACTERS = "ABCDEFGHIJKLMNOPQRSTUVWXYZ0123456789<"

Row = dict  # {"text", "box": [x0, y0, x1, y1] as fractions of the page, "words": [[text, x0, x1, and y0, y1 from OCR]], "conf": 0..1 or None, "others": more readings}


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


def _edge(points: np.ndarray, strength: np.ndarray, slip: float) -> tuple[float, float] | None:
    """The straight line most of these edge points lie on: point = slope * index + start. None if there is no clear one."""
    index = np.flatnonzero(strength > np.log(1.25))
    if len(index) < 0.6 * len(points):
        return None
    pairs = np.random.default_rng(0).choice(index, (300, 2))
    pairs = pairs[np.abs(pairs[:, 0] - pairs[:, 1]) > len(points) / 5]
    best, most = None, 0
    for i, j in pairs:
        slope = (points[j] - points[i]) / (j - i)
        on_line = index[np.abs(points[index] - (points[i] + slope * (index - i))) < slip]
        if abs(slope) < 0.35 and len(on_line) > most:
            best, most = on_line, len(on_line)
    if most < 0.6 * len(points):
        return None
    slope, start = np.polyfit(best, points[best], 1)
    return float(slope), float(start)


def _cut_out_page(image: Image.Image) -> Image.Image:
    """In a photo of a page on a darker table, find its four sides and lay the page flat.

    Brightness is compared as a ratio, so a shadow across the page does not matter.
    Without four clear sides the picture stays as it is.
    """
    small = image.copy()
    small.thumbnail((600, 600))
    small = small.filter(ImageFilter.MaxFilter(7)).filter(ImageFilter.MinFilter(7)).filter(ImageFilter.GaussianBlur(1.5))  # drops print, keeps edges
    light, step = np.log(np.asarray(small, float) + 8), 6
    sides = []
    for ratio in (light, light.T):  # left and right side, then top and bottom
        change, half = ratio[:, step:] - ratio[:, :-step], ratio.shape[1] // 2
        near, far = change[:, :half], -change[:, half:]
        sides.append(_edge(near.argmax(1) + step / 2, near.max(1), 3))
        sides.append(_edge(far.argmax(1) + half + step / 2, far.max(1), 3))
    if None in sides:
        return image
    left, right, top, bottom = sides

    def crossing(side, end) -> tuple[float, float]:  # x = a*y + b meets y = c*x + d
        (a, b), (c, d) = side, end
        x = (a * d + b) / (1 - a * c)
        return x, c * x + d

    corners = [crossing(left, top), crossing(right, top), crossing(right, bottom), crossing(left, bottom)]
    fx, fy = image.width / small.width, image.height / small.height
    (ax, ay), (bx, by), (cx, cy), (dx, dy) = [(a * fx, b * fy) for a, b in corners]
    width = round(max(np.hypot(bx - ax, by - ay), np.hypot(cx - dx, cy - dy)))
    height = round(max(np.hypot(dx - ax, dy - ay), np.hypot(cx - bx, cy - by)))
    if width < image.width * 0.4 or height < image.height * 0.4:
        return image
    target = [(0, 0), (width, 0), (width, height), (0, height)]
    rows = [r for (u, v), (px, py) in zip(target, ((ax, ay), (bx, by), (cx, cy), (dx, dy)))
            for r in ((u, v, 1, 0, 0, 0, -px * u, -px * v), (0, 0, 0, u, v, 1, -py * u, -py * v))]
    try:
        way_back = np.linalg.solve(np.array(rows, float), np.array([ax, ay, bx, by, cx, cy, dx, dy], float))
    except np.linalg.LinAlgError:
        return image
    flat, rim = image.transform((width, height), Image.PERSPECTIVE, way_back, Image.BICUBIC), max(width, height) // 200
    return flat.crop((rim, rim, width - rim, height - rim))  # without the dark line of the table's edge


def _even_light(image: Image.Image) -> Image.Image:
    """Remove shadows: divide by the brightness of the paper around each point. Evenly lit scans stay untouched."""
    paper = image.resize((max(1, image.width // 16), max(1, image.height // 16)), Image.BOX)
    paper = paper.filter(ImageFilter.MaxFilter(7)).filter(ImageFilter.GaussianBlur(6))
    levels = np.asarray(paper)
    if np.percentile(levels, 95) - np.percentile(levels, 5) < 35:
        return image
    ground = np.maximum(np.asarray(paper.resize(image.size, Image.BILINEAR), "uint16"), 40)
    return Image.fromarray(np.minimum(np.asarray(image, "uint16") * 240 // ground, 255).astype("uint8"))


def _noise(image: Image.Image) -> float:
    """Typical difference between a pixel and its neighbour. Print covers too little of a page to matter."""
    pixels = np.asarray(image, "int16")[::3]
    return float(np.median(np.abs(np.diff(pixels, axis=1))))


def _calm(image: Image.Image) -> Image.Image:
    """Grain from a phone in poor light keeps Tesseract busy for minutes. A slight blur removes it, letters stay."""
    return image.filter(ImageFilter.GaussianBlur(1.5)) if _noise(image) > 9 else image


def _without_boxes(image: Image.Image) -> Image.Image:
    """Erase the ruled lines of a form. Touching a value, they make Tesseract skip the whole row.

    A line is a dark run longer than any stroke of a letter.
    """
    gray, length = np.asarray(image), max(60, round(max(image.size) * 0.035))
    dark = gray < 170
    lines = np.zeros_like(dark)
    for area, mark in ((dark, lines), (dark.T, lines.T)):
        if area.shape[1] <= length:
            continue
        total = np.cumsum(np.pad(area, ((0, 0), (1, 0))), axis=1, dtype="int32")
        starts = total[:, length:] - total[:, :-length] > 0.93 * length
        for shift in (*range(0, length, length // 8), length - 1):  # paint the whole run
            mark[:, shift:shift + starts.shape[1]] |= starts
    if not lines.any():
        return image
    wide = np.asarray(Image.fromarray(lines.astype("uint8") * 255).filter(ImageFilter.MaxFilter(5))) > 0
    clean = gray.copy()
    clean[wide] = np.percentile(gray, 75)
    return Image.fromarray(clean)


def _ocr_rows(image: Image.Image, language: str, *options: str) -> list[Row]:
    try:
        output = _tesseract(image, language, "--psm", "6", *options, "tsv")
    except subprocess.TimeoutExpired:
        return []
    table = csv.DictReader(io.StringIO(output), delimiter="\t", quoting=csv.QUOTE_NONE)
    lines: dict[tuple, list[dict]] = {}
    for w in table:
        if w["level"] == "5" and w["text"].strip(" |_") and float(w["conf"]) >= 0:
            lines.setdefault((w["block_num"], w["par_num"], w["line_num"]), []).append(w)
    rows = []
    for words in lines.values():
        x0, y0 = min(int(w["left"]) for w in words), min(int(w["top"]) for w in words)
        x1 = max(int(w["left"]) + int(w["width"]) for w in words)
        y1 = max(int(w["top"]) + int(w["height"]) for w in words)
        rows.append({
            "text": " ".join(w["text"] for w in words),
            "words": [[w["text"], int(w["left"]) / image.width, (int(w["left"]) + int(w["width"])) / image.width,
                       int(w["top"]) / image.height, (int(w["top"]) + int(w["height"])) / image.height] for w in words],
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


MODEL = Path(__file__).resolve().parent.parent / "models" / "PP-OCRv6_rec_small.onnx"  # see scripts/get_ocr_model.py
WORD_GAP = 0.015  # a wider space starts a new piece of text


class SecondReader:
    """A second, independent OCR engine: PP-OCRv6 reads the lines Tesseract found.

    It knows letters such as ž, ç or ł that the German Tesseract model silently drops.
    Two engines rarely make the same mistake, so where they agree a value can be trusted.
    """

    def __init__(self) -> None:
        import onnxruntime

        options = onnxruntime.SessionOptions()
        options.intra_op_num_threads = 1
        options.log_severity_level = 3
        self._net = onnxruntime.InferenceSession(str(MODEL), options, providers=["CPUExecutionProvider"])
        self._input = self._net.get_inputs()[0].name
        self._letters = ["", *self._net.get_modelmeta().custom_metadata_map["character"].split("\n"), " "]

    def read(self, strip: Image.Image) -> str:
        width = min(3200, max(48, round(strip.width * 48 / max(1, strip.height))))
        pixels = np.asarray(strip.resize((width, 48), Image.BILINEAR), "float32") / 127.5 - 1
        scores = self._net.run(None, {self._input: np.repeat(pixels[None, None], 3, axis=1)})[0][0]
        best = scores.argmax(axis=1)
        new = np.concatenate(([True], best[1:] != best[:-1])) & (best != 0)  # repeated and empty steps are one letter
        return "".join(self._letters[i] for i in best[new] if i < len(self._letters)).strip()


def _divide(text: str, words: list[str]) -> list[str]:
    """Cut the second reading at the word limits of the first one; the second engine often loses spaces."""
    first, second = "".join(words), "".join(text.split())
    if len(text.split()) == len(words):
        return text.split()
    place = {0: 0, len(first): len(second)}
    for _, a0, a1, b0, b1 in difflib.SequenceMatcher(None, first, second, autojunk=False).get_opcodes():
        for a in range(a0, a1 + 1):
            place.setdefault(a, min(b1, b0 + a - a0))
    cuts = [0]
    for w in words:
        cuts.append(cuts[-1] + len(w))
    return [second[place[a]:place[b]] for a, b in zip(cuts, cuts[1:])]


def _read_twice(image: Image.Image, rows: list[Row], reader: SecondReader) -> None:
    """Read every row again, piece by piece. The second reading is used, the first one is kept beside it."""
    for row in rows:
        words = row["words"]
        if "<<" in row["text"] or (row["box"][3] - row["box"][1]) * image.height > 200:
            continue  # the machine-readable zone has its own second pass and check digits
        pieces = [[words[0]]]
        for before, word in zip(words, words[1:]):
            if word[1] - before[2] > WORD_GAP:
                pieces.append([])
            pieces[-1].append(word)
        again, agree = [], True
        for piece in pieces:
            y0, y1 = min(w[3] for w in piece), max(w[4] for w in piece)
            margin = round((y1 - y0) * image.height * 0.18) + 2
            strip = image.crop((max(0, round(piece[0][1] * image.width) - margin), max(0, round(y0 * image.height) - margin),
                                min(image.width, round(piece[-1][2] * image.width) + margin), min(image.height, round(y1 * image.height) + margin)))
            text, first = reader.read(strip), [w[0] for w in piece]
            if not text:
                agree = agree and not any(c.isalnum() for w in first for c in w)
                again += piece
                continue
            agree = agree and "".join(text.split()) == "".join(first)
            again += [[t, w[1], w[2]] for t, w in zip(_divide(text, first), piece) if t]
        row["others"], row["words"], row["text"] = [row["text"]], again, " ".join(w[0] for w in again)
        row["conf"] = 0.97 if agree else min(row["conf"], 0.6)


def _quality(rows: list[Row]) -> float:
    return sum(r["conf"] * len(r["text"]) for r in rows) / max(1, sum(len(r["text"]) for r in rows))


def _scan(image: Image.Image, language: str, reader: SecondReader) -> tuple[Image.Image, list[Row]]:
    image = _straighten(image.convert("L"))
    plain = _without_boxes(image)
    rows = _ocr_rows(plain, language)
    if _quality(rows) < 0.6:  # perhaps the page lies on its side or upside down
        small = image.reduce(2)  # enough to see which way is up
        best = max((0, 90, 180, 270), key=lambda turn: _quality(_ocr_rows(small.rotate(turn, expand=True), language)))
        if best:
            turned = _straighten(image.rotate(best, expand=True))
            plain = _without_boxes(turned)
            again = _ocr_rows(plain, language)
            if _quality(again) > max(0.6, _quality(rows)):
                image, rows = turned, again
    rows = _read_zone_again(plain, language, rows)
    _read_twice(plain, rows, reader)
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


def _pages(path: Path, language: str, reader: SecondReader, max_pages: int):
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
                yield *_scan(image, language, reader), None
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
    if min(image.size) < 100:
        raise Unreadable("small")
    image = _even_light(_cut_out_page(image.convert("L")))
    long_side = max(image.size)
    if long_side < MIN_LONG_SIDE:
        raise Unreadable("small")
    scale = 3000 / long_side if long_side < 2000 or long_side > 4000 else 1
    if scale != 1:
        image = image.resize((max(1, round(image.width * scale)), max(1, round(image.height * scale))), Image.LANCZOS)
    image = _calm(image)
    yield *_scan(image, language, reader), None


def _limit_resources(seconds: int) -> None:
    try:
        import resource
    except ImportError:  # Windows: the parent's time limit still applies
        return
    resource.setrlimit(resource.RLIMIT_AS, (3 * 1024**3,) * 2)
    resource.setrlimit(resource.RLIMIT_CPU, (seconds,) * 2)
    resource.setrlimit(resource.RLIMIT_FSIZE, (64 * 1024**2,) * 2)
    resource.setrlimit(resource.RLIMIT_CORE, (0, 0))


def _leave_network() -> bool:
    """Give up all network access for good: a new network namespace has no connections. Linux only."""
    try:
        import ctypes
        import os
        new_user, new_network = 0x10000000, 0x40000000
        libc = ctypes.CDLL(None, use_errno=True)
        return libc.unshare(new_network if os.geteuid() == 0 else new_user | new_network) == 0
    except (ImportError, OSError, AttributeError):
        return False


def main(folder: str, language: str, max_pages: str, seconds: str) -> None:
    _limit_resources(int(seconds))
    offline = _leave_network()
    out, reader = [], SecondReader()
    for i, path in enumerate(sorted((Path(folder) / "in").iterdir())):
        entry: dict = {"pages": []}
        try:
            for p, (image, rows, seen) in enumerate(_pages(path, language, reader, int(max_pages)), start=1):
                image.thumbnail((VIEW_WIDTH, VIEW_WIDTH * 4))
                image.save(Path(folder) / "out" / f"{i}-{p}.jpg", quality=70)
                for row in rows:
                    row["words"] = [w[:3] for w in row["words"]]
                entry["pages"].append({"rows": rows, "seen": None if seen is None else [r["text"] for r in seen]})
        except Unreadable as e:
            entry = {"error": str(e)}
        except pdfium.PdfiumError:
            entry = {"error": "damaged"}  # a page inside an otherwise readable file
        out.append(entry)
    json.dump({"offline": offline, "files": out}, sys.stdout)


if __name__ == "__main__":
    main(*sys.argv[1:])
