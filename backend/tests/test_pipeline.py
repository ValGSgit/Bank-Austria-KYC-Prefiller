"""Golden test: the synthetic case KYC-0142 must always produce these values.

When a rule changes, this test shows exactly which fields moved. Staff
corrections from the review screen become new golden cases over time.
"""

import json
from datetime import date
from pathlib import Path

from app.models import Status
from app.pipeline import run_pipeline
from app.pipeline.extract import job_title, name_last_first, nationality
from app.pipeline.read import classify

SAMPLE = Path(__file__).resolve().parent.parent / "samples" / "kyc-0142"
GOLDEN = Path(__file__).resolve().parent / "golden" / "kyc-0142.json"


def run():
    _, fields = run_pipeline(sorted(SAMPLE.glob("*.txt")), today=date(2026, 12, 21))
    return {f.id: f for f in fields}


def test_golden_values_and_statuses():
    expected = json.loads(GOLDEN.read_text(encoding="utf-8"))
    fields = run()
    for fid, exp in expected.items():
        assert fields[fid].value == exp["value"], fid
        assert fields[fid].status.value == exp["status"], fid


def test_every_filled_value_points_at_its_source_line():
    for f in run().values():
        if f.value:
            assert f.source is not None
            assert f.value.split()[0].lower() in f.source.text.lower() or f.id in ("full_name", "nationality", "occupation")


def test_address_conflict_names_both_documents():
    note = run()["address"].note
    assert "Payslip" in note and "Taborstraße 8" in note and "Meldezettel" in note


def test_expired_id_is_flagged():
    _, fields = run_pipeline(sorted(SAMPLE.glob("*.txt")), today=date(2032, 1, 1))
    f = {x.id: x for x in fields}["id_expiry"]
    assert f.status == Status.FLAGGED and "expired" in f.note


def test_helpers():
    assert name_last_first("HUBER, ANNA MARIA") == "Anna Maria Huber"
    assert nationality("ÖSTERREICH / AUSTRIA") == "Austria"
    assert job_title("Softwareentw. (Senior)") == ("Software developer", 0.74)
    assert classify("x.txt", "Meldebestätigung\nName: ...") == "meldezettel"
