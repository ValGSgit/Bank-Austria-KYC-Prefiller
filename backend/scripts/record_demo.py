"""Records what the real service does with sample documents, for the demo page.

The demo page (frontend/demo) runs without a server. It shows cases exactly as
the service read them, and repeats the review rules in the browser. This script
writes the readings, and a transcript of requests with the service's real
answers; frontend/test/demo.test.js replays the transcript, so the two cannot
drift apart unnoticed.

Run from backend/: python -m scripts.record_demo
"""

import base64
import io
import json
import random
import tempfile
import zlib
from itertools import combinations
from pathlib import Path
from zipfile import ZipFile

import pypdfium2 as pdfium
from fastapi.testclient import TestClient
from PIL import Image
from reportlab.lib.utils import ImageReader
from reportlab.pdfgen.canvas import Canvas

from app import settings
from app.export_docx import TEMPLATES
from app.main import app
from app.pipeline import run_pipeline
from scripts import realistic  # measure_scans registers the font
from scripts.make_samples import SAMPLES, form_pdf, scan, zone

FRONTEND = Path(__file__).resolve().parent.parent.parent / "frontend"
OUT, TRANSCRIPT = FRONTEND / "demo" / "recorded", FRONTEND / "test" / "transcript.json"
STAMPS = {"at", "seal"}


def hidden_text_pdf(lines: list[str], shown: str, stored: str) -> bytes:
    """A PDF whose page shows one value while its stored text says another."""
    out = io.BytesIO()
    c = Canvas(out, invariant=1)
    c.setFont("Helvetica", 12)
    for i, line in enumerate(lines):
        y = 760 - 28 * i
        if shown in line:
            label = line.replace(shown, "")
            c.drawString(64, y, label + stored)
            c.setFillGray(1)
            c.rect(60, y - 5, 460, 18, stroke=0, fill=1)
            c.setFillGray(0)
            c.drawImage(_picture_of(label + shown), 64, y - 5, width=460, height=18)
        else:
            c.drawString(64, y, line)
    c.save()
    return out.getvalue()


def _picture_of(text: str):
    out = io.BytesIO()
    c = Canvas(out, pagesize=(460, 18))
    c.setFont("Helvetica", 12)
    c.drawString(0, 5, text)
    c.save()
    return ImageReader(pdfium.PdfDocument(out.getvalue())[0].render(scale=4).to_pil())


def lighter(image: bytes) -> bytes:
    """The demo is one file for a phone, so its page images are smaller than the service's own."""
    picture, out = Image.open(io.BytesIO(image)), io.BytesIO()
    picture.thumbnail((1100, 2200))
    picture.save(out, "JPEG", quality=55, optimize=True)
    return out.getvalue()


def locked_pdf() -> bytes:
    out = io.BytesIO()
    c = Canvas(out, invariant=1, encrypt="secret")
    c.drawString(64, 700, "Reisepass / Passport")
    c.save()
    return out.getvalue()


def photos() -> dict[str, bytes]:
    """The official form's layout, a passport page and a payslip, photographed with a phone."""
    _, docs = realistic.customer(random.Random(12))
    return {f"{name}.jpg": realistic.photo(pdf, seed) for seed, (name, pdf) in enumerate(docs.items())}


def timing() -> dict:
    """Two customers of the same difficulty for the timing test: one is typed by hand, one is pre-filled."""
    out = {}
    for name, seed in (("a", 31), ("b", 47)):
        truth, docs = realistic.customer(random.Random(seed), forms=(realistic.meldezettel, realistic.payslip))
        with tempfile.TemporaryDirectory() as tmp:
            paths = []
            for i, (kind, pdf) in enumerate(docs.items()):
                paths.append(Path(tmp) / f"{kind}.jpg")
                paths[-1].write_bytes(scan(pdf, seed + i))
            result = run_pipeline(paths)
        for (d, p), image in result.images.items():
            (OUT / f"time_{name}-{result.documents[d].name.split('.')[0]}-{p}.jpg").write_bytes(lighter(image))
        out[name] = {"truth": truth, "documents": [d.name for d in result.documents],
                     "fields": [{k: v for k, v in f.model_dump(mode="json").items() if k in ("id", "label", "value", "status", "note")}
                                for f in result.fields if f.id in truth]}
    return out


