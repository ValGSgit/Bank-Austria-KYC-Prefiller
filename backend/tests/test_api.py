from fastapi.testclient import TestClient

from app.main import app

client = TestClient(app)


def test_review_flow_from_flagged_to_approved():
    case = client.get("/api/cases/KYC-0142").json()
    assert {f["status"] for f in case["fields"]} >= {"auto", "flagged", "missing"}

    assert client.post("/api/cases/KYC-0142/approve").status_code == 409

    client.patch("/api/cases/KYC-0142/fields/address", json={"checked": True})
    client.patch("/api/cases/KYC-0142/fields/occupation", json={"value": "Senior software developer"})
    client.patch("/api/cases/KYC-0142/fields/source_funds", json={"value": "Salary"})
    client.patch("/api/cases/KYC-0142/fields/pep", json={"value": "No"})

    approved = client.post("/api/cases/KYC-0142/approve")
    assert approved.status_code == 200
    actions = [a["action"] for a in approved.json()["audit"]]
    assert actions.count("edited") == 3 and "checked" in actions and actions[-1] == "approved"

    export = client.get("/api/cases/KYC-0142/export").json()
    assert export["questionnaire"]["occupation"] == "Senior software developer"


def test_upload_creates_case():
    files = [("files", ("passport.txt", b"Reisepass / Passport\nName: DOE, JANE\nDate of birth: 01.01.1990\n", "text/plain"))]
    r = client.post("/api/cases", files=files)
    assert r.status_code == 201
    fields = {f["id"]: f for f in r.json()["fields"]}
    assert fields["full_name"]["value"] == "Jane Doe"
    assert fields["address"]["status"] == "missing"


def test_csv_export_neutralises_formulas():
    from app.main import _seed, store
    store._cases.clear()
    _seed()
    client.patch("/api/cases/KYC-0142/fields/address", json={"checked": True})
    client.patch("/api/cases/KYC-0142/fields/occupation", json={"value": "=cmd|' /C calc'!A0"})
    client.patch("/api/cases/KYC-0142/fields/source_funds", json={"value": "Salary"})
    client.patch("/api/cases/KYC-0142/fields/pep", json={"value": "no"})
    assert client.post("/api/cases/KYC-0142/approve").status_code == 200
    csv_text = client.get("/api/cases/KYC-0142/export.csv").text
    assert "'=cmd" in csv_text
    assert "pep;Politically exposed person;No" in csv_text
