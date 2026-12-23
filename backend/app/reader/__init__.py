"""Opens uploaded documents. Runs only as a separate process: python -m app.reader

PDF and image parsers are the likeliest place for a hostile file to do harm, so
they run away from the application: no master key, no database, no network, limited
memory and time. The parent (pipeline/read.py) treats everything they return as
untrusted. Nothing in this package may import settings, the store or keys.

    files.py      opens PDFs (PDFium) and images (Pillow)
    photo.py      finds the page in a photo, lays it flat, evens the light
    ocr.py        reads every line with two engines: PP-OCRv6 (text_model.py) and Tesseract (tesseract.py)
    __main__.py   gives up rights, reads the files, writes the result
"""


class Unreadable(Exception):
    """The message is one of the keys in pipeline/read.py REASONS."""
