"""What was read. All positions are shares of the page's width and height."""

from __future__ import annotations

from dataclasses import dataclass


@dataclass(frozen=True)
class Word:
    text: str
    x0: float
    x1: float
    y0: float
    y1: float


@dataclass(frozen=True)
class Piece:
    """Words that stand together, such as a label or a value."""

    words: list[Word]
    confidence: float | None = None  # None when the text was stored in the file
    other: str = ""                  # what the second engine read


@dataclass(frozen=True)
class Row:
    """Pieces that stand side by side."""

    pieces: list[Piece]

    @property
    def words(self) -> list[Word]:
        return [w for p in self.pieces for w in p.words]

    @property
    def text(self) -> str:
        return " ".join(w.text for w in self.words)

    @property
    def box(self) -> tuple[float, float, float, float]:
        words = self.words
        return min(w.x0 for w in words), min(w.y0 for w in words), max(w.x1 for w in words), max(w.y1 for w in words)

    def as_json(self) -> dict:
        return {"box": self.box, "pieces": [{"words": [(w.text, w.x0, w.x1) for w in p.words], "conf": p.confidence, "other": p.other} for p in self.pieces]}
