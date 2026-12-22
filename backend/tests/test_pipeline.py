"""Golden test: the synthetic case KYC-0142 must always produce these values.

When a rule changes, this test shows exactly which fields moved. Staff
corrections from the review screen become new golden cases over time.
"""

import json
from datetime import date
from pathlib import Path

import pytest

from app.models import Status
from app.pipeline import run_pipeline
from app.pipeline.extract import job_title, name_last_first, nationality
from app.pipeline.read import classify

SAMPLE = Path(__file__).resolve().parent.parent / "samples" / "kyc-0142"
GOLDEN = Path(__file__).resolve().parent / "golden" / "kyc-0142.json"


TODAY = date(2026, 12, 21)
SETS = {"text": sorted(SAMPLE.glob("*.txt")), "pdf": sorted((SAMPLE.parent / "kyc-0142-pdf").glob("*.pdf")),
        "scan": sorted((SAMPLE.parent / "kyc-0142-scan").glob("*.jpg"))}


def run(paths=SETS["text"], today=TODAY):
    return {f.id: f for f in run_pipeline(paths, today=today).fields}


@pytest.mark.parametrize("kind", SETS)
def test_golden_values_and_statuses(kind):
    """The same case as text, as two-column form PDFs and as worn scans must give the same result."""
    assert len(SETS[kind]) == 3
    expected = json.loads(GOLDEN.read_text(encoding="utf-8"))
    fields = run(SETS[kind])
    assert {fid: {"value": f.value, "status": f.status.value} for fid, f in fields.items()} == expected


def test_every_filled_value_points_at_its_source_line():
    for f in run().values():
        if f.value:
            assert f.source is not None
            assert f.value.split()[0].lower() in f.source.text.lower() or f.id in ("full_name", "nationality", "occupation")


def test_address_conflict_names_both_documents():
    note = run()["address"].note
    assert "Payslip" in note and "Taborstraße 8" in note and "Meldezettel" in note


def test_expired_id_is_flagged():
    f = run(today=date(2032, 1, 1))["id_expiry"]
    assert f.status == Status.FLAGGED and "expired" in f.note


def test_helpers():
    assert name_last_first("HUBER, ANNA MARIA") == "Anna Maria Huber"
    assert nationality("ÖSTERREICH / AUSTRIA") == "Austria"
    assert job_title("Softwareentw. (Senior)") == ("Software developer", 0.74)
    assert classify("x.txt", "Meldebestätigung\nName: ...") == "meldezettel"
    assert name_last_first("MÜLLER-LÜDENSCHEIDT, JEAN-PAUL") == "Jean-Paul Müller-Lüdenscheidt"


def write(tmp_path, name, text):
    path = tmp_path / name
    path.write_text(text, encoding="utf-8")
    return path


def test_value_printed_below_its_label(tmp_path):
    p = write(tmp_path, "a.txt", "Reisepass / Passport\nName:\nDOE, JANE\nDate of birth:\nPassport no.: P1234567\n")
    f = run([p])
    assert f["full_name"].value == "Jane Doe" and f["full_name"].source.line == 3
    assert f["dob"].status == Status.MISSING  # the next label is not the value


def test_title_decides_the_type_not_a_later_mention_or_the_file_name():
    assert classify("passport.txt", "Meldebestätigung\nReisedokument: Reisepass P1234567") == "meldezettel"
    assert classify("passport.txt", "no title here") == "passport"


def test_two_different_people_are_flagged(tmp_path):
    a = write(tmp_path, "a.txt", "Passport\nName: DOE, JANE\n")
    b = write(tmp_path, "b.txt", "Passport\nName: ROE, RICHARD\n")
    f = run([a, b])["full_name"]
    assert f.status == Status.FLAGGED and "same customer" in f.note and "priority" not in f.note
