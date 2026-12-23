"""Builds the synthetic sample documents as form PDFs and as worn scans.

- samples/kyc-0142-pdf: two-column form PDFs. Labels are stored first and values
  second, the way many real forms are, so they test reading by position.
- samples/kyc-0142-scan: the same pages tilted, blurred, noisy and compressed.

Run from backend/: python -m scripts.make_samples
"""

import io
import random
from pathlib import Path

import numpy as np
import pypdfium2 as pdfium
from PIL import Image, ImageFilter
from reportlab.lib.pagesizes import A4
from reportlab.pdfbase import pdfmetrics
from reportlab.pdfbase.ttfonts import TTFont
from reportlab.pdfgen.canvas import Canvas

from app.pipeline.mrz import check_digit, name_words

SAMPLES = Path(__file__).resolve().parent.parent / "samples"
FONT = "DejaVuSans"  # has every European letter; the built-in PDF fonts do not
pdfmetrics.registerFont(TTFont(FONT, "DejaVuSans.ttf"))


def spelled(name: str) -> str:
    """The way the machine-readable zone writes it."""
    return " ".join(name_words(name)).upper()


def zone(surname: str, given: str, number: str, dob: str, expiry: str) -> list[str]:
    """Machine-readable zone of a passport. Surname and given names already in zone spelling."""
    def short(d: str) -> str:
        return d[8:10] + d[3:5] + d[0:2]
    n, b, e, optional = number.ljust(9, "<"), short(dob), short(expiry), "<" * 14
    n, b, e = n + check_digit(n), b + check_digit(b), e + check_digit(e)
    return [f"P<AUT{surname.replace(' ', '<')}<<{given.replace(' ', '<')}".ljust(44, "<")[:44],
            f"{n}AUT{b}F{e}{optional}<{check_digit(n + b + e + optional + '<')}"]


def form_pdf(lines: list[str], zone_lines: list[str] = (), font: str = "Helvetica") -> bytes:
    out = io.BytesIO()
    c = Canvas(out, pagesize=A4, invariant=1)
    rows = [(A4[1] - 80 - 28 * i, *line.partition(": ")) for i, line in enumerate(lines)]
    for y, label, colon, _ in rows:
        c.setFont(font, 11 if colon else 13)
        c.drawString(64, y, label + colon.strip())
    c.setFont(font, 11)
    for y, _, _, value in rows:
        c.drawString(290, y, value)
    c.setFont("Courier", 13)
    for i, line in enumerate(zone_lines):
        c.drawString(64, A4[1] - 420 - 20 * i, line)
    c.save()
    return out.getvalue()


def scan(pdf: bytes, seed: int, dpi: int = 200, tilt: float = 1.4, quality: int = 45) -> bytes:
    """A JPEG as a cheap office scanner would make it."""
    noise = np.random.default_rng(seed)
    image = pdfium.PdfDocument(pdf)[0].render(scale=dpi / 72, grayscale=True).to_pil()
    image = image.rotate(random.Random(seed).choice((-tilt, tilt)), resample=Image.BICUBIC, fillcolor=250)
    image = image.filter(ImageFilter.GaussianBlur(0.6 * dpi / 200))
    pixels = np.asarray(image, float) * 0.85 + 30 + noise.normal(0, 12, (image.height, image.width))
    out = io.BytesIO()
    Image.fromarray(pixels.clip(0, 255).astype("uint8")).save(out, "JPEG", quality=quality, dpi=(dpi, dpi))
    return out.getvalue()


def main() -> None:
    zones = {"passport": zone("HUBER", "ANNA MARIA", "P4821937", "14.03.1991", "02.09.2031")}
    (SAMPLES / "kyc-0142-pdf").mkdir(exist_ok=True)
    (SAMPLES / "kyc-0142-scan").mkdir(exist_ok=True)
    for i, txt in enumerate(sorted((SAMPLES / "kyc-0142").glob("*.txt"))):
        pdf = form_pdf(txt.read_text(encoding="utf-8").splitlines(), zones.get(txt.stem, []))
        (SAMPLES / "kyc-0142-pdf" / f"{txt.stem}.pdf").write_bytes(pdf)
        (SAMPLES / "kyc-0142-scan" / f"{txt.stem}.jpg").write_bytes(scan(pdf, seed=i))


if __name__ == "__main__":
    main()
