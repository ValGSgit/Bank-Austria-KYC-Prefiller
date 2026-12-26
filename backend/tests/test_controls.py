"""Roles, single sign-on, virus scan, the reader as a service, deletion, checkpoints and backups."""

import base64
import json
import socket
import threading
import time
from datetime import UTC, datetime, timedelta
from urllib.parse import parse_qs, urlsplit

import httpx
import jwt
import pytest
from cryptography.hazmat.primitives.asymmetric import ec, rsa
from fastapi.testclient import TestClient

from app import anchors, auth, retention, scan, settings
from app.crypto import Vault, new_master_key
from app.main import app
from app.models import AuditEntry, Case
from app.pipeline.read import ReaderUnavailable, read_documents
from app.reader import service, wire
from app.roles import APPROVER, AUDITOR, REVIEWER, Person
from app.routes import cases as case_routes
from app.routes import session as session_routes
from app.sso import SignInFailed, SingleSignOn
from app.state import store
from app.store import CaseStore, open_store
from scripts import backup
from scripts.check_audit import compare, read_lines
from scripts.make_samples import form_pdf

KEY, HEADERS = new_master_key(), {"X-KYC": "1"}
TEXT = {"files": ("passport.txt", b"Reisepass\nName: Vera Muster\n", "text/plain")}


def signed_in(monkeypatch, *roles, name="Vera"):
    monkeypatch.setattr(settings, "MODE", "pilot")
    client = TestClient(app, base_url="https://testserver", headers=HEADERS)
    client.cookies.set(auth.COOKIE, auth.sessions.open(Person(name, frozenset(roles))))
    return client


# --- roles ---

@pytest.mark.parametrize("role,upload,edit,approve,export", [
    (REVIEWER, 201, 200, 403, 409), (APPROVER, 403, 403, 409, 409), (AUDITOR, 403, 403, 403, 403)])
def test_each_role_can_do_its_part_only(monkeypatch, role, upload, edit, approve, export):
    client = signed_in(monkeypatch, role)
    assert client.get("/api/cases/KYC-0142").status_code == 200
    assert client.post("/api/cases", files=TEXT).status_code == upload
    assert client.patch("/api/cases/KYC-0142/fields/pep", json={"value": "No"}).status_code == edit
    assert client.post("/api/cases/KYC-0142/approve").status_code == approve  # 409: allowed, but fields are open
    assert client.get("/api/cases/KYC-0142/export").status_code == export


def test_four_eyes(monkeypatch):
    monkeypatch.setattr(settings, "FOUR_EYES", True)
    vera = signed_in(monkeypatch, REVIEWER, APPROVER)
    case = vera.get("/api/cases/KYC-0142").json()
    for f in case["fields"]:
        if f["status"] in ("flagged", "missing"):
            change = {"checked": True} if f["status"] == "flagged" else {"value": {"pep": "No"}.get(f["id"], "Salary")}
            assert vera.patch(f"/api/cases/KYC-0142/fields/{f['id']}", json=change).status_code == 200, f["id"]
    refused = vera.post("/api/cases/KYC-0142/approve")
    assert refused.status_code == 409 and "Someone else" in refused.json()["detail"]
    assert signed_in(monkeypatch, APPROVER, name="Paul").post("/api/cases/KYC-0142/approve").status_code == 200


# --- single sign-on, against a small sign-in server ---

RSA_KEY, OTHER_KEY = (rsa.generate_private_key(65537, 2048) for _ in range(2))
ISSUER = "https://login.bank.example"


