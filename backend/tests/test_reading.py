"""Scans, machine-readable zones, and the isolation of the reader process."""

import io
import subprocess
import sys
from datetime import date

import pytest
from reportlab.pdfgen.canvas import Canvas

from app import settings
from app.pipeline import read, run_pipeline
from app.pipeline.mrz import Zone, read_zone, same_name
from app.pipeline.read import DocumentUnreadable, Line, read_documents
from app.reader import job
from scripts.make_samples import FONT, form_pdf, scan, zone

TODAY = date(2026, 12, 22)
PASSPORT = ["Reisepass / Passport", "Name: HUBER, ANNA MARIA", "Date of birth: 14.03.1991", "Passport no.: P4821937", "Date of expiry: 02.09.2031"]
ZONE = zone("HUBER", "ANNA MARIA", "P4821937", "14.03.1991", "02.09.2031")


def save(tmp_path, name, data):
    path = tmp_path / name
    path.write_bytes(data)
    return path


def fields(*paths):
    return {f.id: f for f in run_pipeline(list(paths), today=TODAY).fields}


def lines(texts):
    return [Line("p.pdf", "passport", 1, n, t) for n, t in enumerate(texts, 1)]


# --- machine-readable zone ---

def test_icao_specimen():
    """The specimen printed in ICAO Doc 9303."""
    z = read_zone(lines(["P<UTOERIKSSON<<ANNA<MARIA<<<<<<<<<<<<<<<<<<<", "L898902C36UTO7408122F1204159ZE184226B<<<<<10"]))
    assert {k: v[0] for k, v in z.values.items()} == {
        "full_name": "Anna Maria Eriksson", "id_number": "L898902C3", "dob": "12.08.1974", "id_expiry": "15.04.2012"}


def test_id_card_specimen():
    z = read_zone(lines(["I<UTOD231458907<<<<<<<<<<<<<<<", "7408122F1204159UTO<<<<<<<<<<<6", "ERIKSSON<<ANNA<MARIA<<<<<<<<<<"]))
    assert z.values["id_number"][0] == "D23145890" and z.values["dob"][0] == "12.08.1974" and z.values["full_name"][0] == "Anna Maria Eriksson"


def test_a_wrong_digit_in_the_zone_is_noticed():
    broken = [ZONE[0], ZONE[1].replace("P4821937", "P4821987")]
    zone = read_zone(lines(broken))
    assert "id_number" not in zone.values and zone.unproven["id_number"][0] == "P4821987"


def test_one_lucky_check_digit_is_not_proof(tmp_path, monkeypatch):
    """Garbage can fit one digit by chance. It must not replace what the page prints."""
    from app import pipeline
    monkeypatch.setattr(pipeline, "read_zone", lambda ls: Zone(values={"id_number": ("UIBABISL", ls[-1])}))
    f = fields(save(tmp_path, "p.jpg", scan(form_pdf(PASSPORT, ZONE), seed=2)))["id_number"]
    assert f.value == "P4821937" and f.status.value == "flagged"


def test_letter_read_as_digit_is_settled_by_the_check_digit():
    z = zone("HUBER", "ANNA", "Z6330583", "14.03.1991", "02.09.2031")
    assert read_zone(lines([z[0], "2" + z[1][1:]])).values["id_number"][0] == "Z6330583"


def test_names_compare_in_zone_spelling():
    assert same_name("Jörg Müller-Lüdenscheidt", "LUEDENSCHEIDT MUELLER JOERG")
    assert same_name("Šárka Płatek", "PLATEK SARKA") and not same_name("Anna Huber", "Eva Huber")


def test_long_numbers_and_larger_cards():
    card = read_zone(lines(["IDBRDIT920ZH89<249<<<<<<<<<<<<", "8203106M3304282BRD<<<<<<<<<<<8", "KREUSEL<<SIEGBERT<<<<<<<<<<<<<"]))
    assert card.values["id_number"][0] == "IT920ZH8924" and card.country == "BRD"
    larger = read_zone(lines(["IDPILFOUQUET<GIRARD<<ALPHONSE<THOMAS", "NH1N7AV839PIL4801250M3110304<<<<<<<0"]))
    assert larger.values["id_number"][0] == "NH1N7AV83" and larger.name_is_cut