def samples() -> dict[str, dict[str, bytes]]:
    def folder(name): return {p.name: p.read_bytes() for p in sorted((SAMPLES / name).iterdir())}

    # The printed number ends in 2, the machine-readable zone in 8, and the passport has expired.
    passport = form_pdf(
        ["Reisepass / Passport", "Name: Novak, Peter", "Nationality: ÖSTERREICH / AUSTRIA", "Date of birth: 23.07.1984",
         "Passport no.: P7315502", "Date of expiry: 11.05.2024"], zone("NOVAK", "PETER", "P7315508", "23.07.1984", "11.05.2024"))
    problem = {
        "meldezettel.pdf": hidden_text_pdf(
            ["Meldebestätigung", "Name: Novak, Peter", "Geburtsdatum: 23.07.1984", "Adresse: Lindengasse 12/3, 1070 Wien"],
            "Lindengasse 12/3, 1070 Wien", "Am Hof 6a, 1010 Wien"),
        "passport.jpg": scan(passport, seed=4),
        "payslip.pdf": form_pdf(["Gehaltsabrechnung 11/2026", "Dienstgeber: Muster AG", "Dienstnehmer: Paul Nowotny", "Tätigkeit: Tischler"]),
    }
    return {
        "scan": folder("kyc-0142-scan"),
        "photo": photos(),
        "problem": problem,
        "locked": {"passport.pdf": locked_pdf()},
    }


class Recorder:
    def __init__(self) -> None:
        self.client = TestClient(app, headers={"X-KYC": "1"})

    def send(self, method: str, path: str, body: dict | None = None) -> dict:
        r = self.client.request(method, f"/api{path}", json=body)
        kind = r.headers["content-type"]
        answer = r.json() if "json" in kind else r.content.decode("utf-8-sig") if "csv" in kind else None
        return {"method": method, "path": path, "body": body, "status": r.status_code, "answer": plain(answer)}

    def upload(self, files: dict[str, bytes]) -> tuple[int, dict]:
        r = self.client.post("/api/cases", files=[("files", (n, d)) for n, d in files.items()])
        return r.status_code, r.json()


def plain(value):
    """Without times and seals, which differ on every run."""
    if isinstance(value, dict):
        return {k: plain(v) for k, v in value.items() if k not in STAMPS}
    return [plain(v) for v in value] if isinstance(value, list) else value


def steps(case_id: str) -> list[tuple]:
    """A review with every kind of answer: accepted, refused, undone, locked."""
    f = f"/cases/{case_id}/fields"
    edits = [
        ("source_funds", "  Salary\u200b  from   employment "), ("source_funds", "x" * 201), ("pep", "maybe"), ("pep", "no"),
        ("dob", "31.02.1990"), ("dob", "14.03.2190"), ("dob", "1.2.1990"), ("id_number", "p 482 1937"), ("id_number", "12"),
        ("full_name", "R2D2"), ("full_name", "Zoë O'Neil-Šárka"), ("id_expiry", "01.01.2020"), ("address", ""),
        ("employer", "=SUM(A1)"), ("occupation", '<b>"Tischler"; Meister</b>'), ("nope", "x"),
    ]
    return [
        ("GET", f"/cases/{case_id}"), ("POST", f"/cases/{case_id}/approve"), ("GET", f"/cases/{case_id}/export"),
        *[("PATCH", f"{f}/{fid}", {"value": v}) for fid, v in edits],
        ("GET", "/cases"),
        ("PATCH", f"{f}/id_expiry", {"checked": True}), ("PATCH", f"{f}/id_expiry", {"checked": True}),
        ("POST", f"/cases/{case_id}/approve"),
        ("PATCH", f"{f}/address", {"value": "SUGGESTION"}),
        *[("PATCH", f"{f}/{fid}", {"checked": True}) for fid in ("full_name", "dob", "nationality", "id_number", "address", "employer", "occupation")],
        ("POST", f"/cases/{case_id}/approve"), ("POST", f"/cases/{case_id}/approve"),
        ("PATCH", f"{f}/pep", {"value": "Yes"}),
        ("GET", f"/cases/{case_id}/export.csv"), ("GET", f"/cases/{case_id}/export"), ("GET", f"/cases/{case_id}/export.docx"),
        ("GET", f"/cases/{case_id}"), ("GET", "/cases"), ("GET", "/cases/KYC-9999"),
    ]


