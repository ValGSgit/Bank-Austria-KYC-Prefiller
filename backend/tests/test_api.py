import io

from docx import Document
from fastapi.testclient import TestClient

from app import settings
from app.export_docx import fill_template, placeholders
from app.main import app
from app.pipeline import load_questionnaire
from app.settings import QUESTIONNAIRE

client = TestClient(app, headers={"X-KYC": "1"})


def test_review_flow_from_flagged_to_approved():
    case = client.get("/api/cases/KYC-0142").json()
    assert {f["status"] for f in case["fields"]} >= {"auto", "flagged", "missing"}

    assert client.post("/api/cases/KYC-0142/approve").status_code == 409

    client.patch("/api/cases/KYC-0142/fields/address", json={"checked": True})
    client.patch("/api/cases/KYC-0142/fields/occupation", json={"value": "Senior software developer"})
    client.patch("/api/cases/KYC-0142/fields/source_funds", json={"value": "Salary"})
    client.patch("/api/cases/KYC-0142/fields/pep", json={"value": "No"})

    approved = client.post("/api/cases/KYC-0142/approve")
    assert approved.status_code == 200
    actions = [a["action"] for a in approved.json()["audit"]]
    assert actions.count("edited") == 3 and "checked" in actions and actions[-1] == "approved"

    export = client.get("/api/cases/KYC-0142/export").json()
    assert export["questionnaire"]["occupation"] == "Senior software developer"


def test_upload_creates_case():
    files = [("files", ("passport.txt", b"Reisepass / Passport\nName: DOE, JANE\nDate of birth: 01.01.1990\n", "text/plain"))]
    r = client.post("/api/cases", files=files)
    assert r.status_code == 201
    fields = {f["id"]: f for f in r.json()["fields"]}
    assert fields["full_name"]["value"] == "Jane Doe"
    assert fields["address"]["status"] == "missing"


def test_csv_export_neutralises_formulas():
    client.patch("/api/cases/KYC-0142/fields/address", json={"checked": True})
    client.patch("/api/cases/KYC-0142/fields/occupation", json={"value": "=cmd|' /C calc'!A0"})
    client.patch("/api/cases/KYC-0142/fields/source_funds", json={"value": "Salary"})
    client.patch("/api/cases/KYC-0142/fields/pep", json={"value": "no"})
    assert client.post("/api/cases/KYC-0142/approve").status_code == 200
    csv_text = client.get("/api/cases/KYC-0142/export.csv").text
    assert "'=cmd" in csv_text
    assert "pep;Politically exposed person;No;staff" in csv_text


U = "/api/cases/KYC-0142"


def field(case: dict, fid: str) -> dict:
    return next(f for f in case["fields"] if f["id"] == fid)


def edit(fid: str, value: str):
    return client.patch(f"{U}/fields/{fid}", json={"value": value})


def approve_sample():
    client.patch(f"{U}/fields/address", json={"checked": True})
    for fid, value in (("occupation", "Developer"), ("source_funds", "Salary {{pep}}"), ("pep", "No")):
        assert edit(fid, value).status_code == 200
    assert client.post(f"{U}/approve").status_code == 200


def test_edited_value_does_not_claim_a_document_source():
    f = field(edit("address", "Ring 1, 1010 Wien").json(), "address")
    assert (f["status"], f["method"], f["source"], f["confidence"]) == ("edited", "staff", None, None)
    assert f["suggestion"]["value"] == "Praterstraße 21/4, 1020 Wien"


def test_typing_the_document_value_back_restores_its_source():
    edit("address", "Ring 1, 1010 Wien")
    f = field(edit("address", "Praterstraße 21/4, 1020 Wien").json(), "address")
    assert f["method"] == "rule" and f["source"]["line"] == 4


def test_expired_id_typed_by_staff_is_flagged_too():
    f = field(edit("id_expiry", "01.01.2001").json(), "id_expiry")
    assert f["status"] == "flagged" and "expired" in f["note"]


def test_birth_date_must_be_in_the_past():
    assert edit("dob", "01.01.2090").status_code == 422


def test_invalid_value_from_a_document_is_flagged_and_cannot_be_confirmed():
    text = b"Reisepass / Passport\nName: DOE, JANE\nDate of birth: 31.02.1990\n"
    case = client.post("/api/cases", files=[("files", ("p.txt", text, "text/plain"))]).json()
    assert field(case, "dob")["status"] == "flagged"
    assert client.patch(f"/api/cases/{case['id']}/fields/dob", json={"checked": True}).status_code == 422


def test_approval_keeps_how_each_field_was_settled():
    approve_sample()
    case = client.get(U).json()
    assert case["status"] == "approved"
    assert field(case, "address")["status"] == "checked" and field(case, "pep")["status"] == "edited"
    assert edit("pep", "Yes").status_code == 409


def test_unrecognised_document_gives_a_warning():
    case = client.post("/api/cases", files=[("files", ("letter.txt", b"Hello", "text/plain"))]).json()
    assert "letter.txt was not recognised" in case["warnings"][0]


def test_word_template_covers_the_questionnaire():
    assert {f["id"] for f in load_questionnaire()} <= placeholders(QUESTIONNAIRE)


def test_word_export_is_filled_once():
    assert client.get(f"{U}/export.docx").status_code == 409
    approve_sample()
    r = client.get(f"{U}/export.docx")
    doc = Document(io.BytesIO(r.content))
    rows = {row.cells[0].text: row.cells[1].text for t in doc.tables for row in t.rows}
    assert rows["Residential address"] == "Praterstraße 21/4, 1020 Wien"
    assert rows["Approved by"] == "Sample User"
    assert rows["Source of funds"] == "Salary {{pep}}"  # a typed placeholder is text, not a command


def test_word_placeholder_split_over_runs(tmp_path, monkeypatch):
    doc = Document()
    p = doc.add_paragraph("Name: {{full")
    p.add_run("_name}}")
    doc.save(str(tmp_path / "t.docx"))
    monkeypatch.setattr("app.export_docx.TEMPLATES", tmp_path)
    out = Document(io.BytesIO(fill_template("t", {"full_name": "Jane Doe"})))
    assert out.paragraphs[0].text == "Name: Jane Doe"


def test_request_size_is_limited_with_and_without_a_declared_length(monkeypatch):
    big = [("files", ("a.txt", b"a" * 4096, "text/plain"))]
    monkeypatch.setattr(settings, "MAX_REQUEST_BYTES", 1024)
    r = client.post("/api/cases", files=big)
    assert r.status_code == 413 and r.headers["X-Content-Type-Options"] == "nosniff"

    def chunks():
        yield b"--x\r\nContent-Disposition: form-data; name=\"files\"; filename=\"a.txt\"\r\n\r\n"
        for _ in range(8):
            yield b"a" * 512

    r = client.post("/api/cases", content=chunks(), headers={"X-KYC": "1", "Content-Type": "multipart/form-data; boundary=x"})
    assert r.status_code == 413


def test_json_body_is_limited():
    assert edit("address", "x" * 70_000).status_code == 413


def test_every_export_is_on_record():
    approve_sample()
    client.get(f"{U}/export.docx")
    last = client.get(U).json()["audit"][-1]
    assert (last["actor"], last["action"], last["new"]) == ("Sample User", "exported", "Word")