def test_a_heading_in_capitals_is_not_a_code_line():
    assert read_zone(lines(["PASPOORT KONINKRIJK DER LEMON KINGDOM OF THE LEMON", *ZONE])).values["id_number"][0] == "P4821937"


# --- checks against the zone ---

def test_unknown_title_with_a_zone_is_a_passport(tmp_path):
    """Any country's passport is one, whatever its title says. This once ended in an error."""
    f = fields(save(tmp_path, "x.jpg", scan(form_pdf(["Útlevél", "Name: HUBER, ANNA MARIA", "14.03.1991"], ZONE), seed=6)))
    assert f["dob"].value == "14.03.1991" and f["dob"].status.value == "auto"  # in print without a label, and in the zone
    assert f["id_number"].value == "P4821937" and "machine-readable zone" in f["id_number"].note  # in the zone only


def test_names_from_other_countries_are_always_checked(tmp_path):
    foreign = [ZONE[0].replace("P<AUT", "P<FRA"), ZONE[1].replace("AUT", "FRA")]
    f = fields(save(tmp_path, "x.jpg", scan(form_pdf(PASSPORT, foreign), seed=7)))
    assert f["full_name"].status.value == "flagged" and "another country" in f["full_name"].note
    assert f["dob"].status.value == "auto"

# --- scans ---

def test_scan_without_a_second_source_is_never_filled_silently(tmp_path):
    p = save(tmp_path, "p.jpg", scan(form_pdf(PASSPORT), seed=1))
    f = fields(p)
    assert f["id_number"].value == "P4821937"
    assert f["id_number"].status.value == "flagged" and "second source" in f["id_number"].note


def test_zone_confirms_and_contradicts(tmp_path):
    good = fields(save(tmp_path, "a.jpg", scan(form_pdf(PASSPORT, ZONE), seed=2)))["id_number"]
    assert good.status.value == "auto"
    forged = [line.replace("P4821937", "P4821987") for line in PASSPORT]
    f = fields(save(tmp_path, "b.jpg", scan(form_pdf(forged, ZONE), seed=3)))["id_number"]
    assert f.status.value == "flagged"
    assert "P4821937" in f.value + f.note and "P4821987" in f.value + f.note  # staff see both numbers


def test_sideways_scan_is_turned(tmp_path):
    from PIL import Image
    image = Image.open(io.BytesIO(scan(form_pdf(PASSPORT, ZONE), seed=4))).rotate(90, expand=True)
    out = io.BytesIO()
    image.save(out, "JPEG", quality=80)
    assert fields(save(tmp_path, "p.jpg", out.getvalue()))["id_number"].value == "P4821937"


def test_lost_accent_in_a_name_is_flagged(tmp_path):
    pdf = form_pdf(["Meldebestätigung", "Name: Huber, François", "Geburtsdatum: 14.03.1991"], font=FONT)
    f = fields(save(tmp_path, "m.jpg", scan(pdf, seed=5)))["full_name"]
    assert f.status.value == "flagged"


def test_value_position_on_a_scan(tmp_path):
    f = fields(save(tmp_path, "p.jpg", scan(form_pdf(PASSPORT, ZONE), seed=2)))
    assert f["full_name"].source.box[0] > 0.45 and f["id_number"].source.box[0] > 0.45


def test_page_position_and_image_are_kept(tmp_path):
    result = run_pipeline([save(tmp_path, "p.pdf", form_pdf(PASSPORT))], today=TODAY)
    x0, y0, x1, y1 = next(f for f in result.fields if f.id == "dob").source.box
    assert 0.48 < x0 < x1 < 0.6 and 0.1 < y0 < y1 < 0.25  # the date in the right column, without its label
    assert result.images[(0, 1)].startswith(b"\xff\xd8\xff")


# --- hostile and broken files ---

