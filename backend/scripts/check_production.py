"""Runs production mode with real services and goes through a whole case.

Starts a certified OpenID Connect server (npm: oidc-provider), ClamAV, a c-icap server in front of it, and
both containers from deploy/compose.yaml with their restrictions. Data, keys and people are made up.

    docker build -f deploy/reader.Dockerfile -t kyc-reader . && docker build -f deploy/app.Dockerfile -t kyc-app .
    cd frontend && npm ci && cd ../backend
    python -m scripts.check_production

Needs Docker, Node, and the packages clamav-daemon, c-icap and libc-icap-mod-virus-scan.
"""

from __future__ import annotations

import html
import json
import os
import pwd
import re
import socket
import subprocess
import sys
import tempfile
import time
from collections.abc import Callable
from http.cookies import SimpleCookie
from pathlib import Path
from urllib.parse import urljoin, urlsplit

import httpx

from app.crypto import new_master_key
from app.scan import TEST_FILE, Scanner
from scripts.check_gateway import Checks, free_port

BACKEND = Path(__file__).resolve().parents[1]
DEPLOY, FRONTEND = BACKEND.parent / "deploy", BACKEND.parent / "frontend"
HARMLESS = b"%PDF-1.4\nharmless\n%%EOF\n"


def wait_until(what: str, ready: Callable[[], object], seconds: int = 90) -> None:
    for _ in range(seconds * 2):
        try:
            if ready():
                return
        except (OSError, httpx.HTTPError, RuntimeError):
            pass
        time.sleep(0.5)
    raise RuntimeError(f"{what} did not start")


class Browser:
    """Keeps cookies like a browser that came over HTTPS; the gateway that provides it has its own check."""

    def __init__(self, home: str) -> None:
        self.home, self.cookies = home, {}
        self.http = httpx.Client(headers={"X-KYC": "1"}, timeout=300, trust_env=False)

    def ask(self, method: str, path: str, **more) -> httpx.Response:
        r = self.http.request(method, self.home + path, headers={"Cookie": "; ".join(f"{k}={v}" for k, v in self.cookies.items())}, **more)
        for header in r.headers.get_list("set-cookie"):
            for name, morsel in SimpleCookie(header).items():
                self.cookies[name] = morsel.value
        self.http.cookies.clear()
        return r

    def sign_in(self, account: str) -> httpx.Response:
        """Through the pages of the sign-in server, as a person would."""
        with httpx.Client(follow_redirects=False, timeout=20, trust_env=False) as bank:
            url, form = self.ask("GET", "/api/session/sso").headers["location"], None
            for _ in range(20):
                r = bank.post(url, data=form) if form else bank.get(url)
                form = None
                if r.is_redirect:
                    url = urljoin(url, r.headers["location"])
                    if url.startswith(self.home):
                        parts = urlsplit(url)
                        return self.ask("GET", f"{parts.path}?{parts.query}")
                elif action := re.search(r'action="([^"]+)"', r.text):
                    url = urljoin(url, html.unescape(action[1]))
                    form = {"prompt": "login", "login": account, "password": "x"} if 'name="login"' in r.text else {"prompt": "consent"}
                else:
                    raise RuntimeError(f"Unexpected page: {r.status_code} {r.text[:200]}")
        raise RuntimeError("Sign-in did not end")


def start_scanner(folder: Path, port: int, limit: str = "20M") -> tuple[list[subprocess.Popen], str]:
    """ClamAV that knows only the test file, and an ICAP server that asks it."""
    (folder / "signatures").mkdir()
    (folder / "signatures" / "test.ndb").write_text(f"Eicar-Test-Signature:0:*:{TEST_FILE.hex()}\n")
    door = folder / "clamd"
    account = pwd.getpwuid(os.getuid()).pw_name
    (folder / "clamd.conf").write_text(
        f"DatabaseDirectory {folder}/signatures\nLocalSocket {door}\nForeground yes\nUser {account}\nLogFile {folder}/clamd.log\n")
    (folder / "c-icap.conf").write_text(f"""
PidFile {folder}/c-icap.pid
CommandsSocket {folder}/c-icap.ctl
Port 127.0.0.1:{port}
User {account}
TmpDir {folder}
ServerLog {folder}/c-icap.log
AccessLog {folder}/c-icap-access.log
ModulesDir /usr/lib/x86_64-linux-gnu/c_icap
ServicesDir /usr/lib/x86_64-linux-gnu/c_icap
TemplateDir /usr/share/c_icap/templates/
LoadMagicFile /etc/c-icap/c-icap.magic
Module common clamd_mod.so
clamd_mod.ClamdSocket {door}
Service avscan virus_scan.so
virus_scan.ScanFileTypes TEXT DATA EXECUTABLE ARCHIVE DOCUMENT
virus_scan.MaxObjectSize {limit}
virus_scan.DefaultEngine clamd
""")
    processes = [subprocess.Popen(["clamd", "-c", str(folder / "clamd.conf")], stdout=subprocess.DEVNULL)]
    wait_until("ClamAV", door.exists)
    processes.append(subprocess.Popen(["c-icap", "-N", "-f", str(folder / "c-icap.conf")], stdout=subprocess.DEVNULL))
    return processes, f"clamd:{door}"


