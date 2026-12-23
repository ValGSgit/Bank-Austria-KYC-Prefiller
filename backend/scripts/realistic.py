"""Made-up documents laid out like the real ones, and phone photos of them.

The simple samples print "label: value" on one line. Real documents often do not:
the official Meldezettel has small labels with the value in the box below, the address
split over several boxes, and a field for the name before the first marriage that is
easily mistaken for the name. Payslips have a letterhead and a table. Employers also
confirm employment in a letter, without any labels.

Layouts only: no official artwork, no emblem, and "SAMPLE" on every page.
"""

from __future__ import annotations

import io
import random

import numpy as np
from PIL import Image, ImageFilter
from reportlab.lib.pagesizes import A4
from reportlab.pdfgen.canvas import Canvas

import pypdfium2 as pdfium

FONT = "DejaVuSans"
MONTHS = "Jänner Februar März April Mai Juni Juli August September Oktober November Dezember".split()


class Page:
    def __init__(self, font: str = FONT):
        self.out, self.font = io.BytesIO(), font
        self.c = Canvas(self.out, pagesize=A4, invariant=1)

    def text(self, x: float, y: float, text: str, size: float = 11, font: str | None = None) -> None:
        self.c.setFont(font or self.font, size)
        self.c.drawString(x, A4[1] - y, text)

    def box(self, x: float, y: float, w: float, h: float) -> None:
        self.c.setLineWidth(0.5)
        self.c.rect(x, A4[1] - y - h, w, h)

    def cell(self, x: float, y: float, w: float, label: str, value: str = "", h: float = 34) -> None:
        self.box(x, y, w, h)
        self.text(x + 4, y + 10, label, 7)
        self.text(x + 6, y + 27, value, 11)

    def done(self) -> bytes:
        self.text(56, 800, "SAMPLE DOCUMENT - SYNTHETIC DATA", 8)
        self.c.save()
        return self.out.getvalue()


def passport(t: dict, zone: list[str]) -> bytes:
    p = Page()
    p.text(56, 60, "REPUBLIK ÖSTERREICH", 11)
    p.text(56, 78, "REISEPASS / PASSPORT", 13)
    p.text(230, 104, "Passnummer / Passport No.", 7)
    p.text(230, 118, t["id_number"])
    p.box(56, 100, 140, 180)
    rows = [("Familienname / Surname", t["last"].upper() if t["caps"] else t["last"]), ("Vornamen / Given names", t["first"].upper() if t["caps"] else t["first"]),
            ("Staatsangehörigkeit / Nationality", "ÖSTERREICH / AUSTRIA")]
    for i, (label, value) in enumerate(rows):
        p.text(230, 142 + 34 * i, label, 7)
        p.text(230, 156 + 34 * i, value)
    p.text(230, 244, "Geburtsdatum / Date of birth", 7)
    p.text(230, 258, t["dob"])
    p.text(400, 244, "Geschlecht / Sex", 7)
    p.text(400, 258, "F")
    p.text(230, 278, "Ausstellungsdatum / Date of issue", 7)
    p.text(230, 292, t["issued"])
    p.text(400, 278, "Gültig bis / Date of expiry", 7)
    p.text(400, 292, t["id_expiry"])
    for i, line in enumerate(zone):
        p.text(56, 340 + 20 * i, line, 13, "Courier")
    return p.done()


def meldezettel(t: dict) -> bytes:
    """The order and wording of the boxes follow the form in the Austrian registration law."""
    p = Page()
    p.text(56, 60, "MELDEZETTEL", 16)
    p.text(250, 60, "Zutreffendes bitte ankreuzen!", 8)
    p.cell(56, 80, 480, "FAMILIENNAME oder NACHNAME (in Blockschrift), AKAD. GRAD (abgekürzt)", t["last"].upper())
    p.cell(56, 114, 480, "VORNAME lt. Geburtsurkunde (bei Fremden laut Reisedokument)", t["first"])
    p.cell(56, 148, 480, "Familienname vor der ersten Eheschließung/Eingetragenen Partnerschaft", t["maiden"])
    p.cell(56, 182, 160, "GEBURTSDATUM", t["dob"])
    p.cell(216, 182, 320, "GESCHLECHT", "X weiblich")
    p.cell(56, 216, 480, "STAATSANGEHÖRIGKEIT", "X Österreich")
    p.text(56, 272, "ANMELDUNG der Unterkunft in", 9)
    p.cell(56, 280, 270, "Straße (Platz) bzw. Ort ohne Straßennamen", t["street"])
    p.cell(326, 280, 70, "Haus Nr.", t["house"])
    p.cell(396, 280, 70, "Stiege", t["stair"])
    p.cell(466, 280, 70, "Tür Nr.", t["door"])
    p.cell(56, 314, 110, "Postleitzahl", t["postal"])
    p.cell(166, 314, 370, "Ortsgemeinde, Bundesland", "Wien, Wien")
    if t["moved"]:
        p.text(56, 370, "ABMELDUNG der Unterkunft in", 9)
        p.cell(56, 378, 270, "Straße (Platz) bzw. Ort ohne Straßennamen", "Alte Gasse")
        p.cell(326, 378, 70, "Haus Nr.", "99")
        p.cell(396, 378, 70, "Stiege")
        p.cell(466, 378, 70, "Tür Nr.", "1")
        p.cell(56, 412, 110, "Postleitzahl", "4020")
        p.cell(166, 412, 370, "Ortsgemeinde, Bundesland", "Linz, Oberösterreich")
    return p.done()


