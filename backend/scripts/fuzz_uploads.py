"""Feeds damaged and hostile files to the reader and reports anything unexpected.

    python -m scripts.fuzz_uploads [number of files]

Allowed outcomes: the file is read, or it is refused with one of the known reasons.
Reported: any other error, a crash of the reader, and files that take longer than 60 seconds.
"""

import io
import random
import struct
import sys
import tempfile
import time
import zlib
from collections import Counter
from pathlib import Path

from PIL import Image

from app.pipeline.read import DocumentUnreadable, read_documents
from scripts.make_samples import SAMPLES


def damaged(r: random.Random, data: bytes) -> bytes:
    out = bytearray(data)
    way = r.randrange(5)
    if way == 0:
        for _ in range(r.randint(1, 60)):
            out[r.randrange(8, len(out))] = r.randrange(256)
    elif way == 1:
        del out[r.randrange(20, len(out)):]
    elif way == 2:
        a = r.randrange(8, len(out))
        out[a:a] = out[r.randrange(len(out)):][: r.randint(1, 4000)]
    elif way == 3:
        a = r.randrange(8, len(out))
        del out[a:a + r.randint(1, 2000)]
    else:  # numbers in the structure: sizes, counts, references
        places = [i for i in range(8, len(out)) if 48 <= out[i] <= 57]
        for i in r.sample(places, min(len(places), 12)):
            out[i] = r.choice(b"0123456789-")
    return bytes(out)


def hostile() -> dict[str, bytes]:
    def pdf(page: str, content: bytes, extra: str = "") -> bytes:
        return (f"%PDF-1.7\n1 0 obj<</Type/Catalog/Pages 2 0 R {extra}>>endobj\n2 0 obj<</Type/Pages/Kids[3 0 R]/Count 1>>endobj\n"
                f"3 0 obj<</Type/Page/Parent 2 0 R {page}/Contents 4 0 R>>endobj\n4 0 obj<</Length {len(content)}/Filter/FlateDecode>>stream\n").encode() \
            + content + b"\nendstream endobj\ntrailer<</Root 1 0 R>>"

    def chunk(kind: bytes, body: bytes) -> bytes:
        return struct.pack("!I", len(body)) + kind + body + struct.pack("!I", zlib.crc32(kind + body))

    side, squeeze = 60_000, zlib.compressobj(9)  # 3.6 billion pixels in 0.4 MB
    rows = b"".join(squeeze.compress(bytes(side // 8 + 1)) for _ in range(side)) + squeeze.flush()
    wide = b"\x89PNG\r\n\x1a\n" + chunk(b"IHDR", struct.pack("!IIBBBBB", side, side, 1, 0, 0, 0, 0)) + chunk(b"IDAT", rows) + chunk(b"IEND", b"")
    thin = io.BytesIO()
    Image.new("L", (20_000, 2), 255).save(thin, "PNG")
    loop = b"%PDF-1.7\n1 0 obj<</Type/Catalog/Pages 2 0 R>>endobj\n2 0 obj<</Type/Pages/Kids[2 0 R 2 0 R]/Count 999999>>endobj\ntrailer<</Root 1 0 R>>"
    return {
        "bomb.pdf": pdf("/MediaBox[0 0 600 800]", zlib.compress(b"0 0 m 9 9 l S\n" * 2_000_000, 9)),
        "huge-page.pdf": pdf("/MediaBox[0 0 9999999 9999999]", zlib.compress(b"0 0 9 9 re f")),
        "no-page.pdf": pdf("/MediaBox[0 0 0 0]", zlib.compress(b"")),
        "script.pdf": pdf("/MediaBox[0 0 600 800]", zlib.compress(b"BT ET"), "/OpenAction<</S/JavaScript/JS(app.alert\\(1\\))>>"),
        "loop.pdf": loop,
        "bomb.png": wide,
        "thin.png": thin.getvalue(),
        "header-only.jpg": b"\xff\xd8\xff",
        "not-a-pdf.pdf": b"%PDF-" + bytes(random.Random(1).randbytes(50_000)),
    }


def main(count: int) -> int:
    r, seen, problems = random.Random(2026), Counter(), 0
    seeds = [p for folder in ("kyc-0142-pdf", "kyc-0142-scan") for p in sorted((SAMPLES / folder).iterdir())]
    files = list(hostile().items())
    for n in range(count):
        seed = seeds[n % 3] if n % 4 else seeds[3 + n % 3]  # mostly PDFs: they are quick and have the larger parser
        files.append((f"{n}{seed.suffix}", damaged(r, seed.read_bytes())))
    with tempfile.TemporaryDirectory() as tmp:
        for name, data in files:
            path = Path(tmp) / name
            path.write_bytes(data)
            started = time.time()
            try:
                read_documents([path])
                outcome = "read"
            except DocumentUnreadable as e:
                outcome = f"refused: {e.reason}"
            except Exception as e:
                outcome = f"ERROR {type(e).__name__}"
            took = time.time() - started
            if outcome.startswith("ERROR") or outcome == "refused: crashed" or took > 60:
                problems += 1
                print(f"  {name}: {outcome}, {took:.1f} s")
            seen[outcome] += 1
            path.unlink()
    print(f"{len(files)} files:", ", ".join(f"{k} {v}" for k, v in seen.most_common()))
    return problems


if __name__ == "__main__":
    sys.exit(1 if main(int(sys.argv[1]) if len(sys.argv) > 1 else 200) else 0)
