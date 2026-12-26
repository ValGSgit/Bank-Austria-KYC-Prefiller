"""Encryption at rest, the audit chain, and sign-in."""

import sqlite3

import pytest
from fastapi.testclient import TestClient

from app import auth, settings
from app.crypto import HEADER, Tampered, Vault, WrongKey, new_master_key
from app.main import app
from app.models import AuditEntry, Case
from app.state import store
from app.store import CaseStore, open_store

KEY = new_master_key()


def case(name="Anna Geheim"):
    return Case(customer_type=name, documents=[], fields=[], audit=[AuditEntry(actor="A", action="one"), AuditEntry(actor="B", action="two")])


# --- storage ---

def test_nothing_readable_on_disk(tmp_path):
    path = tmp_path / "kyc.db"
    s = CaseStore(Vault(KEY, "bank"), str(path))
    s.add(case(), {(0, 1): b"\xff\xd8\xff picture"})
    s.set_password("Vera Geheim", "hash")
    data = path.read_bytes()
    assert b"Geheim" not in data and b"picture" not in data
    assert CaseStore(Vault(KEY, "bank"), str(path)).get("KYC-0142").customer_type == "Anna Geheim"


@pytest.mark.parametrize("vault", [Vault(new_master_key(), "bank"), Vault(KEY, "someone else")], ids=["other key", "other installation"])
def test_same_software_elsewhere_cannot_open_the_data(tmp_path, vault):
    path = str(tmp_path / "kyc.db")
    CaseStore(Vault(KEY, "bank"), path).add(case())
    with pytest.raises(WrongKey):
        CaseStore(vault, path).all()


def test_header_is_protected():
    vault = Vault(KEY, "bank")
    sealed = vault.seal("place", b"data")
    assert sealed[:4] == b"KYC\x01" and sealed[4:HEADER] == vault.key_id
    assert vault.open("place", sealed) == b"data"
    for i in range(len(sealed)):
        with pytest.raises(Tampered):
            vault.open("place", sealed[:i] + bytes([sealed[i] ^ 1]) + sealed[i + 1:])
    for broken in (b"", sealed[:HEADER], sealed[:HEADER + 5], sealed[:-1]):
        with pytest.raises(Tampered):
            vault.open("place", broken)


def test_changed_and_swapped_records_are_refused(tmp_path):
    path = str(tmp_path / "kyc.db")
    s = CaseStore(Vault(KEY, "bank"), path)
    s.add(case("first"))
    s.add(case("second"))
    with sqlite3.connect(path) as db:
        body = db.execute("SELECT body FROM cases WHERE id = 'KYC-0143'").fetchone()[0]
        db.execute("UPDATE cases SET body = ? WHERE id = 'KYC-0142'", (body,))
    with pytest.raises(Tampered):
        s.get("KYC-0142")
    with sqlite3.connect(path) as db:
        db.execute("UPDATE cases SET body = ? WHERE id = 'KYC-0143'", (body[:-1] + bytes([body[-1] ^ 1]),))
    with pytest.raises(Tampered):
        s.get("KYC-0143")


@pytest.mark.parametrize("change", [
    lambda audit: setattr(audit[0], "actor", "Somebody"),
    lambda audit: audit.pop(0),
    lambda audit: audit.reverse(),
])
def test_history_cannot_be_rewritten_even_from_inside(change):
    s = CaseStore(Vault(KEY, "bank"))
    s.add(case())
    with pytest.raises(Tampered), s.edit("KYC-0142") as c:
        change(c.audit)
    assert [a.action for a in s.get("KYC-0142").audit] == ["one", "two"]


def test_failed_change_is_not_saved():
    s = CaseStore(Vault(KEY, "bank"))
    s.add(case())
    with pytest.raises(RuntimeError), s.edit("KYC-0142") as c:
        c.status = "approved"
        raise RuntimeError
    assert s.get("KYC-0142").status == "in_review"


def test_pilot_refuses_to_start_half_configured(monkeypatch, tmp_path):
    monkeypatch.setattr(settings, "MODE", "pilot")
    with pytest.raises(ValueError, match="KYC_MASTER_KEY, KYC_DEPLOYMENT, KYC_DATABASE"):
        open_store()
    monkeypatch.setattr(settings, "MASTER_KEY", "dG9vIHNob3J0")  # gitleaks:allow (not a key: "too short")
    monkeypatch.setattr(settings, "DEPLOYMENT", "bank")
    monkeypatch.setattr(settings, "DATABASE", str(tmp_path / "kyc.db"))
    with pytest.raises(ValueError, match="32 random bytes"):
        open_store()
    monkeypatch.setattr(settings, "MASTER_KEY", KEY)
    assert open_store().all() == [] and (tmp_path / "kyc.db").stat().st_mode & 0o077 == 0
    monkeypatch.setattr(settings, "MODE", "Pilot ")
    with pytest.raises(ValueError, match="KYC_MODE"):
        open_store()


# --- changing the key ---

NEW = new_master_key()


def filled(path):
    s = CaseStore(Vault(KEY, "bank"), str(path))
    s.add(case("first"), {(0, 1): b"\xff\xd8\xff picture"})
    s.add(case("second"))
    s.set_password("Vera", "hash")
    s.remember("question", "answer")
    return s


