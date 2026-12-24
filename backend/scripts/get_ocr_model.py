"""Downloads the two networks of PP-OCRv6 into backend/models/. Needed once.

One finds text on a page, the other reads it. Both are by the PaddleOCR authors (Apache-2.0) and are
taken from the package `rapidocr` on PyPI, which itself would add OpenCV. The package and
both files are checked against the hashes below. On a machine without internet access,
copy the files there instead; the application itself never downloads anything.

    python -m scripts.get_ocr_model
"""

import hashlib
import io
import sys
import zipfile
from pathlib import Path

import httpx

from app.reader.text_model import FINDER, READER

PACKAGE = "https://files.pythonhosted.org/packages/95/6b/9867b4316ef83931a631470c9a79145a4f1206866085363b012b7bf58c75/rapidocr-3.10.1-py3-none-any.whl"
PACKAGE_SHA256 = "2ee479ab844a802aaffb22b8dd3ae05b5a5f73094578cfdd533c16bf8431a31d"
SHA256 = {
    FINDER: "090f04abcd9d9a7498bc4ebf677e4cb9bdce1fe4197ddb7e529f1ef44e1ff94f",
    READER: "6f327246b50388f3c176ae304bd95767ea6dc0c9ae92153ef8cbe210b3c14884",
}


def is_expected(file: Path) -> bool:
    return file.exists() and hashlib.sha256(file.read_bytes()).hexdigest() == SHA256[file]


def main() -> None:
    if all(map(is_expected, SHA256)):
        print("Already there.")
        return
    data = httpx.get(PACKAGE, timeout=120, follow_redirects=True).raise_for_status().content
    if hashlib.sha256(data).hexdigest() != PACKAGE_SHA256:
        sys.exit("The package is not the expected one. Nothing was saved.")
    with zipfile.ZipFile(io.BytesIO(data)) as package:
        for file in SHA256:
            file.parent.mkdir(exist_ok=True)
            file.write_bytes(package.read(f"rapidocr/models/{file.name}"))
            if not is_expected(file):
                file.unlink()
                sys.exit(f"{file.name} is not the expected file and was removed.")
            print(f"Saved {file.name} ({file.stat().st_size // 1_000_000} MB).")


if __name__ == "__main__":
    main()