def test_hidden_text_in_a_pdf_is_flagged(tmp_path):
    """The file's text says one number, the page shows another."""
    out = io.BytesIO()
    c = Canvas(out)
    c.drawString(72, 700, "Reisepass / Passport")
    c.drawString(72, 660, "Passport no.: P1111111")
    t = c.beginText(72, 620)
    t.setTextRenderMode(3)  # invisible
    t.textLine("Date of expiry: 02.09.2031")
    c.drawText(t)
    c.save()
    f = fields(save(tmp_path, "p.pdf", out.getvalue()))
    assert "differs from what the page shows" in f["id_expiry"].note
    assert f["id_number"].status.value == "auto"
    # Stored words may stand elsewhere than the shown ones, so the whole line is marked.
    assert f["id_expiry"].source.box[0] < 0.15 < f["id_number"].source.box[0]


def test_the_broken_file_is_named(tmp_path):
    good, bad = save(tmp_path, "good.pdf", form_pdf(PASSPORT)), save(tmp_path, "bad.pdf", b"%PDF-1.7 nonsense")
    with pytest.raises(DocumentUnreadable, match=r"bad\.pdf"):
        read_documents([good, bad])


def test_two_documents_in_one_file(tmp_path):
    import pypdfium2 as pdfium
    both = pdfium.PdfDocument.new()
    for part in (form_pdf(PASSPORT), form_pdf(["Meldebestätigung", "Reisedokument: Reisepass", "Adresse: Ring 1, 1010 Wien"])):
        both.import_pages(pdfium.PdfDocument(part))
    out = io.BytesIO()
    both.save(out)
    f = fields(save(tmp_path, "all.pdf", out.getvalue()))
    assert f["id_number"].value == "P4821937" and f["address"].value == "Ring 1, 1010 Wien"


def test_reader_gets_no_secrets_and_stops_in_time(tmp_path, monkeypatch):
    seen = {}

    class Hanging:
        pid, returncode = 2**22 + 1, None

        def __init__(self, command, env, **_):
            seen.update(env)

        def communicate(self, timeout=None):
            if timeout is not None:
                raise subprocess.TimeoutExpired("reader", timeout)

        def kill(self):
            seen["killed"] = "yes"

    monkeypatch.setenv("KYC_DATABASE", "secret-place")
    monkeypatch.setattr(job.subprocess, "Popen", Hanging)
    monkeypatch.setattr(job.os, "killpg", lambda *_: None)
    with pytest.raises(DocumentUnreadable, match="too long"):
        read_documents([save(tmp_path, "p.pdf", form_pdf(PASSPORT))])
    assert seen["killed"] and not [k for k in seen if k.startswith("KYC")]


def test_reader_output_is_not_trusted(tmp_path, monkeypatch):
    path = save(tmp_path, "p.pdf", form_pdf(PASSPORT))
    monkeypatch.setattr(settings, "OCR_LANGUAGE", "no-such-language")  # Tesseract fails, the process ends with an error
    with pytest.raises(DocumentUnreadable, match="could not be read"):
        read_documents([path])


@pytest.mark.skipif(sys.platform != "linux", reason="network namespaces are a Linux feature")
def test_reader_has_no_network():
    code = ("import socket\nfrom app.reader.__main__ import leave_network\nserver = socket.create_server(('127.0.0.1', 0))\n"
            "if not leave_network(): print('not possible here'); raise SystemExit\n"
            "try: socket.create_connection(server.getsockname(), 2); print('connected')\nexcept OSError: print('cut off')")
    out = subprocess.run([sys.executable, "-c", code], capture_output=True, text=True, timeout=30).stdout.strip()
    if out == "not possible here":
        pytest.skip("this system does not allow it; the application logs a warning")
    assert out == "cut off"


def test_a_reader_that_floods_or_points_elsewhere_is_stopped(tmp_path, monkeypatch):
    path = save(tmp_path, "p.pdf", form_pdf(PASSPORT))
    monkeypatch.setattr(read, "MAX_RESULT", 100)
    with pytest.raises(DocumentUnreadable, match="could not be read"):
        read_documents([path])
    monkeypatch.undo()
    monkeypatch.setattr(read, "MAX_IMAGE", 100)
    with pytest.raises(DocumentUnreadable, match="could not be read"):
        read_documents([path])
