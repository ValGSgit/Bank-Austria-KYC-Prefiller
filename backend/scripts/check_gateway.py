"""Runs the whole application behind the example gateway and checks the connection end to end.

Starts the service in pilot mode with a throwaway key, database and certificate, puts the
gateway from deploy/nginx.conf in front, then goes through sign-in, upload, review,
approval and download over TLS with the post-quantum key exchange.

    python -m scripts.check_gateway [--nginx PATH] [--openssl PATH] [--curl PATH]

All three programs need OpenSSL 3.5 or newer. Build the frontend first (npm run build).
"""

from __future__ import annotations

import argparse
import datetime
import grp
import json
import os
import pwd
import re
import signal
import socket
import subprocess
import sys
import tempfile
import time
from pathlib import Path

from cryptography import x509
from cryptography.hazmat.primitives import hashes, serialization
from cryptography.hazmat.primitives.asymmetric import ec

from scripts.check_tls import supports_post_quantum

BACKEND = Path(__file__).resolve().parents[1]
ROOT = BACKEND.parent
HYBRID, PASSWORD, USER = "X25519MLKEM768", "a long test password", "Test User"


def free_port() -> int:
    with socket.create_server(("127.0.0.1", 0)) as s:
        return s.getsockname()[1]


def certificate(folder: Path) -> None:
    key = ec.generate_private_key(ec.SECP256R1())
    name, now = x509.Name([x509.NameAttribute(x509.NameOID.COMMON_NAME, "localhost")]), datetime.datetime.now(datetime.timezone.utc)
    cert = (x509.CertificateBuilder().subject_name(name).issuer_name(name).public_key(key.public_key()).serial_number(x509.random_serial_number())
            .not_valid_before(now).not_valid_after(now + datetime.timedelta(days=1))
            .add_extension(x509.SubjectAlternativeName([x509.DNSName("localhost")]), False).sign(key, hashes.SHA256()))
    (folder / "server.pem").write_bytes(cert.public_bytes(serialization.Encoding.PEM))
    (folder / "server.key").write_bytes(
        key.private_bytes(serialization.Encoding.PEM, serialization.PrivateFormat.PKCS8, serialization.NoEncryption()))


def nginx_config(folder: Path, port: int, app_port: int) -> Path:
    """The example as it is in the repository; only names, paths and ports are replaced."""
    text = (ROOT / "deploy" / "nginx.conf").read_text()
    for old, new in {"listen 443 ssl": f"listen 127.0.0.1:{port} ssl", "kyc.bank.example": "localhost", "/etc/ssl/kyc": str(folder),
                     "/srv/kyc/frontend": str(ROOT / "frontend" / "dist"), "127.0.0.1:8000": f"127.0.0.1:{app_port}"}.items():
        assert old in text, old
        text = text.replace(old, new)
    types = "types { text/html html; text/css css; text/javascript js; font/woff2 woff2; }"
    temp = "\n".join(f"{k}_temp_path {folder}/{k};" for k in ("client_body", "proxy", "fastcgi", "uwsgi", "scgi"))
    owner = f"user {pwd.getpwuid(os.getuid()).pw_name} {grp.getgrgid(os.getgid()).gr_name}; " if os.getuid() == 0 else ""
    path = folder / "nginx.conf"
    path.write_text(f"{owner}daemon off; worker_processes 1; pid {folder}/pid; error_log {folder}/error.log;\nevents {{}}\nhttp {{ {types} {temp}\n{text} }}\n")
    return path


class Checks:
    failed = 0

    def __call__(self, what: str, ok: bool, detail: object = "") -> None:
        self.failed += not ok
        print(f"  {'ok  ' if ok else 'FAIL'}  {what}{f'  ({detail})' if detail != '' else ''}")


