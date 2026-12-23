"""Documents laid out like the real ones, letters in sentences, and phone photos."""

import io
import json
import random
from datetime import date
from pathlib import Path

import pytest
from PIL import Image

from app.pipeline import run_pipeline
from app.pipeline.extract import dates_in, extract_rules
from app.pipeline.read import Line, Piece, Word, classify
from app.reader.ocr import _compared
from app.reader.photo import even_light, find_page, lay_flat, share_inside
from app.reader.text_model import Box, Reading
from scripts import realistic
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


@pytest.mark.parametrize("letter", LETTERS, ids=lambda line: line["full_name"])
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
    assert [date for _, date in dates_in(raw)] == ([expected] if expected else [])


def test_phone_photo_of_a_whole_case(tmp_path):
    truth, docs = realistic.customer(random.Random(12))
    f = fields(tmp_path, **{name: realistic.photo(pdf, n) for n, (name, pdf) in enumerate(docs.items())})
    wrong = [k for k, v in truth.items() if f[k].value != v]
    assert len(wrong) <= 1 and all(f[k].status.value != "auto" for k in wrong)


def test_page_is_found_in_a_photo_but_not_in_a_scan():
    pdf = realistic.meldezettel(PERSON)
    picture = Image.open(io.BytesIO(realistic.photo(pdf, 3)))
    page = lay_flat(picture, find_page(picture))
    assert abs(page.height / page.width - 297 / 210) < 0.12
    scanned = Image.open(io.BytesIO(scan(pdf, 3))).convert("L")
    assert find_page(scanned) is None and even_light(scanned) is scanned


def compared(first: str, second: str) -> Piece:
    places = tuple((i + 0.5) / len(first) for i in range(len(first)))
    return _compared(Image.new("L", (1000, 1400), 255), Box(100, 140, 300, 170), Reading(first, places, 0.99), second)[1]


def test_engines_that_disagree_lower_the_confidence():
    differs = compared("Žofia Novák", "Zofia Novak")
    assert [w.text for w in differs.words] == ["Žofia", "Novák"] and differs.other == "Zofia Novak" and differs.confidence <= 0.6
    assert compared("Žofia Novák", "").confidence <= 0.6


def test_lost_spaces_are_put_back():
    agrees = compared("1230Wien", "1230 Wien")
    assert [w.text for w in agrees.words] == ["1230", "Wien"] and agrees.confidence > 0.9
    postal, city = agrees.words
    assert 0.1 <= postal.x0 < postal.x1 <= city.x0 + 0.02 and city.x1 <= 0.3


def test_text_outside_the_page_means_it_is_not_the_page():
    corners = [(10, 10), (90, 10), (90, 90), (10, 90)]
    assert share_inside(corners, [(50, 50), (20, 80)]) == 1 and share_inside(corners, [(50, 50), (95, 50)]) == 0.5 and share_inside(corners, []) == 0


def test_translated_label_between_label_and_value():
    """ID cards print the label, below it the same in other languages, and then the value."""
    def line(number: int, y: float, *words: tuple[str, float]) -> Line:
        pieces = tuple(Piece((Word(text, x, x + 0.01 * len(text)),)) for text, x in words)
        return Line("card.pdf", "passport", 1, number, " ".join(t for t, _ in words), (0.1, y, 0.9, y + 0.02), pieces)
    card = [line(1, 0.10, ("Gültig", 0.10), ("bis", 0.165), ("Geburtsdatum", 0.50)), line(2, 0.13, ("/Expiry", 0.10), ("/Birth", 0.50)),
            line(3, 0.16, ("28.04.2033", 0.10), ("03.10.1982", 0.50))]
    assert {c.field: c.value for c in extract_rules(card)} == {"id_expiry": "28.04.2033", "dob": "03.10.1982"}


def test_numbered_points_of_a_dienstzettel(tmp_path):
    file = tmp_path / "dienstzettel.txt"
    file.write_text(
        "Dienstzettel\n"
        "1. Name und Anschrift des Arbeitgebers: Muster AG, Industriestraße 5, 1230 Wien\n"
        "2. Name und Anschrift des Arbeitnehmers: Jörg Weiß, Am Hof 3, 1010 Wien\n"
        "3. Beginn des Dienstverhältnisses: 01.04.2021\n"
        "8. Vorgesehene Verwendung (Tätigkeit): Tischler\n", encoding="utf-8")
    fields = {f.id: f.value for f in run_pipeline([file]).fields}
    assert (fields["full_name"], fields["employer"], fields["occupation"]) == ("Jörg Weiß", "Muster AG", "Tischler")
    assert fields["address"] == "Am Hof 3, 1010 Wien"
