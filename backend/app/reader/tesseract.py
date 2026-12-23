"""Tesseract, the second engine: checks single lines, and reads clean pages."""

from __future__ import annotations

import csv
import io
import subprocess
from collections import defaultdict

from PIL import Image, ImageOps

TIMEOUT = 25  # seconds; a page needs about one
LINE_HEIGHT, GAP = 48, 28


def read_lines(page: Image.Image, language: str, characters: str = "") -> list[tuple[float, str]]:
    """Every line Tesseract sees: its middle in pixels from the top, and its text."""
    png = io.BytesIO()
    page.save(png, "PNG", compress_level=1)
    command = ["tesseract", "-", "-", "-l", language, "--dpi", "300", "--psm", "6",
               *(["-c", f"tessedit_char_whitelist={characters}"] if characters else []), "tsv"]
    try:
        run = subprocess.run(command, input=png.getvalue(), capture_output=True, check=True, timeout=TIMEOUT)
    except subprocess.TimeoutExpired:
        return []
    words = defaultdict(list)
    for entry in csv.DictReader(io.StringIO(run.stdout.decode("utf-8", "replace")), delimiter="\t", quoting=csv.QUOTE_NONE):
        if entry["level"] == "5" and entry["text"].strip(" |_"):
            words[entry["block_num"], entry["par_num"], entry["line_num"]].append(entry)
    return [(sum(int(w["top"]) + int(w["height"]) / 2 for w in line) / len(line), " ".join(w["text"] for w in line)) for line in words.values()]


def read_strips(strips: list[Image.Image], language: str, characters: str = "") -> list[str]:
    """Reads many small pictures of single lines at once, by pasting them onto one clean page."""
    if not strips:
        return []
    lines = [_dark_on_light(s.resize((max(1, round(s.width * LINE_HEIGHT / s.height)), LINE_HEIGHT), Image.Resampling.BILINEAR)) for s in strips]
    pitch = LINE_HEIGHT + GAP
    sheet = Image.new("L", (max(line.width for line in lines) + 2 * GAP, pitch * len(lines) + GAP), 255)
    for i, line in enumerate(lines):
        sheet.paste(line, (GAP, GAP + i * pitch))
    texts = [""] * len(strips)
    for middle, text in read_lines(sheet, language, characters):
        i = min(len(strips) - 1, max(0, int((middle - GAP / 2) // pitch)))
        texts[i] = f"{texts[i]} {text}".strip()
    return texts


def _dark_on_light(strip: Image.Image) -> Image.Image:
    strip = ImageOps.autocontrast(strip.convert("L"), cutoff=2)
    histogram = strip.histogram()
    return ImageOps.invert(strip) if sum(histogram[:128]) > sum(histogram[128:]) else strip