def meldebestaetigung(t: dict) -> bytes:
    p = Page()
    p.text(56, 60, "Bestätigung der Meldung aus dem Zentralen Melderegister", 13)
    p.text(56, 78, "Meldebestätigung", 11)
    for i, (label, value) in enumerate([("Familienname", t["last"]), ("Vorname", t["first"]), ("Geburtsdatum", t["dob"]), ("Geburtsort", "Graz"),
                                        ("Hauptwohnsitz", t["address"]), ("gemeldet seit", "01.03.2019")]):
        p.text(56, 120 + 22 * i, label)
        p.text(220, 120 + 22 * i, value)
    return p.done()


def payslip(t: dict) -> bytes:
    p = Page()
    p.text(56, 56, t["employer"], 14)
    p.text(56, 72, "Industriestraße 5, 1230 Wien", 9)
    p.text(56, 110, "Frau", 10)
    p.text(56, 124, f"{t['first']} {t['last']}")
    p.text(56, 138, f"{t['street']} {t['number']}")
    p.text(56, 152, f"{t['postal']} Wien")
    p.text(56, 190, "Gehaltsabrechnung November 2026", 13)
    for x, w, label, value in ((56, 90, "Personalnummer", "10482"), (146, 120, "SV-Nummer", "0000 010101"), (266, 90, "Eintritt", "01.04.2021"), (356, 180, t["job_label"], t["occupation"])):
        p.cell(x, 200, w, label, value)
    for i, (label, value) in enumerate((("Grundgehalt", "[AMOUNT]"), ("Sozialversicherung", "[AMOUNT]"), ("Lohnsteuer", "[AMOUNT]"), ("Auszahlungsbetrag", "[AMOUNT]"))):
        p.text(56, 270 + 18 * i, label)
        p.text(460, 270 + 18 * i, value)
    return p.done()


LETTERS = [
    ["wir bestätigen, dass Frau {name}, geboren am {dob},", "seit 01.04.2021 bei der {employer}", "als {job} beschäftigt ist.", "Das Dienstverhältnis ist unbefristet und ungekündigt."],
    ["Frau {name} steht seit April 2021 in einem", "aufrechten Dienstverhältnis zu unserem Unternehmen, der {employer}.", "Sie ist in der Funktion {job} tätig."],
    ["hiermit wird bescheinigt, dass {name}", "in unserem Betrieb ({employer}) angestellt ist.", "Verwendung laut Dienstvertrag: {job}. Es liegt keine Kündigung vor."],
]


def letter(t: dict) -> bytes:
    p = Page()
    p.text(56, 60, t["employer"], 14)
    p.text(56, 76, "Personalabteilung · Industriestraße 5 · 1230 Wien", 9)
    p.text(56, 130, "Arbeitsbestätigung", 14)
    p.text(56, 160, "Sehr geehrte Damen und Herren,")
    for i, line in enumerate(t["letter"]):
        p.text(56, 190 + 20 * i, line.format(name=f"{t['first']} {t['last']}", dob=t["dob"], employer=t["employer"], job=t["occupation"]))
    p.text(56, 330, "Mit freundlichen Grüßen")
    return p.done()


FIRST = ["Jörg", "Anna Maria", "Günther", "Zoë", "Björn", "Lukas", "Käthe", "Mira", "Eva", "Paul"]
LAST = ["Größwang", "Müller-Lüdenscheidt", "Süßmayr", "Huber", "Öllinger", "Weiß", "Gruber", "Bauer", "Lechner", "Kovač"]
STREETS = ["Weißgerberlände", "Praterstraße", "Landstraßer Hauptstraße", "Am Hof", "Mariahilfer Straße"]
EMPLOYERS = ["Süßmayr & Söhne GmbH", "Example Tech GmbH", "Bäckerei Öllinger KG", "Muster AG", "Größwang Bau GmbH"]
JOBS = ["Buchhalterin", "Tischler", "Krankenpfleger", "Verkäuferin", "Projektleiterin", "Kellner"]