class Bank:
    """Plays the bank's server. `change` lets a test tamper with the token."""

    def __init__(self):
        self.nonce, self.keys, self.lookups, self.change, self.key, self.header = "", {"k1": RSA_KEY}, 0, {}, RSA_KEY, {"kid": "k1"}
        self.algorithm = "RS256"

    def __call__(self, request: httpx.Request) -> httpx.Response:
        path = request.url.path
        if path.endswith("openid-configuration"):
            return httpx.Response(200, json={"issuer": ISSUER, "authorization_endpoint": f"{ISSUER}/authorize", "token_endpoint": f"{ISSUER}/token",
                                             "jwks_uri": f"{ISSUER}/keys", "end_session_endpoint": f"{ISSUER}/bye"})
        if path == "/keys":
            self.lookups += 1
            keys = [json.loads(jwt.algorithms.RSAAlgorithm.to_jwk(k.public_key())) | {"kid": i} for i, k in self.keys.items()]
            return httpx.Response(200, json={"keys": keys})
        sent = parse_qs(request.content.decode())
        assert request.headers["authorization"] == "Basic " + base64.b64encode(b"kyc:secret").decode() and len(sent["code_verifier"][0]) >= 43
        now = int(time.time())
        claims = {"iss": ISSUER, "aud": "kyc", "sub": "42", "iat": now, "exp": now + 300, "nonce": self.nonce, "name": "Vera Muster",
                  "preferred_username": "v.muster", "roles": ["kyc-reviewer", "something else"]} | self.change
        return httpx.Response(200, json={"id_token": jwt.encode(claims, self.key, self.algorithm, headers=self.header)})


@pytest.fixture
def bank(monkeypatch):
    server = Bank()
    sso = SingleSignOn(ISSUER, "kyc", "secret", "https://testserver", "roles", settings.SSO_ROLES)
    sso._http = httpx.Client(transport=httpx.MockTransport(server))
    monkeypatch.setattr(session_routes, "sso", sso)
    monkeypatch.setattr(settings, "MODE", "production")
    server.client = TestClient(app, base_url="https://testserver", headers=HEADERS, follow_redirects=False)
    server.sso = sso
    return server


def go(bank, target="/cases/KYC-0142"):
    """Start, come back from the bank with a code, and return the application's answer."""
    away = bank.client.get("/api/session/sso", params={"target": target})
    asked = parse_qs(urlsplit(away.headers["location"]).query)
    assert away.status_code == 303 and away.headers["location"].startswith(f"{ISSUER}/authorize?") and asked["code_challenge_method"] == ["S256"]
    bank.nonce = bank.nonce or asked["nonce"][0]
    return bank.client.get("/api/session/sso/callback", params={"state": asked["state"][0], "code": "c"})


def test_sign_in_with_the_bank(bank):
    back = go(bank)
    assert back.status_code == 303 and back.headers["location"] == "/cases/KYC-0142"
    assert bank.client.get("/api/session").json() == {"user": "Vera Muster (v.muster)", "roles": ["reviewer"], "mode": "production"}
    assert bank.client.post("/api/session", json={"user": "Vera", "password": "x"}).status_code == 404  # no way around it
    assert bank.client.delete("/api/session").json()["continue_at"].startswith(f"{ISSUER}/bye?client_id=kyc")
    assert bank.client.get("/api/cases").status_code == 401


@pytest.mark.parametrize("change", [
    {"aud": "another application"}, {"iss": "https://evil.example"}, {"exp": 1}, {"nonce": "of another attempt"}, {"azp": "another application"}])
def test_tokens_meant_for_something_else_are_refused(bank, change):
    bank.change = change
    assert go(bank).headers["location"] == "/sign-in?problem=failed"
    assert bank.client.get("/api/session").status_code == 401


def test_forged_signatures_are_refused(bank):
    bank.key = OTHER_KEY
    assert go(bank).headers["location"] == "/sign-in?problem=failed"
    bank.nonce, bank.key, bank.algorithm = "", "x" * 40, "HS256"  # a shared secret instead of the bank's key
    assert go(bank).headers["location"] == "/sign-in?problem=failed"
    bank.nonce, bank.key, bank.algorithm = "", None, "none"
    assert go(bank).headers["location"] == "/sign-in?problem=failed"


