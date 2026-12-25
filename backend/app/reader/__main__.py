"""python -m app.reader FOLDER LANGUAGE MAX_PAGES SECONDS

Reads every file in FOLDER/in, writes page images to FOLDER/out and the text as JSON to standard output.
"""

from __future__ import annotations

import ctypes
import json
import os
import socket
import sys
from pathlib import Path

import pypdfium2 as pdfium

from . import Unreadable
from .files import read_file
from .text_model import TextModel

VIEW_WIDTH = 1400
MEMORY, LARGEST_FILE = 3 * 1024**3, 64 * 1024**2


def limit_resources(seconds: int) -> None:
    try:
        import resource
    except ImportError:  # Windows: the parent's time limit still applies
        return
    for kind, most in ((resource.RLIMIT_AS, MEMORY), (resource.RLIMIT_CPU, seconds), (resource.RLIMIT_FSIZE, LARGEST_FILE), (resource.RLIMIT_CORE, 0)):
        resource.setrlimit(kind, (most, most))


def leave_network() -> bool:
    """Give up all network access for good: a new network namespace has no connections. Linux only.

    In a container started without a network there is nothing left to give up.
    """
    try:
        if [name for _, name in socket.if_nameindex()] == ["lo"]:
            return True
    except (OSError, AttributeError):
        pass
    new_user, new_network = 0x10000000, 0x40000000
    try:
        libc = ctypes.CDLL(None, use_errno=True)
        return libc.unshare(new_network if os.geteuid() == 0 else new_user | new_network) == 0
    except (OSError, AttributeError, TypeError):
        return False


def read_all(folder: Path, language: str, max_pages: int) -> list[dict]:
    model = TextModel()
    results: list[dict] = []
    for i, path in enumerate(sorted((folder / "in").iterdir())):
        pages = []
        try:
            for p, page in enumerate(read_file(path, language, model, max_pages), start=1):
                page.image.thumbnail((VIEW_WIDTH, VIEW_WIDTH * 4))
                page.image.save(folder / "out" / f"{i}-{p}.jpg", quality=70)
                pages.append({"rows": [r.as_json() for r in page.rows if r.words], "seen": page.seen})
            results.append({"pages": pages})
        except Unreadable as e:
            results.append({"error": str(e)})
        except pdfium.PdfiumError:
            results.append({"error": "damaged"})  # a page inside an otherwise readable file
    return results


def main(folder: str, language: str, max_pages: str, seconds: str) -> None:
    limit_resources(int(seconds))
    offline = leave_network()
    json.dump({"offline": offline, "files": read_all(Path(folder), language, int(max_pages))}, sys.stdout)


if __name__ == "__main__":
    main(*sys.argv[1:])
