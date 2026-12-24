"""Asks a server whether it supports the post-quantum key exchange X25519MLKEM768 (RFC 10024).

    python -m scripts.check_tls kyc.bank.example[:443]

Offers TLS 1.3 with that one key exchange and nothing else. A server that knows it
asks to go on with it; any other server has to refuse. Only the greeting is
exchanged, no data. Needs no particular OpenSSL version on this machine.
Exit code: 0 supported, 1 not supported, 2 could not tell.

This checks the key exchange, which protects recorded traffic against later
decryption. It does not check the certificate.
"""

from __future__ import annotations

import os
import socket
import struct
import sys

GROUP = 0x11EC  # X25519MLKEM768
SUITES = (0x1301, 0x1302, 0x1303)
SIGNATURES = (0x0403, 0x0503, 0x0603, 0x0804, 0x0805, 0x0806, 0x0807, 0x0401, 0x0501, 0x0601, 0x0904, 0x0905, 0x0906)
ALERTS = {40: "handshake failure", 47: "illegal parameter", 70: "TLS 1.3 not supported", 80: "internal error", 112: "unknown host name"}


class Unclear(Exception):
    pass


def _u16s(values) -> bytes:
    packed = b"".join(struct.pack("!H", v) for v in values)
    return struct.pack("!H", len(packed)) + packed


def client_hello(host: str) -> bytes:
    def extension(kind: int, body: bytes) -> bytes:
        return struct.pack("!HH", kind, len(body)) + body

    extensions = extension(43, b"\x02\x03\x04") + extension(10, _u16s([GROUP])) + extension(13, _u16s(SIGNATURES)) + extension(51, b"\x00\x00")
    if any(c.isalpha() for c in host) and ":" not in host:
        name = host.encode("idna")
        extensions += extension(0, struct.pack("!HBH", len(name) + 3, 0, len(name)) + name)
    body = b"\x03\x03" + os.urandom(32) + b"\x20" + os.urandom(32) + _u16s(SUITES) + b"\x01\x00" + struct.pack("!H", len(extensions)) + extensions
    message = b"\x01" + struct.pack("!I", len(body))[1:] + body
    return b"\x16\x03\x01" + struct.pack("!H", len(message)) + message


def chosen_group(kind: int, payload: bytes) -> int | None:
    """The key exchange named in the server's first message, or None if it refused."""
    if kind == 21 and len(payload) == 2:
        if payload[1] in (40, 47, 70, 71, 80):  # what servers send when nothing offered fits
            return None
        raise Unclear(f"the server answered with an alert: {ALERTS.get(payload[1], payload[1])}")
    try:
        if kind != 22 or payload[0] != 2:
            raise Unclear("the answer is not a TLS greeting")
        at = 4 + 2 + 32
        at += 1 + payload[at] + 2 + 1
        end = at + 2 + struct.unpack_from("!H", payload, at)[0]
        at += 2
        while at < end:
            extension, size = struct.unpack_from("!HH", payload, at)
            if extension == 51:
                return struct.unpack_from("!H", payload, at + 4)[0]
            at += 4 + size
    except (IndexError, struct.error) as e:
        raise Unclear("the answer is damaged") from e
    return None  # an older TLS version


def supports_post_quantum(host: str, port: int = 443, timeout: float = 10) -> bool:
    try:
        with socket.create_connection((host, port), timeout) as connection:
            connection.sendall(client_hello(host))
            stream = connection.makefile("rb")
            header = stream.read(5)
            if len(header) < 5:
                raise Unclear("the server closed the connection without an answer")
            payload = stream.read(struct.unpack("!H", header[3:])[0])
    except OSError as e:
        raise Unclear(f"no connection: {e}") from e
    return chosen_group(header[0], payload) == GROUP


def main(target: str) -> int:
    host, _, port = target.partition(":")
    if not host or (port and not port.isdigit()):
        print(__doc__)
        return 2
    try:
        supported = supports_post_quantum(host, int(port or 443))
    except (Unclear, UnicodeError, OverflowError) as e:
        print(f"Could not tell: {e}")
        return 2
    print(f"{target}: post-quantum key exchange (X25519MLKEM768) is {'supported' if supported else 'NOT supported'}")
    return 0 if supported else 1


if __name__ == "__main__":
    sys.exit(main(sys.argv[1] if len(sys.argv) == 2 else ""))