def test_without_a_role_there_is_no_session(bank):
    bank.change = {"roles": ["canteen"]}
    assert go(bank).headers["location"] == "/sign-in?problem=role"
    assert bank.client.get("/api/session").status_code == 401


def test_an_answer_works_once_and_in_one_browser(bank):
    away = bank.client.get("/api/session/sso")
    asked = parse_qs(urlsplit(away.headers["location"]).query)
    bank.nonce, answer = asked["nonce"][0], {"state": asked["state"][0], "code": "c"}
    stranger = TestClient(app, base_url="https://testserver", follow_redirects=False)
    assert stranger.get("/api/session/sso/callback", params=answer).headers["location"] == "/sign-in?problem=failed"
    state = asked["state"][0]
    assert bank.sso.finish(state, state, "c", None)[0].name == "Vera Muster (v.muster)"
    with pytest.raises(SignInFailed, match="unknown or too old"):
        bank.sso.finish(state, state, "c", None)


def test_new_keys_of_the_bank_are_found_but_not_looked_up_all_the_time(bank):
    go(bank)
    bank.keys, bank.key, bank.header = {"k2": OTHER_KEY}, OTHER_KEY, {"kid": "k2"}
    bank.nonce = ""
    assert "problem" in go(bank).headers["location"] and bank.lookups == 1  # asked a moment ago
    bank.sso._keys_loaded = 0
    bank.nonce = ""
    assert "problem" not in go(bank, "/").headers["location"] and bank.lookups == 2


@pytest.mark.parametrize("target", ["https://evil.example", "//evil.example", "/\\evil.example", "/api/session"])
def test_sign_in_never_leads_to_another_website(bank, target):
    assert go(bank, target).headers["location"] == "/"


def test_sso_insists_on_encryption():
    with pytest.raises(ValueError, match="https"):
        SingleSignOn("http://login.bank.example", "kyc", "secret", "https://kyc", "roles", {})


def test_elliptic_keys_work(bank):
    key = ec.generate_private_key(ec.SECP256R1())
    bank.sso._keys = {"e": jwt.PyJWK(json.loads(jwt.algorithms.ECAlgorithm.to_jwk(key.public_key())) | {"kid": "e"})}
    bank.sso._keys_loaded = time.time()
    bank.key, bank.algorithm, bank.header = key, "ES256", {"kid": "e"}
    assert go(bank).headers["location"] == "/cases/KYC-0142"


# --- virus scan ---

def fake_scanner(tmp_path, answer):
    """A server that takes one document and gives a fixed answer in the manner of ClamAV."""
    path = str(tmp_path / f"clamd{time.time_ns()}")
    server = socket.socket(socket.AF_UNIX)
    server.bind(path)
    server.listen()

    def serve():
        while True:
            s, _ = server.accept()
            with s:
                received = b""
                while not received.endswith(bytes(4)):
                    received += s.recv(65536)
                s.sendall(answer(received) if callable(answer) else answer)
    threading.Thread(target=serve, daemon=True).start()
    return scan.Scanner(f"clamd:{path}")


def test_infected_uploads_are_refused_and_nothing_is_stored(tmp_path, monkeypatch):
    monkeypatch.setattr(case_routes, "scanner", fake_scanner(tmp_path, b"stream: Eicar FOUND\0"))
    client = TestClient(app, headers=HEADERS)
    r = client.post("/api/cases", files=TEXT)
    assert r.status_code == 422 and "virus scanner" in r.json()["detail"]["message"] and "Eicar" not in r.text
    assert len(client.get("/api/cases").json()) == 1


@pytest.mark.parametrize("answer", [b"INSTREAM size limit exceeded. ERROR\0", b"stream: O", b"", b"something else\0"])
def test_without_a_clear_answer_nothing_is_accepted(tmp_path, monkeypatch, answer):
    monkeypatch.setattr(case_routes, "scanner", fake_scanner(tmp_path, answer))
    assert TestClient(app, headers=HEADERS).post("/api/cases", files=TEXT).status_code == 503


