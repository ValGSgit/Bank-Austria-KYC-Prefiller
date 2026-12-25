"""Every upload goes through the bank's virus scanner before anything opens it.

Two ways to reach a scanner:
- icaps://host[:port]/service  ICAP (RFC 3507) over TLS, spoken by most commercial scanners
- clamd:/path/to/socket        ClamAV on the same machine

Unencrypted icap:// is accepted on this machine only, because the documents themselves are sent.
If the scanner does not answer, or not clearly, the upload is refused.
"""

from __future__ import annotations

import contextlib
import io
import logging
import os
import re
import socket
import ssl
import threading
import zipfile
from urllib.parse import urlsplit

log = logging.getLogger("kyc.scan")

TIMEOUT = 60
CHUNK = 256 * 1024
# The harmless test file every scanner knows. Kept in two parts, so scanners do not report this source file.
TEST_FILE = b"X5O!P%@AP[4\\PZX54(P^)7CC)7}$" + b"EICAR-STANDARD-ANTIVIRUS-TEST-FILE!$H+H*"


class ScannerUnavailable(Exception):
    """No clear answer. The document must not be accepted."""


class Scanner:
    """`threat` returns the name of what was found, or None if the document is clean."""

    def __init__(self, address: str) -> None:
        parts = urlsplit(address)
        self._parts = parts
        if parts.scheme == "clamd" and parts.path and not parts.netloc:
            self._ask = self._clamd
        elif parts.scheme in ("icap", "icaps") and parts.hostname and parts.path.strip("/"):
            if parts.scheme == "icap" and parts.hostname not in ("127.0.0.1", "localhost", "::1"):
                raise ValueError("Documents may not cross the network unencrypted. Use icaps:// for the scanner.")
            self._ask = self._icap
        else:
            raise ValueError("KYC_SCANNER must look like icaps://host/service or clamd:/path/to/socket")

    def threat(self, data: bytes) -> str | None:
        try:
            return self._ask(data)
        except (OSError, ValueError) as e:
            raise ScannerUnavailable(f"{type(e).__name__}: {e}") from e

    def check(self, largest: int) -> None:
        """Run at the start: a scanner that lets the test file through, or stops everything, is set up wrongly.

        Some scanners let files above a limit of their own through and call them clean. So the test
        file is also sent inside an archive as large as the largest document this application accepts.
        """
        if self.threat(TEST_FILE) is None:
            raise ScannerUnavailable("The scanner did not recognise the test file. Check which file types it scans.")
        if self.threat(_large_test_file(largest)) is None:
            raise ScannerUnavailable(f"The scanner misses the test file in an archive of {largest} bytes. Raise its size limit and let it scan archives.")
        for size in (100, largest // 2):
            if found := self.threat(b"%PDF-1.4\n" + b"harmless\n" * (size // 9) + b"%%EOF\n"):
                raise ScannerUnavailable(f"The scanner stopped a harmless file: {found}")

    # --- ClamAV ----------------------------------------------------------------

    def _clamd(self, data: bytes) -> str | None:
        with socket.socket(socket.AF_UNIX, socket.SOCK_STREAM) as s:
            s.settimeout(TIMEOUT)
            s.connect(self._parts.path)
            s.sendall(b"zINSTREAM\0")
            for i in range(0, len(data), CHUNK):
                part = data[i:i + CHUNK]
                s.sendall(len(part).to_bytes(4, "big") + part)
            s.sendall(bytes(4))
            answer = _read(s, b"\0").rstrip(b"\0").decode("utf-8", "replace")
        if answer == "stream: OK":
            return None
        if match := re.fullmatch(r"stream: (.+) FOUND", answer):
            return match[1][:120]
        raise ScannerUnavailable(f"ClamAV answered: {answer[:120]}")

    # --- ICAP --------------------------------------------------------------------

    def _connect(self) -> socket.socket:
        host = self._parts.hostname or ""
        secure = self._parts.scheme == "icaps"
        plain = socket.create_connection((host, self._parts.port or (11344 if secure else 1344)), TIMEOUT)
        return ssl.create_default_context().wrap_socket(plain, server_hostname=host) if secure else plain

    def _icap(self, data: bytes) -> str | None:
        """The document is presented as the answer to a web request, which is what these scanners expect."""
        request = b"GET http://upload.invalid/document HTTP/1.1\r\nHost: upload.invalid\r\n\r\n"
        answer = f"HTTP/1.1 200 OK\r\nContent-Type: application/octet-stream\r\nContent-Length: {len(data)}\r\n\r\n".encode()
        host = self._parts.netloc.rpartition("@")[2]
        order = (f"RESPMOD {self._parts.scheme}://{host}{self._parts.path} ICAP/1.0\r\nHost: {host}\r\nAllow: 204\r\nConnection: close\r\n"
                f"Encapsulated: req-hdr=0, res-hdr={len(request)}, res-body={len(request) + len(answer)}\r\n\r\n").encode()
        with self._connect() as s:
            # Some servers start to answer before they have everything, so sending must not wait for reading.
            message = order + request + answer + b"%x\r\n" % len(data) + data + b"\r\n0\r\n\r\n"
            threading.Thread(target=_send, args=(s, message), daemon=True).start()
            received = _read(s, b"\r\n\r\n")
            head, _, rest = received.partition(b"\r\n\r\n")
            reply = head.decode("latin-1")
            status = re.match(r"ICAP/1\.0 (\d{3})", reply)
            if status and status[1] == "204":  # "nothing to change"
                return None
            sent_back = _document(s, rest, reply, len(data)) if status and status[1] == "200" else None
        if sent_back == data:  # some servers return the document itself instead of saying "nothing to change"
            return None
        if status and status[1] == "200":  # the document was replaced with something else
            named = re.search(r"^X-(?:Infection-Found|Virus-ID|Virus-Name):\s*(.+?)\s*$", reply, re.M | re.I)
            threat = named[1] if named else "stopped by the scanner"
            return (re.search(r"Threat=([^;]+)", threat) or [threat, threat])[1][:120]
        raise ScannerUnavailable(f"The scanner answered: {reply[:60]!r}")


def _send(s: socket.socket, message: bytes) -> None:
    with contextlib.suppress(OSError):  # shows as a missing answer
        s.sendall(message)


def _large_test_file(size: int) -> bytes:
    file = io.BytesIO()
    with zipfile.ZipFile(file, "w") as z:
        z.writestr("filling", os.urandom(max(0, size - len(TEST_FILE) - 300)))
        z.writestr("test.com", TEST_FILE)
    return file.getvalue()


def _document(s: socket.socket, received: bytes, head: str, expected: int) -> bytes | None:
    """The document inside an ICAP answer, or None if there is none or it is much larger than the one that was sent."""
    place = re.search(r"^Encapsulated:.*\bres-body=(\d+)", head, re.M | re.I)
    if not place:
        return None
    data = bytearray(received)
    while part := s.recv(CHUNK):
        data += part
        if len(data) > 2 * expected + 1024 * 1024:
            return None
    document, at = bytearray(), int(place[1])
    while size := int(data[at:data.index(b"\r\n", at)].split(b";")[0], 16):  # sent in pieces, each with its length in front
        at = data.index(b"\r\n", at) + 2
        document += data[at:at + size]
        at += size + 2
    return bytes(document)


def _read(s: socket.socket, end: bytes) -> bytes:
    received = b""
    while end not in received:
        part = s.recv(4096)
        if not part or len(received) > 64 * 1024:
            raise ScannerUnavailable("The scanner ended the connection early")
        received += part
    return received
