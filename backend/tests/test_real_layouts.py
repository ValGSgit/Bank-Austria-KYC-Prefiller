"""Documents laid out like the real ones, letters in sentences, and phone photos."""

import io
import json
import random
from datetime import date
from pathlib import Path

import pytest
from PIL import Image

from app import reader
from app.pipeline import run_pipeline
from app.pipeline.extract import extract_rules, printed_date
from app.pipeline.read import Line, classify
from scripts import measure_scans, realistic  # measure_scans registers the font
from scripts.make_samples import scan

LETTERS = json.loads((Path(__file__).parent / "letters.json").read_text(encoding="utf-8"))
TODAY = date(2026, 12, 23)
PERSON = {"first": "Eva", "last": "Süßmayr", "maiden": "Altmann", "dob": "05.06.1990", "street": "Praterstraße", "house": "21", "stair": "2", "door": "4",
          "postal": "1020", "moved": True, "address": "Praterstraße 21/2/4, 1020 Wien"}


def fields(folder, **files):
    paths = []
    for name, data in files.items():
        paths.append(folder / f"{name}.{'pdf' if data.startswith(b'%PDF') else 'jpg'}")
        paths[-1].write_bytes(data)
    return {f.id: f for f in run_pipeline(paths, today=TODAY).fields}


def test_official_form_with_boxes(tmp_path):
    f = fields(tmp_path, form=realistic.meldezettel(PERSON))
    assert f["full_name"].value == "Eva Süssmayr"  # printed in capitals, not the name before the marriage
    assert "stand for ß" in f["full_name"].note
    assert f["dob"].value == "05.06.1990"
    assert f["address"].value == PERSON["address"]  # the new address, not the one the customer leaves


def test_only_the_address_someone_leaves(tmp_path):
    page = realistic.Page()
    page.text(56, 60, "MELDEZETTEL", 16)
    page.text(56, 100, "ABMELDUNG der Unterkunft in", 9)
    for x, w, label, value in ((56, 270, "Straße (Platz) bzw. Ort ohne Straßennamen", "Alte Gasse"), (326, 70, "Haus Nr.", "99")):
        page.cell(x, 110, w, label, value)
    page.cell(56, 144, 110, "Postleitzahl", "4020")
    page.cell(166, 144, 370, "Ortsgemeinde, Bundesland", "Linz, Oberösterreich")
    assert fields(tmp_path, form=page.done())["address"].status.value == "missing"


def test_address_from_boxes_on_a_scan_is_always_checked(tmp_path):
    f = fields(tmp_path, form=scan(realistic.meldezettel(PERSON), seed=1))
    assert f["address"].status.value == "flagged" and "several boxes" in f["address"].note


@pytest.mark.parametrize("letter", LETTERS, ids=lambda l: l["full_name"])
def test_letters_never_look_certain(letter):
    kind = classify("x.pdf", "\n".join(letter["text"]))
    assert kind == "payslip"
    for c in extract_rules([Line("x.pdf", kind, 1, n, t) for n, t in enumerate(letter["text"], 1)]):
        assert c.value == letter[c.field] or c.note, c  # a wrong value must carry a doubt


def test_letters_are_mostly_right():
    right = 0
    for letter in LETTERS:
        found = {c.field: c.value for c in extract_rules([Line("x.pdf", "payslip", 1, n, t) for n, t in enumerate(letter["text"], 1)])}
        right += sum(found.get(k) == letter[k] for k in ("full_name", "employer", "occupation"))
    assert right >= 93  # of 96; fewer means a rule got worse


@pytest.mark.parametrize("raw, expected", [("05.06.2003", "05.06.2003"), ("05 06 2003", "05.06.2003"), ("05 JUN 2003", "05.06.2003"),
                                           ("05 MÄR/MAR 2003", "05.03.2003"), ("05 XYZ 2003", None), ("soon", None)])
def test_printed_dates(raw, expected):
    assert printed_date(raw) == expected


def test_phone_photo_of_a_whole_case(tmp_path):
    truth, docs = realistic.customer(random.Random(12))
    f = fields(tmp_path, **{name: realistic.photo(pdf, n) for n, (name, pdf) in enumerate(docs.items())})
    wrong = [k for k, v in truth.items() if f[k].value != v]
    assert len(wrong) <= 1 and all(f[k].status.value != "auto" for k in wrong)


def test_page_is_cut_out_of_a_photo_but_a_scan_is_left_alone():
    pdf = realistic.meldezettel(PERSON)
    picture = Image.open(io.BytesIO(realistic.photo(pdf, 3))).convert("L")
    page = reader._cut_out_page(picture)
    assert page is not picture and abs(page.height / page.width - 297 / 210) < 0.12
    scanned = Image.open(io.BytesIO(scan(pdf, 3))).convert("L")
    assert reader._cut_out_page(scanned) is scanned and reader._even_light(scanned) is scanned


def test_engines_that_disagree_lower_the_confidence():
    class Other:
        def read(self, strip):
            return "Žofia Novák"

    row = {"text": "Zofia Novak", "words": [["Zofia", 0.1, 0.2, 0.1, 0.12], ["Novak", 0.205, 0.3, 0.1, 0.12]], "box": [0.1, 0.1, 0.3, 0.12], "conf": 0.96}
    reader._read_twice(Image.new("L", (1000, 1400), 255), [row], Other())
    assert row["text"] == "Žofia Novák" and row["others"] == ["Zofia Novak"] and row["conf"] <= 0.6
    assert [w[0] for w in row["words"]] == ["Žofia", "Novák"]


def test_lost_spaces_are_put_back():
    assert reader._divide("1230Wien", ["1230", "Wien"]) == ["1230", "Wien"]
    assert reader._divide("Größwang", ["Grö", "wang"])  # another cut, but nothing is lost
    assert "".join(reader._divide("Größwang", ["Grö", "wang"])) == "Größwang"