def test_a_scanner_that_is_not_there_or_useless_stops_the_start(tmp_path):
    with pytest.raises(scan.ScannerUnavailable):
        scan.Scanner(f"clamd:{tmp_path}/nobody").check(9000)
    with pytest.raises(scan.ScannerUnavailable, match="did not recognise"):
        fake_scanner(tmp_path, b"stream: OK\0").check(9000)
    with pytest.raises(scan.ScannerUnavailable, match="harmless"):
        fake_scanner(tmp_path, b"stream: Everything FOUND\0").check(9000)
    fake_scanner(tmp_path, lambda data: b"stream: Eicar FOUND\0" if b"EICAR" in data else b"stream: OK\0").check(9000)
    with pytest.raises(scan.ScannerUnavailable, match="size limit"):  # as c-icap does with files over 5 MB
        fake_scanner(tmp_path, lambda data: b"stream: Eicar FOUND\0" if b"EICAR" in data and len(data) < 5000 else b"stream: OK\0").check(9000)


def icap_scanner(answer):
    server = socket.create_server(("127.0.0.1", 0))

    def serve():
        s, _ = server.accept()
        with s:
            received = b""
            while not received.endswith(b"\r\n0\r\n\r\n"):
                received += s.recv(65536)
            s.sendall(answer)
            s.shutdown(socket.SHUT_WR)
    threading.Thread(target=serve, daemon=True).start()
    return scan.Scanner(f"icap://127.0.0.1:{server.getsockname()[1]}/avscan")


def icap_200(document, more=b""):
    web = b"HTTP/1.1 200 OK\r\n\r\n"
    pieces = b"".join(b"%x\r\n%s\r\n" % (len(p), p) for p in (document[:3], document[3:]) if p)
    return b"ICAP/1.0 200 OK\r\n" + more + b"Encapsulated: res-hdr=0, res-body=%d\r\n\r\n" % len(web) + web + pieces + b"0\r\n\r\n"


def test_icap_answers():
    assert icap_scanner(b"ICAP/1.0 204 No Content\r\n\r\n").threat(b"document") is None
    assert icap_scanner(icap_200(b"document")).threat(b"document") is None  # sent back unchanged
    assert icap_scanner(icap_200(b"documenT")).threat(b"document") == "stopped by the scanner"
    assert icap_scanner(icap_200(b"<html>", b"X-Infection-Found: Type=0; Resolution=2; Threat=Eicar;\r\n")).threat(b"document") == "Eicar"
    for broken in (b"ICAP/1.0 500 Error\r\n\r\n", b"ICAP/1.0 200", b"hello\r\n\r\n", icap_200(b"document")[:-12]):
        with pytest.raises(scan.ScannerUnavailable):
            icap_scanner(broken).threat(b"document")


@pytest.mark.parametrize("address", ["icap://scanner.bank.example/avscan", "http://x/y", "clamd:", "clamd://host/x", "icaps://host"])
def test_unsafe_or_unclear_scanner_addresses(address):
    with pytest.raises(ValueError):
        scan.Scanner(address)


# --- the reader as a service ---

@pytest.fixture
def reader(tmp_path, monkeypatch):
    path = str(tmp_path / "reader")
    server = service.Service(path, service.Request)
    threading.Thread(target=server.serve_forever, daemon=True).start()
    monkeypatch.setattr(settings, "READER_SOCKET", path)
    yield path
    server.shutdown()
    server.server_close()


def test_the_service_reads_like_the_process(tmp_path, reader, monkeypatch):
    good = tmp_path / "p.pdf"
    good.write_bytes(form_pdf(["Reisepass", "Name: Vera Muster"]))
    there = read_documents([good])[0]
    monkeypatch.setattr(settings, "READER_SOCKET", "")
    here = read_documents([good])[0]
    assert there.lines == here.lines and there.images == here.images and there.lines


def raw(path, data):
    with socket.socket(socket.AF_UNIX) as s:
        s.settimeout(5)
        s.connect(path)
        s.sendall(data)
        s.shutdown(socket.SHUT_WR)
        return s.recv(100)