def checks_run(url: str, port: int, folder: Path, openssl: str, curl: str) -> int:
    check = Checks()

    def handshake(*options: str) -> str:
        r = subprocess.run([openssl, "s_client", "-connect", f"localhost:{port}", "-servername", "localhost", "-CAfile", str(folder / "server.pem"), "-verify_return_error", *options],
                           input="", capture_output=True, text=True, timeout=20)
        return r.stdout + r.stderr

    def fetch(path: str, *options: str) -> tuple[int, bytes, str]:
        head, body = folder / "head", folder / "body"
        body.write_bytes(b"")
        r = subprocess.run([curl, "-sS", "--cacert", str(folder / "server.pem"), "--curves", HYBRID, "-b", str(folder / "jar"), "-c", str(folder / "jar"),
                            "-H", "X-KYC: 1", "-D", str(head), "-o", str(body), "-w", "%{http_code}", *options, url + path],
                           capture_output=True, text=True, timeout=240)
        return int(r.stdout or 0), body.read_bytes(), head.read_text() if head.exists() else ""

    def send(method: str, path: str, data: dict | None = None):
        extra = ["-H", "Content-Type: application/json", "-d", json.dumps(data)] if data is not None else []
        status, body, _ = fetch(path, "-X", method, *extra)
        return status, json.loads(body) if body[:1] in (b"{", b"[") else body

    print("Connection")
    check("scripts.check_tls finds the post-quantum exchange", supports_post_quantum("localhost", port))
    said = handshake("-groups", HYBRID)
    check("a client that offers only the hybrid exchange gets through", "New, TLSv1.3, Cipher is TLS_" in said, HYBRID)
    check("certificate is accepted", "Verify return code: 0" in said and "BEGIN CERTIFICATE" in said)
    for what, options in {"a client without post-quantum support is refused": ("-groups", "X25519:P-256"), "TLS 1.2 is refused": ("-tls1_2",)}.items():
        check(what, "Cipher is (NONE)" in handshake(*options))

    print("Page")
    status, body, head = fetch("/")
    check("the review screen is delivered", status == 200 and b'id="app"' in body)
    for h in ("strict-transport-security", "frame-ancestors 'none'", "nosniff"):
        check(f"protective header: {h}", h in head.lower())
    check("server version is not shown", not re.search(r"server: \S+/\d", head.lower()))

    print("Work through a case")
    check("without sign-in nothing is readable", send("GET", "/api/cases")[0] == 401)
    check("sign-in works", send("POST", "/api/session", {"user": USER, "password": PASSWORD})[0] == 200)
    scans = sorted((BACKEND / "samples" / "kyc-0142-scan").glob("*.jpg"))
    started = time.time()
    status, body, _ = fetch("/api/cases", *[o for f in scans for o in ("-F", f"files=@{f}")])
    case = json.loads(body)
    check("three scans are uploaded and read", status == 201 and case["fields"][0]["value"] == "Anna Maria Huber", f"{time.time() - started:.1f} s")
    path = f"/api/cases/{case['id']}"
    check("a page image comes back", fetch(f"{path}/documents/0/pages/1")[1][:3] == b"\xff\xd8\xff")
    check("approval with open fields is refused", send("POST", f"{path}/approve")[0] == 409)
    for field, change in {"address": {"checked": True}, "occupation": {"checked": True}, "source_funds": {"value": "Salary"}, "pep": {"value": "No"}}.items():
        status, _ = send("PATCH", f"{path}/fields/{field}", change)
        check(f"review: {field}", status == 200)
    check("approval works", send("POST", f"{path}/approve")[0] == 200)
    status, body, _ = fetch(f"{path}/export.docx")
    check("the Word form is downloaded", status == 200 and body[:2] == b"PK", f"{len(body)} bytes")

    print("Limits")
    big = folder / "big.pdf"
    big.write_bytes(b"%PDF-" + bytes(33 * 1024 * 1024))
    check("an oversized upload is refused", fetch("/api/cases", "-F", f"files=@{big}")[0] == 413)
    codes = [send("POST", "/api/session", {"user": f"Nobody {n}", "password": "x"})[0] for n in range(16)]
    # The application locks one name after five tries; the gateway has to stop trying many names.
    check("trying many names is slowed down", 429 in codes, f"after {codes.index(429)} tries" if 429 in codes else "16 tries went through")
    return check.failed


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    for tool in ("nginx", "openssl", "curl"):
        parser.add_argument(f"--{tool}", default=tool)
    parser.add_argument("--config", help="another gateway: a shell command with {folder}, {port} and {app}")
    parser.add_argument("--hold", type=int, default=0, help="keep everything running this many seconds, to look at it in a browser")
    args = parser.parse_args()
    sys.path.insert(0, str(BACKEND))
    from app.auth import hash_password
    from app.crypto import new_master_key

    processes = []
    with tempfile.TemporaryDirectory() as tmp:
        folder, port, app_port = Path(tmp), free_port(), free_port()
        os.chmod(folder, 0o755)
        certificate(folder)
        env = {**os.environ, "KYC_MODE": "pilot", "KYC_DEPLOYMENT": "gateway-check", "KYC_DATABASE": str(folder / "kyc.db"), "KYC_MASTER_KEY": new_master_key()}
        subprocess.run([sys.executable, "-c", "import sys; from app.store import open_store; open_store().set_password(sys.argv[1], sys.argv[2])",
                        USER, hash_password(PASSWORD)], cwd=BACKEND, env=env, check=True)
        try:
            processes.append(subprocess.Popen([sys.executable, "-m", "uvicorn", "app.main:app", "--port", str(app_port), "--no-access-log", "--log-level", "warning"],
                                              cwd=BACKEND, env=env, start_new_session=True))
            if args.config:
                command = ["sh", "-c", args.config.format(folder=folder, port=port, app=app_port)]
            else:
                command = [args.nginx, "-e", str(folder / "error.log"), "-p", str(folder), "-c", str(nginx_config(folder, port, app_port))]
            processes.append(subprocess.Popen(command, start_new_session=True))
            for p in (app_port, port):
                for _ in range(100):
                    try:
                        socket.create_connection(("127.0.0.1", p), 1).close()
                        break
                    except OSError:
                        time.sleep(0.2)
            failed = checks_run(f"https://localhost:{port}", port, folder, args.openssl, args.curl)
            if args.hold:
                print(f"\nhttps://localhost:{port}  user: {USER}  password: {PASSWORD}", flush=True)
                for p in processes:
                    print("memory of process", p.pid, (re.search(r"VmRSS:\s+(.+)", Path(f"/proc/{p.pid}/status").read_text()) or ["", "?"])[1], flush=True)
                time.sleep(args.hold)
        finally:
            for p in processes:
                if p.poll() is None:
                    os.killpg(p.pid, signal.SIGTERM)
                    p.wait(10)
    print("\nAll checks passed." if not failed else f"\n{failed} checks failed.")
    return 1 if failed else 0


if __name__ == "__main__":
    sys.exit(main())
