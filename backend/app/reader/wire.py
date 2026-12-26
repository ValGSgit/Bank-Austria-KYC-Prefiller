"""How the application and the reader's container talk: a JSON header with names and sizes, then the bytes.

Neither side trusts the other. Names must fit a pattern without folders, and every size is checked first.
"""

from __future__ import annotations

import json
import re
import socket
from typing import Any

MAX_HEADER, MAX_FILES = 64 * 1024, 2000
NAME = re.compile(r"[0-9a-z-]{1,24}\.[a-z]{1,8}")


class BadMessage(Exception):
    """The other side does not keep to the rules."""


def send(s: socket.socket, about: dict[str, Any], files: dict[str, bytes]) -> None:
    header = json.dumps({"about": about, "files": [[name, len(data)] for name, data in files.items()]}).encode()
    s.sendall(len(header).to_bytes(4, "big") + header)
    for data in files.values():
        s.sendall(data)


def receive(s: socket.socket, max_bytes: int) -> tuple[dict[str, Any], dict[str, bytes]]:
    size = int.from_bytes(_exactly(s, 4), "big")
    if size > MAX_HEADER:
        raise BadMessage("header too long")
    try:
        header = json.loads(_exactly(s, size))
        about, listed = dict(header["about"]), [(str(name), int(length)) for name, length in header["files"]]
    except (ValueError, KeyError, TypeError) as e:
        raise BadMessage("header not readable") from e
    names = {name for name, _ in listed}
    if len(listed) > MAX_FILES or len(names) < len(listed) or not all(NAME.fullmatch(name) for name in names):
        raise BadMessage("file names not accepted")
    if any(length < 0 for _, length in listed) or sum(length for _, length in listed) > max_bytes:
        raise BadMessage("files too large")
    return about, {name: _exactly(s, length) for name, length in listed}


def _exactly(s: socket.socket, count: int) -> bytes:
    received = bytearray()
    while len(received) < count:
        part = s.recv(min(count - len(received), 256 * 1024))
        if not part:
            raise BadMessage("ended early")
        received += part
    return bytes(received)