def check_containers(check: Checks, compose: list[str]) -> None:
    def inside(service: str, code: str) -> str:
        r = subprocess.run([*compose, "exec", "-T", service, "python", "-c", code], capture_output=True, text=True, timeout=60)
        return (r.stdout + r.stderr).strip()

    print("Containers")
    check("the reader has no network at all", inside("reader", "import socket; print([n for _, n in socket.if_nameindex()])") == "['lo']")
    for service in ("reader", "app"):
        check(f"{service}: not an administrator, no privileges", inside(
            service, "import os; s = dict(l.split(':', 1) for l in open('/proc/self/status')); "
            "print(os.getuid() > 0, int(s['CapEff'], 16) == 0, s['NoNewPrivs'].strip() == '1')") == "True True True")
        check(f"{service}: its files cannot be changed", "Read-only file system" in inside(service, "open('/srv/app/x', 'w')"))
    check("the reader finds no key, database or settings", inside(
        "reader", "import os; print([k for k in os.environ if 'KYC' in k], os.path.exists('/srv/app/settings.py'), os.path.exists('/data'))")
        == "[] False False")
    names = subprocess.run([*compose, "ps", "-q", "reader"], capture_output=True, text=True).stdout.split()
    limits = json.loads(subprocess.run(["docker", "inspect", *names], capture_output=True, text=True).stdout)[0]["HostConfig"]
    check("the reader's memory, processor and processes are limited", limits["Memory"] == 4 * 1024**3 and limits["NanoCpus"] == 2 * 10**9
          and limits["PidsLimit"] == 200, "4 GB, 2 cores, 200 processes")


def check_case(check: Checks, home: str) -> None:
    print("Sign-in and roles")
    vera, paul, anna, nick = (Browser(home) for _ in range(4))
    check("without sign-in nothing is readable", vera.ask("GET", "/api/cases").status_code == 401)
    check("the password sign-in is gone", vera.ask("POST", "/api/session", json={"user": "x", "password": "x"}).status_code == 404)
    check("a reviewer gets in through the bank's server", vera.sign_in("reviewer.vera").headers["location"] == "/")
    about = vera.ask("GET", "/api/session").json()
    check("name and role come from the bank", about["user"] == "vera Test (reviewer.vera)" and about["roles"] == ["reviewer"], about["user"])
    check("somebody without a role is refused", nick.sign_in("nobody.nick").headers["location"] == "/sign-in?problem=role")
    paul.sign_in("approver.paul")
    anna.sign_in("auditor.anna")

    print("A case")
    r = vera.ask("POST", "/api/cases", files=[("files", ("passport.txt", TEST_FILE, "text/plain"))])
    check("the virus test file is stopped", r.status_code == 422 and "virus scanner" in r.text and vera.ask("GET", "/api/cases").json() == [])
    scans = [("files", (f.name, f.read_bytes(), "image/jpeg")) for f in sorted((BACKEND / "samples" / "kyc-0142-scan").glob("*.jpg"))]
    started = time.time()
    r = vera.ask("POST", "/api/cases", files=scans)
    case = r.json()
    check("three scans are read in the container", r.status_code == 201 and case["fields"][0]["value"] == "Anna Maria Huber", f"{time.time() - started:.1f} s")
    path = f"/api/cases/{case['id']}"
    r = vera.ask("POST", "/api/cases", files=[("files", ("broken.pdf", b"%PDF-1.7\nbroken", "application/pdf"))])
    check("a damaged file is refused with a reason", r.status_code == 422, r.json()["detail"]["message"])
    for f in case["fields"]:
        if f["status"] in ("flagged", "missing"):
            change = {"checked": True} if f["status"] == "flagged" else {"value": {"pep": "No"}.get(f["id"], "Salary")}
            vera.ask("PATCH", f"{path}/fields/{f['id']}", json=change)
    check("a reviewer cannot approve", vera.ask("POST", f"{path}/approve").status_code == 403)
    check("an auditor can read, but not approve", anna.ask("GET", path).status_code == 200 and anna.ask("POST", f"{path}/approve").status_code == 403)
    check("an approver approves", paul.ask("POST", f"{path}/approve").status_code == 200)
    check("the Word form is downloaded", paul.ask("GET", f"{path}/export.docx").content[:2] == b"PK")
    listed = vera.ask("GET", "/api/cases").json()[0]
    check("the day of deletion is known", bool(listed["delete_on"]), listed["delete_on"][:10])
    left = vera.ask("DELETE", "/api/session").json()["continue_at"]
    check("signing out ends the session here and leads to the bank's", vera.ask("GET", "/api/cases").status_code == 401 and "/session/end?" in left)