def test_new_key_opens_everything_and_the_old_one_nothing(tmp_path):
    path = tmp_path / "kyc.db"
    s = filled(path)
    assert s.rotate(Vault(NEW, "bank")) == 5
    old_id, new_id = Vault(KEY, "bank").key_id, Vault(NEW, "bank").key_id
    data = path.read_bytes()
    assert b"KYC\x01" + old_id not in data and data.count(b"KYC\x01" + new_id) == 5

    for current in (s, CaseStore(Vault(NEW, "bank"), str(path))):  # still running, and after a restart
        assert [c.customer_type for c in current.all()] == ["second", "first"]
        assert current.page_image("KYC-0142", 0, 1) == b"\xff\xd8\xff picture"
        assert current.password_hash("Vera") == "hash" and current.answer("question") == "answer"
        with current.edit("KYC-0142") as c:  # the audit chain goes on
            c.audit.append(AuditEntry(actor="C", action="three"))
    with pytest.raises(WrongKey):
        CaseStore(Vault(KEY, "bank"), str(path)).all()


@pytest.mark.parametrize("table,column", [("cases", "body"), ("pages", "image"), ("users", "body"), ("answers", "body")])
def test_damaged_data_stops_the_change_completely(tmp_path, table, column):
    path = tmp_path / "kyc.db"
    s = filled(path)
    with sqlite3.connect(path) as db:
        db.execute(f"UPDATE {table} SET {column} = CAST({column} || x'00' AS BLOB) WHERE rowid = (SELECT MAX(rowid) FROM {table})")
    before = "\n".join(sqlite3.connect(path).iterdump())
    with pytest.raises(Tampered):
        s.rotate(Vault(NEW, "bank"))
    assert "\n".join(sqlite3.connect(path).iterdump()) == before
    if table != "cases":
        assert len(s.all()) == 2  # the running application still works with its key


def test_key_is_only_changed_while_nothing_else_runs(tmp_path):
    path = str(tmp_path / "kyc.db")
    running = CaseStore(Vault(KEY, "bank"), path)
    second = CaseStore(Vault(KEY, "bank"), path)  # several processes may share the database
    with pytest.raises(RuntimeError, match="Stop the application"):
        CaseStore(Vault(KEY, "bank"), path, alone=True)
    for s in (running, second):
        s._in_use.close()
    alone = CaseStore(Vault(KEY, "bank"), path, alone=True)
    with pytest.raises(RuntimeError, match="being changed"):
        CaseStore(Vault(KEY, "bank"), path)
    alone._in_use.close()


# --- sign-in ---

PASSWORD = "correct horse battery"
HEADERS = {"X-KYC": "1"}


@pytest.fixture
def pilot(monkeypatch):
    monkeypatch.setattr(settings, "MODE", "pilot")
    store.set_password("Vera", auth.hash_password(PASSWORD))
    return TestClient(app, base_url="https://testserver", headers=HEADERS)


def sign_in(client, user="Vera", password=PASSWORD):
    return client.post("/api/session", json={"user": user, "password": password})


def test_every_route_needs_a_session(pilot):
    open_routes = {("POST", "/api/session"), ("DELETE", "/api/session"), ("GET", "/api/session/method"),
                   ("GET", "/api/session/sso"), ("GET", "/api/session/sso/callback")}
    for route in app.routes:
        path = getattr(route, "path", "")
        for method in getattr(route, "methods", None) or ():
            if path.startswith("/api/") and method not in ("HEAD", "OPTIONS") and (method, path) not in open_routes:
                url = path.replace("{case_id}", "KYC-0142").replace("{field_id}", "dob").replace("{document}", "0").replace("{page}", "1")
                extra = {"json": {}} if method == "PATCH" else {}
                assert pilot.request(method, url, **extra).status_code == 401, (method, path)


def test_sign_in_and_out(pilot):
    r = sign_in(pilot)
    cookie = r.headers["set-cookie"].lower()
    assert r.status_code == 200 and "httponly" in cookie and "secure" in cookie and "samesite=strict" in cookie
    pilot.patch("/api/cases/KYC-0142/fields/source_funds", json={"value": "Salary"})
    assert pilot.get("/api/cases/KYC-0142").json()["audit"][-1]["actor"] == "Vera"
    token = pilot.cookies["kyc_session"]
    pilot.delete("/api/session")
    pilot.cookies.set("kyc_session", token)
    assert pilot.get("/api/cases").status_code == 401  # the old cookie is worthless


def test_wrong_name_and_wrong_password_look_the_same_and_lock(pilot):
    for user in ("Vera", "Nobody"):
        answers = [sign_in(pilot, user, "wrong") for _ in range(6)]
        assert [a.status_code for a in answers] == [401] * 5 + [429]
        assert answers[0].json()["detail"] == "Name or password is wrong"
    assert sign_in(pilot).status_code == 429


def test_idle_session_ends(pilot, monkeypatch):
    sign_in(pilot)
    monkeypatch.setattr(settings, "SESSION_IDLE", -1)
    assert pilot.get("/api/cases").status_code == 401


def test_requests_from_other_websites_are_refused():
    foreign = TestClient(app)
    assert foreign.patch("/api/cases/KYC-0142/fields/pep", json={"value": "No"}).status_code == 403
    assert foreign.post("/api/cases/KYC-0142/approve").status_code == 403
    r = foreign.options("/api/cases", headers={
        "Origin": "https://evil.example", "Access-Control-Request-Method": "POST", "Access-Control-Request-Headers": "X-KYC"})
    assert r.status_code == 400
