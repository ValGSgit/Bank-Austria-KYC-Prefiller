"""PP-OCRv6, run with ONNX Runtime: one network finds text on a page, another reads it.

Only the two network files are used (see scripts/get_ocr_model.py). The steps before and
after them are written here, which keeps OpenCV out of the project.
"""

from __future__ import annotations

import unicodedata
from dataclasses import dataclass
from pathlib import Path

import numpy as np
from PIL import Image
from scipy import ndimage

MODELS = Path(__file__).resolve().parents[2] / "models"
FINDER, READER = MODELS / "PP-OCRv6_det_small.onnx", MODELS / "PP-OCRv6_rec_small.onnx"

GLANCE, CAREFUL = 960, 1440  # long side of the copy in which text is looked for
THREADS = 2
IS_TEXT, IS_LINE = 0.3, 0.5  # certainty needed for one pixel, and on average for a line
GROW = 1.6                # the network marks the core of a line; the line itself is larger
STRIP_HEIGHT, LONGEST_STRIP = 48, 3200
OTHER_SIGNS = "€£§°–—‘’“”„·…"


@dataclass(frozen=True)
class Box:
    """A piece of text, in pixels."""

    x0: float
    y0: float
    x1: float
    y1: float

    @property
    def height(self) -> float:
        return self.y1 - self.y0

    @property
    def center(self) -> tuple[float, float]:
        return (self.x0 + self.x1) / 2, (self.y0 + self.y1) / 2


@dataclass(frozen=True)
class Reading:
    text: str
    places: tuple[float, ...]  # where each letter stands, as a share of the strip's width
    confidence: float


class TextModel:
    def __init__(self) -> None:
        import onnxruntime  # here, so that tests can stand in for the model without loading it

        options = onnxruntime.SessionOptions()
        options.intra_op_num_threads = THREADS
        options.log_severity_level = 3
        self._finder, self._reader = (
            onnxruntime.InferenceSession(str(file), options, providers=["CPUExecutionProvider"]) for file in (FINDER, READER)
        )
        self._letters = ["", *self._reader.get_modelmeta().custom_metadata_map["character"].split("\n"), " "]
        # The network knows many scripts. Without this it sometimes sees a Greek or Cyrillic letter that looks like a Latin one.
        self._unwanted = np.array([i for i, c in enumerate(self._letters) if not _is_latin(c)])

    def find(self, page: Image.Image, side: int = CAREFUL) -> tuple[list[Box], float]:
        """All pieces of text, and the direction in which it runs in degrees (0: level, positive: falling to the right)."""
        scale = min(side / max(page.size), 2)
        size = max(32, round(page.width * scale / 32) * 32), max(32, round(page.height * scale / 32) * 32)
        certainty = self._run(self._finder, page.resize(size, Image.Resampling.BILINEAR))[0]
        marked, _ = ndimage.label(ndimage.binary_dilation(certainty > IS_TEXT, np.ones((2, 2))))
        across, down = page.width / size[0], page.height / size[1]
        boxes, directions = [], []
        for number, (rows, columns) in enumerate(ndimage.find_objects(marked), start=1):
            own = marked[rows, columns] == number
            height, width = own.shape
            if min(height, width) < 3 or certainty[rows, columns][own].mean() < IS_LINE:
                continue
            directions.append(_direction(own))
            more = GROW * width * height / (2 * (width + height))
            boxes.append(Box(max(0, (columns.start - more) * across), max(0, (rows.start - more) * down),
                             min(page.width, (columns.stop + more) * across), min(page.height, (rows.stop + more) * down)))
        return boxes, _usual(directions)

    def read(self, strip: Image.Image) -> Reading:
        width = min(LONGEST_STRIP, max(STRIP_HEIGHT, round(strip.width * STRIP_HEIGHT / max(1, strip.height))))
        scores = self._run(self._reader, strip.resize((width, STRIP_HEIGHT), Image.Resampling.BILINEAR))
        scores[:, self._unwanted[self._unwanted < scores.shape[1]]] = 0
        best = scores.argmax(axis=1)
        new = np.concatenate(([True], best[1:] != best[:-1])) & (best != 0)  # repeated and empty steps are one letter
        steps = np.flatnonzero(new)
        if not len(steps):
            return Reading("", (), 0.0)
        return Reading("".join(self._letters[best[s]] for s in steps), tuple((steps + 0.5) / len(best)), float(scores[steps, best[steps]].mean()))

    @staticmethod
    def _run(network, picture: Image.Image) -> np.ndarray:
        pixels = np.asarray(picture.convert("L"), "float32") / 127.5 - 1
        return network.run(None, {network.get_inputs()[0].name: np.repeat(pixels[None, None], 3, axis=1)})[0][0]


def _is_latin(sign: str) -> bool:
    return sign.isascii() or sign in OTHER_SIGNS or unicodedata.name(sign[0], "").startswith("LATIN")


def _direction(marked: np.ndarray) -> tuple[float, float]:
    """The angle of a marked area's longer axis, and its weight: long thin areas tell more than round ones."""
    y, x = np.nonzero(marked)
    spread = np.cov(np.stack([x, y])) + np.eye(2) * 1e-6
    sizes, axes = np.linalg.eigh(spread)
    dx, dy = axes[:, 1]
    length, thickness = np.sqrt(sizes[1]), np.sqrt(sizes[0])
    return float(np.degrees(np.arctan2(dy, dx)) % 180), float(length if length > 3 * thickness else 0)


def _usual(directions: list[tuple[float, float]]) -> float:
    """The direction most of the text has, between -90 and 90 degrees."""
    angles, weights = (np.array(v) for v in zip(*directions, strict=True)) if directions else (np.zeros(0), np.zeros(0))
    if not weights.sum():
        return 0.0
    votes = np.bincount((angles // 5).astype(int), weights, 36)
    middle = (votes + np.roll(votes, 1) + np.roll(votes, -1)).argmax() * 5 + 2.5
    away = (angles - middle + 90) % 180 - 90
    near = (np.abs(away) < 8) & (weights > 0)
    order = np.argsort(away[near])
    half = np.searchsorted(np.cumsum(weights[near][order]), weights[near].sum() / 2)
    return float((middle + away[near][order][half] + 90) % 180 - 90)