def customer(r: random.Random, forms: tuple | None = None) -> tuple[dict, dict[str, bytes]]:
    from scripts.make_samples import zone
    from scripts.measure_scans import spelled  # here, because the two files use each other

    def day(a: int, b: int) -> str:
        return f"{r.randint(1, 28):02}.{r.randint(1, 12):02}.{r.randint(a, b)}"
    t = {
        "first": r.choice(FIRST), "last": r.choice(LAST), "maiden": r.choice(("", "", "Altmann")), "dob": day(1945, 2006), "issued": day(2019, 2025),
        "id_number": f"{r.choice('PUZ')}{r.randint(10**6, 10**7 - 1)}", "id_expiry": day(2028, 2035), "street": r.choice(STREETS), "house": str(r.randint(1, 180)),
        "stair": r.choice(("", "1", "2")), "door": r.choice(("", "4", "17")), "postal": str(r.choice((1020, 1030, 1150, 1070))),
        "employer": r.choice(EMPLOYERS), "occupation": r.choice(JOBS), "job_label": r.choice(("Tätigkeit", "Verwendung", "Funktion", "Berufsbezeichnung")),
        "letter": r.choice(LETTERS), "caps": r.random() < 0.5, "moved": r.random() < 0.5,
    }
    t["number"] = "/".join(x for x in (t["house"], t["stair"], t["door"]) if x)
    t["address"] = f"{t['street']} {t['number']}, {t['postal']} Wien"
    truth = {"full_name": f"{t['first']} {t['last']}", "nationality": "Austria", **{k: t[k] for k in ("dob", "id_number", "id_expiry", "address", "employer", "occupation")}}
    z = zone(spelled(t["last"]), spelled(t["first"]), t["id_number"], t["dob"], t["id_expiry"])
    home, income = forms or (r.choice((meldezettel, meldebestaetigung)), r.choice((payslip, letter)))
    return truth, {"passport": passport(t, z), "wohnsitz": home(t), "einkommen": income(t)}


def photo(pdf: bytes, seed: int, strength: float = 1.0) -> bytes:
    """What a phone makes of a page on a table: at an angle, unevenly lit, a shadow, slightly soft."""
    r, noise = random.Random(seed), np.random.default_rng(seed)
    page = pdfium.PdfDocument(pdf)[0].render(scale=230 / 72).to_pil().convert("RGB")
    width, height = 3000, 4000
    margin = 0.05
    corners = [(x * width + r.uniform(-1, 1) * 0.035 * strength * width, y * height + r.uniform(-1, 1) * 0.035 * strength * height)
               for x, y in ((margin, margin), (1 - margin, margin), (1 - margin, 1 - margin), (margin, 1 - margin))]
    # Pillow wants the way back: from the photo to the page.
    source = [(0, 0), (page.width, 0), (page.width, page.height), (0, page.height)]
    a = [row for (x, y), (u, v) in zip(corners, source) for row in ((x, y, 1, 0, 0, 0, -u * x, -u * y), (0, 0, 0, x, y, 1, -v * x, -v * y))]
    back = np.linalg.solve(np.array(a, float), np.array(source, float).reshape(8))
    table = Image.fromarray(noise.integers(0, 40, (height // 40, width // 40, 1), dtype="uint8").repeat(3, 2)).resize((width, height), Image.BICUBIC)
    table = Image.eval(table, lambda v: v + 60)
    mask = Image.new("L", page.size, 255).transform((width, height), Image.PERSPECTIVE, back, Image.BILINEAR)
    table.paste(page.transform((width, height), Image.PERSPECTIVE, back, Image.BICUBIC), (0, 0), mask)
    small = np.linspace(0, 1, 100)
    light = 1 - 0.35 * strength * (small[None, :] * r.random() + small[:, None] * r.random())
    edge = r.uniform(0.2, 0.8)
    light = light * (1 - 0.3 * strength / (1 + np.exp(-(small[:, None] + small[None, :] * r.uniform(-0.5, 0.5) - edge) * 25)))  # the photographer's shadow
    light = np.asarray(Image.fromarray((light * 255).astype("uint8")).resize((width, height), Image.BICUBIC), "float32") / 255
    tint = np.array([1.0, 0.96, 0.88], "float32")
    pixels = np.asarray(table.filter(ImageFilter.GaussianBlur(1.1 * strength)), "float32") * light[..., None] * tint
    pixels += noise.normal(0, 6 * strength, (height, width, 1)).astype("float32")
    out = io.BytesIO()
    Image.fromarray(pixels.clip(0, 255).astype("uint8")).save(out, "JPEG", quality=82)
    return out.getvalue()
