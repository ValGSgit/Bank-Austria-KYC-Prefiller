"""Upload validation, input cleaning and response headers."""

import io
import json
from pathlib import Path

import pytest
from fastapi.testclient import TestClient
from PIL import Image
from reportlab.lib.pdfencrypt import StandardEncryption
from reportlab.pdfgen.canvas import Canvas

from app import settings
from app.inputs import InvalidValue, clean_text, spreadsheet_safe, validate_field
from app.main import app
from app.uploads import safe_filename

client = TestClient(app, headers={"X-KYC": "1"})
PASSPORT = b"Reisepass / Passport\nName: DOE, JANE\nDate of birth: 01.01.1990\n"


def upload(*files, customer_type=None):
    data = {"customer_type": customer_type} if customer_type else None
    return client.post("/api/cases", files=[("files", f) for f in files], data=data)


def pdf_bytes(pages=1, text="Reisepass / Passport\nName: DOE, JANE", password=None):
    out = io.BytesIO()
    c = Canvas(out, encrypt=StandardEncryption(password, strength=128) if password else None)
    for _ in range(pages):
        for i, line in enumerate(text.splitlines()):
            c.drawString(72, 700 - 20 * i, line)
        c.showPage()
    c.save()
    return out.getvalue()


def image_bytes(size, kind="PNG"):
    out = io.BytesIO()
    Image.new("L", size, 255).save(out, kind)
    return out.getvalue()


# --- uploads ---------------------------------------------------------------

def test_pdf_upload_is_read():
    r = upload(("passport.pdf", pdf_bytes(), "application/pdf"))
    assert r.status_code == 201
    assert {f["id"]: f for f in r.json()["fields"]}["full_name"]["value"] == "Jane Doe"


def test_content_type_is_ignored_signature_decides():
    r = upload(("passport.pdf", b"MZ\x90\x00 not a pdf at all", "application/pdf"))
    assert r.status_code == 415


def test_extension_must_match_content():
    r = upload(("passport.pdf", PASSPORT, "application/pdf"))
    assert r.status_code == 415 and "extension" in r.json()["detail"]["message"]


def test_images_that_cannot_be_read_are_refused_with_a_reason():
    def reason(data):
        r = upload(("scan.png", data, "image/png"))
        assert r.status_code == 422
        return r.json()["detail"]["message"]
    assert "damaged" in reason(b"\x89PNG\r\n\x1a\n" + b"0" * 100)
    assert "too small" in reason(image_bytes((300, 200)))
    assert "no readable text" in reason(image_bytes((1240, 1754)))


def test_image_bomb_is_refused():
    assert "too large an image" in upload(("bomb.png", image_bytes((12_000, 12_000)), "image/png")).json()["detail"]["message"]


def test_empty_file_is_refused():
    assert upload(("empty.txt", b"   \n", "text/plain")).status_code == 422


def test_oversized_file_is_refused(monkeypatch):
    monkeypatch.setattr(settings, "MAX_FILE_BYTES", 1024)
    assert upload(("big.txt", b"a" * 2048, "text/plain")).status_code == 413


def test_too_many_files(monkeypatch):
    monkeypatch.setattr(settings, "MAX_FILES", 2)
    r = upload(*[(f"p{i}.txt", PASSPORT, "text/plain") for i in range(3)])
    assert r.status_code == 422


def test_damaged_pdf():
    r = upload(("broken.pdf", b"%PDF-1.7\n garbage", "application/pdf"))
    assert r.status_code == 422 and "damaged" in r.json()["detail"]["message"]


def test_encrypted_pdf():
    r = upload(("locked.pdf", pdf_bytes(password="secret"), "application/pdf"))
    assert r.status_code == 422 and "password" in r.json()["detail"]["message"]


def test_too_many_pdf_pages(monkeypatch):
    monkeypatch.setattr(settings, "MAX_PDF_PAGES", 2)
    assert upload(("long.pdf", pdf_bytes(pages=3), "application/pdf")).status_code == 422


def test_unknown_customer_type():
    assert upload(("p.txt", PASSPORT, "text/plain"), customer_type="<script>").status_code == 422


@pytest.mark.parametrize("raw,expected", [
    ("../../etc/passwd", "passwd"),
    ("C:\\Users\\x\\pass port.PDF", "pass port.pdf"),
    ("rep\u202eort.txt", "report.txt"),
    ("<img onerror=x>.txt", "_img onerror_x_.txt"),
    ("", "document-1"),
])
def test_safe_filename(raw, expected):
    assert safe_filename(raw, 0) == expected


def test_duplicate_names_are_made_unique():
    r = upload(("p.txt", PASSPORT, "text/plain"), ("p.txt", PASSPORT, "text/plain"))
    assert [d["name"] for d in r.json()["documents"]] == ["p.txt", "p-2.txt"]


# --- text inputs -----------------------------------------------------------

def test_clean_text_removes_hidden_characters():
    assert clean_text("Anna\u200b Maria\u202e\x00  Huber\n") == "Anna Maria Huber"


def test_clean_text_length():
    with pytest.raises(InvalidValue):
        clean_text("x" * 20, max_len=10)


@pytest.mark.parametrize("fmt,raw,ok", [
    ("date", "14.03.1991", "14.03.1991"),
    ("yes_no", "no", "No"),
    ("id_document", "p482 1937", "P4821937"),
])
def test_formats_accept_and_normalise(fmt, raw, ok):
    assert validate_field({"format": fmt}, raw) == ok


CASES = json.loads((Path(__file__).resolve().parents[2] / "shared" / "validation_cases.json").read_text(encoding="utf-8"))


@pytest.mark.parametrize("case", CASES, ids=lambda c: f"{c['format']}:{c['input']}")
def test_shared_format_cases(case):
    """The frontend runs the same file, so both sides accept and refuse the same values."""
    try:
        validate_field(case, case["input"])
        assert case["ok"]
    except InvalidValue:
        assert not case["ok"]


def test_api_rejects_bad_value_and_keeps_old_one():
    r = client.patch("/api/cases/KYC-0142/fields/dob", json={"value": "31.02.1991"})
    assert r.status_code == 422
    assert {f["id"]: f for f in client.get("/api/cases/KYC-0142").json()["fields"]}["dob"]["value"] == "14.03.1991"


def test_path_parameters_are_strict():
    assert client.get("/api/cases/..%2F..%2Fetc").status_code in (404, 422)
    assert client.get("/api/cases/KYC-12").status_code == 422
    assert client.patch("/api/cases/KYC-0142/fields/DOB;drop", json={"value": "x"}).status_code == 422


def test_spreadsheet_safe():
    assert spreadsheet_safe("=HYPERLINK(\"x\")") == "'=HYPERLINK(\"x\")"
    assert spreadsheet_safe("Anna") == "Anna"


# --- responses -------------------------------------------------------------

def test_security_headers():
    r = client.get("/api/cases")
    assert r.headers["Cache-Control"] == "no-store"
    assert r.headers["X-Content-Type-Options"] == "nosniff"
    assert "default-src 'none'" in r.headers["Content-Security-Policy"]