def replay(rec: Recorder, body: dict) -> list[dict]:
    """The requests of steps() against one case. The page numbers its own cases, so its first new one is always KYC-0143."""
    case_id, done = body["id"], []
    for method, path, *data in steps("KYC-0143"):
        content = data[0] if data else None
        if content and content.get("value") == "SUGGESTION":
            content = {"value": next(f for f in body["fields"] if f["id"] == "address")["suggestion"]["value"]}
        step = rec.send(method, path.replace("KYC-0143", case_id), content)
        step["path"] = path
        if path == "/cases":
            step["answer"] = [c for c in step["answer"] if c["id"] in (case_id, "KYC-0142")]
        done.append(json.loads(json.dumps(step).replace(case_id, "KYC-0143")))
    return done


def save_images(rec: Recorder, name: str, body: dict) -> None:
    for d, doc in enumerate(body["documents"]):
        for p in range(1, doc["pages"] + 1):
            image = rec.client.get(f"/api/cases/{body['id']}/documents/{d}/pages/{p}").content
            (OUT / f"{name}-{Path(doc['name']).stem}-{p}.jpg").write_bytes(lighter(image))


def without_number(case: dict) -> dict:
    return plain({k: v for k, v in case.items() if k not in ("id", "status")})


def record(rec: Recorder) -> tuple[list[dict], list[dict]]:
    """What the service answers to every sample, and to every smaller set of its files, since a document can be removed."""
    readings, transcript = [], []
    for name, files in samples().items():
        for chosen in (c for count in range(len(files), 0, -1) for c in combinations(files, count)):
            status, body = rec.upload({n: files[n] for n in chosen})
            reading = {"sample": name, "files": [{"name": n, "size": len(files[n])} for n in chosen], "status": status}
            if status != 201:
                readings.append(reading | {"answer": body})
                continue
            if len(chosen) == len(files):
                save_images(rec, name, body)
                transcript.append({"sample": name, "steps": replay(rec, body)})
            readings.append(reading | {"case": without_number(body)})
    return readings, transcript


def word_template() -> dict:
    """The page fills in document.xml and copies the other parts as they are, still compressed."""
    with ZipFile(TEMPLATES / f"{settings.QUESTIONNAIRE}.docx") as z:
        parts = [{"name": i.filename, "crc": i.CRC, "size": i.file_size,
                  "deflated": base64.b64encode(zlib.compress(z.read(i), wbits=-15)).decode()}
                 for i in z.infolist() if i.filename != "word/document.xml"]
        return {"document": z.read("word/document.xml").decode("utf-8"), "parts": parts}


def save(path: Path, data: object) -> None:
    path.write_text(json.dumps(data, ensure_ascii=False, separators=(",", ":")) + "\n", encoding="utf-8")


def record_all() -> None:
    OUT.mkdir(parents=True, exist_ok=True)
    for old in OUT.glob("*.jpg"):
        old.unlink()
    rec = Recorder()
    seed = rec.client.get("/api/cases/KYC-0142").json()
    readings, transcript = record(rec)
    limits = rec.client.get("/api/limits").json() | {"forms": ["docx"]}  # the page can only fill the Word form
    save(OUT / "readings.json", {"seed": without_number(seed), "readings": readings, "limits": limits})
    save(TRANSCRIPT, transcript)
    save(OUT / "timing.json", timing())
    save(OUT / "template.json", word_template())
    print(len(readings), "readings,", sum(len(t["steps"]) for t in transcript), "requests recorded")


if __name__ == "__main__":
    record_all()
