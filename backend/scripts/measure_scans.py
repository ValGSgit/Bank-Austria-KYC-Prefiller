"""Measures how well scans are pre-filled, on made-up customers.

What matters in KYC is not only how many values are right, but whether a wrong
one is ever presented as fine. So every value ends up in one of these groups:

- right, filled automatically
- right, but a person is asked to check
- wrong or empty, and a person is told
- WRONG AND NOT FLAGGED: must be as close to zero as possible

Simple layouts print "label: value" on one line. Real layouts are arranged like the
official forms, payslips and letters (scripts/realistic.py), and also photographed.

Run from backend/: python -m scripts.measure_scans [customers] [first words of a set]
"""

import random
import sys
import tempfile
import time
from collections import Counter, defaultdict
from concurrent.futures import ThreadPoolExecutor
from datetime import date
from pathlib import Path

from app.pipeline import run_pipeline
from scripts.make_samples import FONT, form_pdf, scan, spelled, zone
from scripts.realistic import customer as realistic_customer
from scripts.realistic import photo

FIRST = ["Jörg", "Žofia", "Anna Maria", "Günther", "Zoë", "François", "Björn", "Lukas", "Šárka", "Käthe", "José", "Mira"]
LAST = ["Größwang", "Müller-Lüdenscheidt", "Yılmaz", "Süßmayr", "Novák", "Huber", "Öllinger", "Weiß", "Kovačević", "Gruber", "Płatek", "Bauer"]
STREETS = ["Weißgerberlände 38/2/17", "Praterstraße 21/4", "Landstraßer Hauptstraße 71/1", "Am Hof 6a", "Mariahilfer Straße 112/3/9"]
EMPLOYERS = ["Süßmayr & Söhne GmbH", "Example Tech GmbH", "Bäckerei Öllinger KG", "Muster AG", "Größwang Bau GmbH"]
JOBS = ["Buchhalterin", "Tischler", "Krankenpfleger", "Verkäuferin", "Projektleiter"]
GOOD, TYPICAL, POOR = (300, 0.4, 75), (200, 1.4, 45), (150, 2.5, 30)  # dpi, tilt, JPEG quality
SETS = {
    "simple layout, good scan": ("simple", GOOD), "simple layout, typical scan": ("simple", TYPICAL), "simple layout, poor scan": ("simple", POOR),
    "real layout, PDF": ("real", None), "real layout, typical scan": ("real", TYPICAL), "real layout, poor scan": ("real", POOR),
    "real layout, phone photo": ("real", 1.0), "real layout, bad phone photo": ("real", 1.7),
}


def customer(r: random.Random) -> tuple[dict, dict[str, bytes]]:
    first, last = r.choice(FIRST), r.choice(LAST)
    def day(a, b): return f"{r.randint(1, 28):02}.{r.randint(1, 12):02}.{r.randint(a, b)}"
    truth = {
        "full_name": f"{first} {last}", "dob": day(1945, 2006), "nationality": "Austria",
        "id_number": f"{r.choice('PUZ')}{r.randint(10**6, 10**7 - 1)}", "id_expiry": day(2028, 2035),
        "address": f"{r.choice(STREETS)}, {r.choice((1020, 1030, 1150, 1070))} Wien",
        "employer": r.choice(EMPLOYERS), "occupation": r.choice(JOBS),
    }
    t = truth
    z = zone(spelled(last), spelled(first), t["id_number"], t["dob"], t["id_expiry"])
    docs = {
        "passport": form_pdf(["Reisepass / Passport", f"Name: {last}, {first}", "Nationality: ÖSTERREICH / AUSTRIA",
                              f"Date of birth: {t['dob']}", f"Passport no.: {t['id_number']}", f"Date of expiry: {t['id_expiry']}"], z, FONT),
        "meldezettel": form_pdf(["Meldebestätigung", f"Name: {last}, {first}", f"Geburtsdatum: {t['dob']}", f"Adresse: {t['address']}"], font=FONT),
        "payslip": form_pdf(["Gehaltsabrechnung 11/2026", f"Dienstgeber: {t['employer']}", f"Dienstnehmer: {first} {last}",
                             f"Tätigkeit: {t['occupation']}"], font=FONT),
    }
    return truth, docs


def as_file(pdf: bytes, seed: int, kind: tuple | float | None) -> tuple[bytes, str]:
    if kind is None:
        return pdf, ".pdf"
    return (photo(pdf, seed, kind) if isinstance(kind, float) else scan(pdf, seed, *kind)), ".jpg"


OUTCOMES = ("right, automatic", "right, to check", "wrong, flagged", "WRONG, NOT FLAGGED")


def measure(name: str, count: int) -> tuple[Counter, list[str], dict[str, Counter], float]:
    layout, kind = SETS[name]
    r, groups, silent, by_field = random.Random(name), Counter(), [], defaultdict(Counter)

    def one(job):
        truth, images = job
        with tempfile.TemporaryDirectory() as tmp:
            paths = []
            for file, (data, ending) in images.items():
                paths.append(Path(tmp) / f"{file}{ending}")
                paths[-1].write_bytes(data)
            return truth, {f.id: f for f in run_pipeline(paths, today=date(2026, 12, 22)).fields}

    jobs = []
    for n in range(count):  # PDFium is not thread-safe, so the scans are made up front
        truth, docs = (customer if layout == "simple" else realistic_customer)(r)
        jobs.append((truth, {k: as_file(pdf, n * 10 + i, kind) for i, (k, pdf) in enumerate(docs.items())}))
    started = time.time()
    with ThreadPoolExecutor(2) as pool:
        for truth, fields in pool.map(one, jobs):
            for fid, value in truth.items():
                f = fields[fid]
                ok, told = f.value == value, f.status.value != "auto"
                outcome = "right, automatic" if ok and not told else "right, to check" if ok else "wrong, flagged" if told else "WRONG, NOT FLAGGED"
                groups[outcome] += 1
                by_field[fid][outcome] += 1
                if not ok and not told:
                    silent.append(f"{fid}: {value!r} read as {f.value!r}")
    return groups, silent, by_field, (time.time() - started) / count


if __name__ == "__main__":
    all_fields: dict[str, Counter] = defaultdict(Counter)
    customers = int(sys.argv[1]) if len(sys.argv) > 1 else 40
    for name in (n for n in SETS if n.startswith(" ".join(sys.argv[2:]))):
        g, wrong, by_field, seconds = measure(name, customers)
        for fid, tally in by_field.items():
            all_fields[fid] += tally
        total = sum(g.values())
        print(f"\n{name}: {total} values from {customers} customers, {seconds:.1f} s per customer")
        for k in OUTCOMES:
            print(f"  {k:20} {g[k]:4}  {100 * g[k] / total:5.1f}%")
        print("  wrong by field:", {fid: tally["wrong, flagged"] + tally["WRONG, NOT FLAGGED"] for fid, tally in by_field.items()})
        for line in wrong[:15]:
            print("   ", line)
        sys.stdout.flush()
    print("\nBy field, all rows together")
    for fid, tally in all_fields.items():
        total = sum(tally.values())
        print(f"  {fid:12} {total:4} values   " + "   ".join(f"{k} {100 * tally[k] / total:.1f}%" for k in OUTCOMES))