def message(about, files):
    header = json.dumps({"about": about, "files": files}).encode()
    return len(header).to_bytes(4, "big") + header


FINE = {"language": "deu", "max_pages": 3, "seconds": 20}


@pytest.mark.parametrize("data", [
    b"", b"\xff\xff\xff\xff", b"\0\0\0\2{}", message(FINE, [["../../etc/passwd", 1]]), message(FINE, [["a.pdf", -1]]),
    message(FINE, [["a.pdf", 10**12]]), message(FINE, [["a.pdf", 1], ["a.pdf", 1]]), message(FINE | {"language": "deu --help"}, []),
    message(FINE | {"seconds": 10**6}, []), message([], [])])
def test_the_service_refuses_strange_requests_and_goes_on(reader, data):
    assert raw(reader, data) == b""
    assert service.ask(reader, {}, "deu", 3, 20)[0] == "ok"


def test_the_application_does_not_trust_the_service(tmp_path, monkeypatch):
    a, b = socket.socketpair()
    with a, b:
        a.sendall(message({"status": "ok"}, [["../result.json", 2]]) + b"{}")
        with pytest.raises(wire.BadMessage):
            wire.receive(b, 1000)
    monkeypatch.setattr(settings, "READER_SOCKET", str(tmp_path / "nobody"))
    path = tmp_path / "p.pdf"
    path.write_bytes(form_pdf(["Reisepass"]))
    with pytest.raises(ReaderUnavailable):
        read_documents([path])
    r = TestClient(app, headers=HEADERS).post("/api/cases", files={"files": ("p.pdf", path.read_bytes(), "application/pdf")})
    assert r.status_code == 503 and "reader" in r.json()["detail"]


# --- deletion ---

def new_store(tmp_path, name="kyc.db", key=KEY, anchor=True):
    return CaseStore(Vault(key, "bank"), str(tmp_path / name), anchor_file=str(tmp_path / "anchors") if anchor else "")


def aged(days, *actions, name="Anna Geheim"):
    at = datetime.now(UTC) - timedelta(days=days)
    return Case(customer_type=name, documents=[], fields=[], audit=[AuditEntry(at=at, actor="A", action=a) for a in actions or ("uploaded",)])


@pytest.fixture
def periods(monkeypatch):
    monkeypatch.setattr(settings, "KEEP_EXPORTED_DAYS", 30)
    monkeypatch.setattr(settings, "KEEP_OPEN_DAYS", 90)


def test_what_is_due_is_deleted_and_nothing_else(tmp_path, periods):
    s = new_store(tmp_path)
    for c in (aged(31, "uploaded", "approved", "exported"), aged(29, "exported"), aged(91), aged(89), aged(31, "approved")):
        s.add(c, {(0, 1): b"\xff\xd8\xff picture"})
    assert retention.apply(s) == ["KYC-0144", "KYC-0142"]
    assert [c.id for c in s.all()] == ["KYC-0146", "KYC-0145", "KYC-0143"]
    assert s.page_image("KYC-0142", 0, 1) is None and s.page_image("KYC-0143", 0, 1)
    assert [(d["case"], d["reason"]) for d in s.deletions()] == [("KYC-0142", "exported"), ("KYC-0144", "never exported")]
    assert "Geheim" not in json.dumps(s.deletions())


def test_numbers_of_deleted_cases_are_not_used_again(tmp_path, periods):
    s = new_store(tmp_path)
    s.add(aged(100))
    retention.apply(s)
    assert s.add(aged(0)).id == "KYC-0143"


def test_a_case_somebody_works_on_meanwhile_stays(tmp_path, periods):
    s = new_store(tmp_path)
    s.add(aged(91))
    with s.edit("KYC-0142") as c:
        c.audit.append(AuditEntry(actor="A", action="edited"))
    assert not s.delete("KYC-0142", "never exported", lambda c: (retention.delete_on(c) or datetime.now(UTC)) <= datetime.now(UTC) - timedelta(1))
    assert retention.apply(s) == []


