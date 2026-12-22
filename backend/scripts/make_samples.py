"""Builds PDF versions of the synthetic sample documents, laid out as two-column forms.

Labels are written first and values second, the way many real form PDFs are
stored, so they test reading by position. Run from backend/:
    python -m scripts.make_samples
"""

from pathlib import Path

import pymupdf

SAMPLES = Path(__file__).resolve().parent.parent / "samples"


def main() -> None:
    source, target = SAMPLES / "kyc-0142", SAMPLES / "kyc-0142-pdf"
    target.mkdir(exist_ok=True)
    for txt in sorted(source.glob("*.txt")):
        lines = txt.read_text(encoding="utf-8").splitlines()
        doc = pymupdf.open()
        page = doc.new_page()
        rows = [(80 + 28 * i, *line.partition(": ")) for i, line in enumerate(lines)]
        for y, label, colon, _ in rows:
            page.insert_text((64, y), label + colon.strip(), fontsize=11 if colon else 13)
        for y, _, _, value in rows:
            page.insert_text((290, y), value, fontsize=11)
        doc.set_metadata({"title": f"Synthetic sample: {txt.stem}"})
        doc.save(target / f"{txt.stem}.pdf", garbage=4, deflate=True, no_new_id=True)


if __name__ == "__main__":
    main()
