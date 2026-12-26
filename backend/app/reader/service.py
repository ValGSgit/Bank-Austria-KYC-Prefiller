"""python -m app.reader.service SOCKET

The reader as a service, meant to run alone in a container without any network. It listens on a Unix
socket in a folder shared with the application. Every request is read by a new process that ends afterwards,
so a hostile document cannot leave anything behind for the next customer.
"""

from __future__ import annotations

import os
import socket
import socketserver
import sys
import tempfile
import threading
from pathlib import Path
from typing import Any

from . import job, wire

MAX_REQUEST, MAX_RESULT, MAX_SECONDS, MAX_PAGES = 64 * 1024**2, 32 * 1024**2, 900, 200
IDLE = 30  # seconds the other side may keep silent
_slots = threading.BoundedSemaphore(2)


class Request(socketserver.BaseRequestHandler):
    def handle(self) -> None:
        self.request.settimeout(IDLE)
        try:
            about, files = wire.receive(self.request, MAX_REQUEST)
            language, pages, seconds = settings_in(about)
        except (wire.BadMessage, OSError, KeyError, ValueError, TypeError) as e:
            print(f"Request refused: {type(e).__name__}", file=sys.stderr, flush=True)
            return
        with _slots, tempfile.TemporaryDirectory() as tmp:
            status, answer = read(Path(tmp), files, language, pages, seconds)
        try:
            wire.send(self.request, {"status": status}, answer)
        except OSError:
            print("The application did not wait for the answer", file=sys.stderr, flush=True)


def settings_in(about: dict[str, Any]) -> tuple[str, int, int]:
    language, pages, seconds = str(about["language"]), int(about["max_pages"]), int(about["seconds"])
    if not language.replace("+", "").replace("_", "").isalnum() or not 0 < pages <= MAX_PAGES or not 0 < seconds <= MAX_SECONDS:
        raise wire.BadMessage("settings not accepted")
    return language, pages, seconds


def read(folder: Path, files: dict[str, bytes], language: str, pages: int, seconds: int) -> tuple[str, dict[str, bytes]]:
    (folder / "in").mkdir()
    (folder / "out").mkdir()
    for name, data in files.items():
        (folder / "in" / name).write_bytes(data)
    status = job.run(folder, language, pages, seconds)
    if status != "ok":
        return status, {}
    made = [folder / "result.json", *sorted((folder / "out").iterdir())]
    if any(f.is_symlink() or not f.is_file() for f in made) or sum(f.stat().st_size for f in made) > MAX_REQUEST + MAX_RESULT:
        return "crashed", {}
    return "ok", {f.name: f.read_bytes() for f in made}


class Service(socketserver.ThreadingUnixStreamServer):
    daemon_threads = True
    request_queue_size = 16


def main(path: str) -> None:
    Path(path).unlink(missing_ok=True)  # left over from the last run
    os.umask(0o007)                     # the socket is for this account and its group only
    with Service(path, Request) as service:
        print("Reader ready", file=sys.stderr, flush=True)
        service.serve_forever()


def ask(path: str, files: dict[str, bytes], language: str, max_pages: int, seconds: int) -> tuple[str, dict[str, bytes]]:
    """The application's side. Raises OSError or BadMessage if there is no proper answer."""
    with socket.socket(socket.AF_UNIX, socket.SOCK_STREAM) as s:
        s.settimeout(10)
        s.connect(path)
        s.settimeout(2 * seconds + 30)  # another case may be read first
        wire.send(s, {"language": language, "max_pages": max_pages, "seconds": seconds}, files)
        about, answer = wire.receive(s, MAX_REQUEST + MAX_RESULT)
    return str(about.get("status")), answer


if __name__ == "__main__":
    main(*sys.argv[1:])
