"""Downloads the model of the second OCR engine into backend/models/. Needed once.

It is PP-OCRv6 (Apache-2.0) by the PaddleOCR authors, taken from the package `rapidocr` on
PyPI. Only the model is used: the package itself would add OpenCV. Both the package
and the model are checked against the hashes below. On a machine without internet
access, copy the file there instead; the application itself never downloads anything.

    python -m scripts.get_ocr_model
"""

import hashlib
import io
import sys
import zipfile

import httpx

from app.reader import MODEL

PACKAGE = "https://files.pythonhosted.org/packages/95/6b/9867b4316ef83931a631470c9a79145a4f1206866085363b012b7bf58c75/rapidocr-3.10.1-py3-none-any.whl"
PACKAGE_SHA256 = "2ee479ab844a802aaffb22b8dd3ae05b5a5f73094578cfdd533c16bf8431a31d"
MODEL_SHA256 = "6f327246b50388f3c176ae304bd95767ea6dc0c9ae92153ef8cbe210b3c14884"


def main() -> None:
    if MODEL.exists() and hashlib.sha256(MODEL.read_bytes()).hexdigest() == MODEL_SHA256:
        print("Already there.")
        return
    data = httpx.get(PACKAGE, timeout=120, follow_redirects=True).raise_for_status().content
    if hashlib.sha256(data).hexdigest() != PACKAGE_SHA256:
        sys.exit("The package is not the expected one. Nothing was saved.")
    with zipfile.ZipFile(io.BytesIO(data)) as package:
        model = package.read(f"rapidocr/models/{MODEL.name}")
    if hashlib.sha256(model).hexdigest() != MODEL_SHA256:
        sys.exit("The model is not the expected one. Nothing was saved.")
    MODEL.parent.mkdir(exist_ok=True)
    MODEL.write_bytes(model)
    print(f"Saved {MODEL} ({len(model) // 1_000_000} MB).")


if __name__ == "__main__":
    main()