def check_records(check: Checks, compose: list[str]) -> None:
    def script(*command: str) -> tuple[int, str]:
        r = subprocess.run([*compose, "exec", "-T", "app", "python", *command], capture_output=True, text=True, timeout=120)
        return r.returncode, (r.stdout + r.stderr).strip()

    print("Records")
    code, said = script("-m", "scripts.check_audit", "/anchors/checkpoints.log")
    check("data and checkpoints agree", code == 0, said)
    code, said = script("-m", "scripts.backup", "/tmp")
    check("a backup is made and opens", code == 0, said)
    rewrite = ("from app.store import open_store\nstore = open_store(only_look=True)\n"
               "with store.edit('KYC-0142') as c: c.fields[0].value = 'Somebody Else'")
    script("-c", rewrite)
    code, said = script("-m", "scripts.check_audit", "/anchors/checkpoints.log")
    check("a value changed by somebody with server and key is found", code == 1 and "content is not the one" in said)


def main() -> int:
    check, processes = Checks(), []
    ports = {name: free_port() for name in ("app", "bank", "icap")}
    home, issuer = f"http://localhost:{ports['app']}", f"http://localhost:{ports['bank']}"
    with tempfile.TemporaryDirectory() as tmp:
        folder = Path(tmp)
        env = {
            "KYC_MASTER_KEY": new_master_key(), "KYC_DEPLOYMENT": "production-check", "KYC_PUBLIC_URL": home, "KYC_SSO_ISSUER": issuer,
            "KYC_SSO_CLIENT_ID": "kyc", "KYC_SSO_CLIENT_SECRET": "a secret for this check only", "KYC_FOUR_EYES": "1",
            "KYC_SCANNER": f"icap://127.0.0.1:{ports['icap']}/avscan", "KYC_KEEP_EXPORTED_DAYS": "30", "KYC_KEEP_OPEN_DAYS": "90"}
        # As in compose.yaml, except that the application can reach the test services on this machine.
        change = {"services": {"app": {"network_mode": "host", "environment": env, "command": [
            "uvicorn", "app.main:app", "--host", "127.0.0.1", "--port", str(ports["app"]), "--no-access-log", "--log-level", "warning"]}}}
        text = json.dumps(change)[:-3] + ', "env_file": !reset [], "ports": !reset []}}}'
        (folder / "test.yaml").write_text(text)
        compose = ["docker", "compose", "-p", "kyc-check", "-f", str(DEPLOY / "compose.yaml"), "-f", str(folder / "test.yaml")]
        try:
            command = ["node", "tools/sign-in-server.mjs", str(ports["bank"]), f"{home}/api/session/sso/callback", "kyc", env["KYC_SSO_CLIENT_SECRET"]]
            processes.append(subprocess.Popen(command, cwd=FRONTEND, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL))
            started, clamd = start_scanner(folder, ports["icap"])
            processes += started
            wait_until("The sign-in server", lambda: httpx.get(f"{issuer}/.well-known/openid-configuration", trust_env=False).is_success)
            wait_until("The ICAP server", lambda: socket.create_connection(("127.0.0.1", ports["icap"]), 1).close() is None)

            print("Virus scanner")
            for name, address in {"ClamAV directly": clamd, "ICAP": env["KYC_SCANNER"]}.items():
                scanner = Scanner(address)
                large = HARMLESS + os.urandom(9 * 1024 * 1024)
                check(f"{name}: finds the test file, lets harmless ones through", bool(scanner.threat(TEST_FILE)) and scanner.threat(HARMLESS) is None
                      and scanner.threat(large) is None, scanner.threat(TEST_FILE))
                check(f"{name}: finds it at the end of a large file", bool(scanner.threat(large + TEST_FILE)))

            subprocess.run([*compose, "up", "-d", "--no-build", "--wait"], check=True, capture_output=True)
            wait_until("The application", lambda: httpx.get(f"{home}/api/session/method", trust_env=False).json()["sso"])
            check_containers(check, compose)
            check_case(check, home)
            check_records(check, compose)
        except (RuntimeError, subprocess.CalledProcessError) as e:
            check(str(e), False)
            print(subprocess.run([*compose, "logs", "--tail", "40"], capture_output=True, text=True).stdout, getattr(e, "stderr", ""))
        finally:
            subprocess.run([*compose, "down", "-v", "-t", "2"], capture_output=True)
            for p in processes:
                p.terminate()
                p.wait(10)
    print("\nAll checks passed." if not check.failed else f"\n{check.failed} checks failed.")
    return 1 if check.failed else 0


if __name__ == "__main__":
    sys.exit(main())