def test_stored_model_answers_go_as_well(tmp_path, periods):
    s = new_store(tmp_path)
    s.remember("question", "answer with a name")
    retention.apply(s)
    assert s.answer("question")
    retention.apply(s, datetime.now(UTC) + timedelta(days=91))
    assert s.answer("question") is None


def test_without_periods_nothing_is_deleted(tmp_path):
    s = new_store(tmp_path)
    s.add(aged(5000))
    assert retention.apply(s) == [] and len(s.all()) == 1


# --- checkpoints ---

def recorded(tmp_path):
    lines, problems = read_lines((tmp_path / "anchors").read_text().splitlines())
    assert not problems
    return lines


def change(s, action="edited", case="KYC-0142"):
    with s.edit(case) as c:
        c.audit.append(AuditEntry(actor="A", action=action, new="Vera Geheim"))


def test_every_change_leaves_a_checkpoint_without_customer_data(tmp_path, periods):
    s = new_store(tmp_path)
    s.add(aged(0))
    change(s)
    s.add(aged(100))
    retention.apply(s)
    s.sign_of_life()
    lines = recorded(tmp_path)
    assert [e["event"] for e in lines.values()] == ["case", "case", "case", "deleted", "alive"] and list(lines) == [1, 2, 3, 4, 5]
    assert "Geheim" not in (tmp_path / "anchors").read_text()
    assert compare(s, lines) == []


def test_history_written_anew_with_the_key_is_found(tmp_path):
    s = new_store(tmp_path)
    s.add(aged(0))
    change(s)
    lines = recorded(tmp_path)
    insider = new_store(tmp_path, anchor=False)  # has the server and the key, and avoids the checkpoints
    c = insider.get("KYC-0142")
    c.audit[1].new = "somebody else"
    for entry in c.audit:
        entry.seal = None
    with insider._db:
        insider._db.execute("UPDATE cases SET body = ?", (insider._seal(c),))
    assert insider.get("KYC-0142").audit[1].new == "somebody else"  # looks perfectly valid from inside
    assert compare(insider, lines) == ["KYC-0142: the audit log is not the one that was recorded"]


def test_a_changed_value_without_an_entry_is_found(tmp_path):
    s = new_store(tmp_path)
    s.add(aged(0))
    insider = new_store(tmp_path, anchor=False)
    with insider.edit("KYC-0142") as c:
        c.status = "approved"
    assert compare(insider, recorded(tmp_path)) == ["KYC-0142: the content is not the one that was last recorded"]


def test_an_old_copy_put_back_and_missing_cases_are_found(tmp_path):
    s = new_store(tmp_path)
    s.add(aged(0))
    s.copy_to(str(tmp_path / "old.db"))
    change(s)
    old = new_store(tmp_path, "old.db", anchor=False)
    assert compare(old, recorded(tmp_path))[0].startswith("The database is older than the checkpoints")
    with s._db:
        s._db.execute("DELETE FROM cases")
    assert compare(s, recorded(tmp_path)) == ["KYC-0142 disappeared without being deleted by the application"]


def test_missing_and_double_checkpoints(tmp_path):
    s = new_store(tmp_path)
    s.add(aged(0))
    change(s)
    change(s)
    lines = recorded(tmp_path)
    del lines[2]
    assert "Checkpoint 2 is missing" in compare(s, lines)
    first = (tmp_path / "anchors").read_text().splitlines()[0]
    assert read_lines([first, first])[1] == []  # written twice after a crash
    assert read_lines([first, first.replace("KYC-0142", "KYC-0143"), "x"])[1] == ["Checkpoint 1 exists in two versions", "A line cannot be read: x"]


