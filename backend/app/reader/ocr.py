"""Reads every line of a page twice, with two independent engines.

PP-OCRv6 finds the lines and reads them. Tesseract reads the same lines again. The two
rarely make the same mistake: where they agree a line can be trusted, and where they
differ a person looks.
"""

from __future__ import annotations

from PIL import Image

from . import tesseract
from .rows import Piece, Row, Word
from .text_model import GLANCE, Box, Reading, TextModel

AGREED, DOUBTFUL = 0.97, 0.6  # confidence when both engines read the same, and at most when they do not
NOISE = 0.5                   # pieces read with less certainty are patterns, not text
SMALL = 0.6                   # text on less than this share of the picture is worth a closer look
LEVEL = 0.4                   # degrees; less tilt than this does no harm
ZONE_CHARACTERS = "ABCDEFGHIJKLMNOPQRSTUVWXYZ0123456789<"


def read_page(page: Image.Image, language: str, model: TextModel) -> tuple[Image.Image, list[Row]]:
    """The page turned upright, and its rows from top to bottom."""
    page, boxes = _upright(page, model)
    pieces = [(box, strip, reading) for box in boxes
              if (reading := model.read(strip := _strip(page, box))).confidence >= NOISE and reading.text.strip()]
    zone = [is_zone(reading.text) for _, _, reading in pieces]
    second = iter(tesseract.read_strips([s for (_, s, _), z in zip(pieces, zone, strict=True) if not z], language))
    coded = iter(tesseract.read_strips([s for (_, s, _), z in zip(pieces, zone, strict=True) if z], language, ZONE_CHARACTERS))
    read = [_compared(page, box, reading, next(coded if z else second)) for (box, _, reading), z in zip(pieces, zone, strict=True)]
    return page, _rows(read)


def is_zone(text: str) -> bool:
    """A line of a passport's machine-readable zone."""
    return text.count("<") >= 3 and len(text) >= 20


def _upright(page: Image.Image, model: TextModel) -> tuple[Image.Image, list[Box]]:
    _, direction = model.find(page, GLANCE)
    if abs(direction) > LEVEL:
        page = page.rotate(direction, resample=Image.Resampling.BICUBIC, expand=True, fillcolor=255)
    boxes, _ = model.find(page)
    page, boxes = _closer(page, boxes, model)
    # Level text can still stand on its head: the longest lines tell.
    longest = sorted(boxes, key=lambda b: b.x0 - b.x1)[:5]
    if longest and _certainty(page, longest, model, 0) < min(0.9, _certainty(page, longest, model, 180)):
        page = page.rotate(180)
        boxes, _ = model.find(page)
    return page, boxes


def _closer(page: Image.Image, boxes: list[Box], model: TextModel) -> tuple[Image.Image, list[Box]]:
    """A card that fills only a corner of the picture: cut it out and look again, now larger."""
    if not boxes:
        return page, boxes
    x0, y0, x1, y1 = (pick(getattr(b, side) for b in boxes) for side, pick in (("x0", min), ("y0", min), ("x1", max), ("y1", max)))
    if max(x1 - x0, y1 - y0) > SMALL * max(page.size):
        return page, boxes
    margin = 0.08 * max(x1 - x0, y1 - y0)
    page = page.crop((int(max(0, x0 - margin)), int(max(0, y0 - margin)), int(min(page.width, x1 + margin)), int(min(page.height, y1 + margin))))
    boxes, _ = model.find(page)
    return page, boxes


def _certainty(page: Image.Image, boxes: list[Box], model: TextModel, turn: int) -> float:
    return sum(model.read(_strip(page, b).rotate(turn)).confidence for b in boxes) / len(boxes)


def _strip(page: Image.Image, box: Box) -> Image.Image:
    return page.crop((int(box.x0), int(box.y0), int(box.x1) + 1, int(box.y1) + 1))


def _compared(page: Image.Image, box: Box, first: Reading, second: str) -> tuple[Box, Piece]:
    """The first reading as words with their places, and how far the second one agrees."""
    letters = [(c, x) for c, x in zip(first.text, first.places, strict=True) if not c.isspace()]
    agree = "".join(c for c, _ in letters) == "".join(second.split())
    # Both engines see the same letters, but Tesseract is better at the spaces between them.
    lengths = [len(w) for w in (second if agree else first.text).split()]
    words, start = [], 0
    for length in lengths:
        own = letters[start:start + length]
        half = (own[-1][1] - own[0][1]) / max(1, 2 * (length - 1)) if length > 1 else 0.3 * box.height / (box.x1 - box.x0)
        x0, x1 = (box.x0 + (box.x1 - box.x0) * share for share in (max(0, own[0][1] - half), min(1, own[-1][1] + half)))
        words.append(Word("".join(c for c, _ in own), x0 / page.width, x1 / page.width, box.y0 / page.height, box.y1 / page.height))
        start += length
    return box, Piece(words, AGREED if agree else min(first.confidence, DOUBTFUL), second)


def _rows(pieces: list[tuple[Box, Piece]]) -> list[Row]:
    """Pieces that stand side by side become one row."""
    lines: list[list[tuple[Box, Piece]]] = []
    for box, piece in sorted(pieces, key=lambda p: p[0].center[1]):
        last = lines[-1][0][0] if lines else None
        if last and box.center[1] - last.center[1] < 0.5 * min(box.height, last.height):
            lines[-1].append((box, piece))
        else:
            lines.append([(box, piece)])
    rows = []
    for line in lines:
        parts = [piece for _, piece in sorted(line, key=lambda p: p[0].x0)]
        rows.append(Row(parts))
    return rows
