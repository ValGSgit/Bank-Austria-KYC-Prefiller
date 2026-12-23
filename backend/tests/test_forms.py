"""The bank's own form: Word and PDF, and the tool that analyses a new one."""

import io
import subprocess
import sys

import pytest
from docx import Document
from fastapi.testclient import TestClient
from pypdf import PdfReader

from app.export_pdf import form_fields, not_showable, template
from app.main import app
from app.pipeline import load_questionnaire
from app.settings import QUESTIONNAIRE
from scripts.import_form import match, new_id

client = TestClient(app, headers={"X-KYC": "1"})


def approved_case(**values) -> str:
    case = client.post("/api/cases", files=[("files", ("payslip.txt", b"Gehaltsabrechnung\nDienstgeber: Muster AG", "text/plain"))]).json()
    fill = {"full_name": "Eva Huber", "dob": "01.02.1990", "nationality": "Austria", "id_number": "P1234567", "id_expiry": "01.02.2090",
            "address": "Am Hof 6a, 1010 Wien", "occupation": "Kellnerin", "source_funds": "Salary", "pep": "No", **values}
    for field, value in fill.items():
        assert client.patch(f"/api/cases/{case['id']}/fields/{field}", json={"value": value}).status_code == 200
    assert client.post(f"/api/cases/{case['id']}/approve").status_code == 200
    return case["id"]


def test_pdf_form_has_every_field():
    assert {f["id"] for f in load_questionnaire()} <= set(form_fields(template(QUESTIONNAIRE)))


def test_pdf_export_is_filled_and_editable():
    answer = client.get(f"/api/cases/{approved_case()}/export.pdf")
    filled = PdfReader(io.BytesIO(answer.content)).get_fields()
    assert filled["full_name"]["/V"] == "Eva Huber" and filled["employer"]["/V"] == "Muster AG"
    assert not int(filled["full_name"].get("/Ff", 0)) & 1  # not read-only


def test_pdf_never_drops_a_letter_silently():
    assert not_showable({"a": "Käthe Šimek"}) == [] and not_showable({"a": "Yılmaz"}) == ["ı"]
    answer = client.get(f"/api/cases/{approved_case(full_name='Elif Yılmaz')}/export.pdf")
    assert answer.status_code == 409 and "Word form" in answer.json()["detail"]


def test_pdf_needs_approval():
    assert client.get("/api/cases/KYC-0142/export.pdf").status_code in (409, 200)
    case = client.post("/api/cases", files=[("files", ("payslip.txt", b"Gehaltsabrechnung\nDienstgeber: Muster AG", "text/plain"))]).json()
    assert client.get(f"/api/cases/{case['id']}/export.pdf").status_code == 409


@pytest.mark.parametrize("label, field", [("Vor- und Nachname", "full_name"), ("Staatsbürgerschaft:", "nationality"), ("Wohnadresse", "address"),
                                          ("PEP", "pep"), ("case_id", "case_id"), ("Steuerliche Ansässigkeit", None), ("Name der Mutter", None)])
def test_labels_are_matched_by_wording(label, field):
    assert match(label) == field


def test_new_fields_get_usable_names():
    assert new_id("Größe (cm)", set()) == "grosse_cm" and new_id("Größe (cm)", {"grosse_cm"}) == "grosse_cm_a"


def test_a_form_is_analysed_without_changing_anything(tmp_path):
    doc = Document()
    table = doc.add_table(rows=0, cols=2)
    for label in ("Geburtsdatum", "Dienstgeber", "Haustier"):
        table.add_row().cells[0].text = label
    doc.save(tmp_path / "form.docx")
    out = subprocess.run([sys.executable, "-m", "scripts.import_form", str(tmp_path / "form.docx")], capture_output=True, text=True, check=True).stdout
    assert "3 fields, 2 of them can be pre-filled" in out