def test_checkpoints_go_on_after_a_new_key(tmp_path):
    s = new_store(tmp_path)
    s.add(aged(0))
    s.rotate(Vault(new_master_key(), "bank"))
    change(s)
    found = compare(s, recorded(tmp_path))
    assert len(found) == 1 and found[0].startswith("Note: the key was changed")


def test_no_changes_while_checkpoints_cannot_be_written(tmp_path):
    s = new_store(tmp_path)
    s.add(aged(0))
    place, s._anchor_file = s._anchor_file, str(tmp_path)  # a folder cannot be written to
    change(s)                                              # saved, but its checkpoint waits
    with pytest.raises(anchors.AnchorsUnavailable):
        change(s)
    s._anchor_file = place
    change(s)
    assert len(s.get("KYC-0142").audit) == 3 and compare(s, recorded(tmp_path)) == []


def test_checkpoints_can_be_switched_on_later(tmp_path):
    new_store(tmp_path, anchor=False).add(aged(0))
    s = new_store(tmp_path)
    assert compare(s, recorded(tmp_path)) == []


# --- backup, and refusing a half-finished setup ---

def test_backup_is_tested_and_encrypted(tmp_path, monkeypatch):
    for name, value in {"MODE": "pilot", "MASTER_KEY": KEY, "DEPLOYMENT": "bank", "DATABASE": str(tmp_path / "kyc.db")}.items():
        monkeypatch.setattr(settings, name, value)
    s = new_store(tmp_path)
    s.add(aged(0), {(0, 1): b"\xff\xd8\xff picture"})
    monkeypatch.setattr(backup.sys, "argv", ["backup", str(tmp_path)])
    assert "2 records open correctly, 1 cases, newest KYC-0142, last checkpoint 1" in backup.main()
    copy = next(tmp_path.glob("kyc-*.db"))
    assert b"Geheim" not in copy.read_bytes() and copy.stat().st_mode & 0o077 == 0
    data = bytearray(copy.read_bytes())
    data[data.rindex(b"KYC\x01") + 30] ^= 1
    copy.write_bytes(data)
    monkeypatch.setattr(backup.sys, "argv", ["backup", "--test", str(copy)])
    with pytest.raises(SystemExit, match="cannot be used"):
        backup.main()


def test_production_refuses_to_start_with_gaps(tmp_path, monkeypatch):
    for name, value in {"MODE": "production", "MASTER_KEY": KEY, "DEPLOYMENT": "bank", "DATABASE": str(tmp_path / "kyc.db")}.items():
        monkeypatch.setattr(settings, name, value)
    with pytest.raises(ValueError, match=r"needs KYC_SSO_ISSUER, .*KYC_SCANNER, KYC_READER_SOCKET, KYC_ANCHOR_FILE, KYC_KEEP_EXP.*, KYC_KEEP_OPEN"):
        open_store()


def test_deletion_day_is_shown(periods):
    client = TestClient(app)
    due = datetime.fromisoformat(client.get("/api/cases").json()[0]["delete_on"])
    assert due == store.get("KYC-0142").audit[-1].at + timedelta(days=90)


def test_restore_drill(tmp_path, monkeypatch, periods):
    """The steps in docs/operations.md: a tested copy goes back, the loss is named, numbers are not reused, due cases go again."""
    s = new_store(tmp_path)
    s.add(aged(91))
    s.copy_to(str(tmp_path / "copy.db"))
    retention.apply(s)
    s.add(aged(0))  # KYC-0143, lost by the restore
    exported = recorded(tmp_path)

    restored = new_store(tmp_path, "copy.db", anchor=False)
    assert restored.check_everything() == 1
    problems = compare(restored, exported)
    assert "it ends at 1, they go on to 3" in problems[0]
    assert "KYC-0143 disappeared without being deleted by the application" in problems and "KYC-0142 was deleted, but is in the database again" in problems
    monkeypatch.setattr(settings, "FIRST_NUMBER", 144)
    assert restored.add(aged(0)).id == "KYC-0144"
    assert retention.apply(restored) == ["KYC-0142"]
