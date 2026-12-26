# Bank Austria KYC Pre-filler

[![ci](https://github.com/ValGSgit/Bank-Austria-KYC-Prefiller/actions/workflows/ci.yml/badge.svg)](https://github.com/ValGSgit/Bank-Austria-KYC-Prefiller/actions/workflows/ci.yml)
[![License: MIT](https://img.shields.io/badge/license-MIT-black.svg)](LICENSE)

Prototype for the Bank Austria × 42 Vienna use case **KYC questionnaire pre-filling**. Staff upload a customer's documents; the service fills the KYC questionnaire and shows, for every value, the exact line it came from. Staff review, correct and approve; every action is logged.

> All data in this repository is synthetic. No real customer data is ever committed. This is an independent student prototype, not a Bank Austria product.

## What it does

| Step | Who | What happens |
| --- | --- | --- |
| 1 Upload | Staff | Choose *new customer* or *existing customer with a change*, add documents. Files are checked before anything is read ([upload rules](SECURITY.md#uploads)). |
| 2 Read | Service | PDFs, scans and photos are opened in a separate, restricted process. Pages are cut out of photos and evened, scans straightened. Two OCR engines read every line; where they differ, a person checks. |
| 3 Extract | Service | Rules for labels, boxes and the sentences of letters. An optional language model on the bank's own hardware may point at values the rules missed. |
| 4 Check and map | Service | One value per field by source priority. The passport's check digits prove numbers and dates. Conflicts, unconfirmed scan values and expired IDs are flagged. |
| 5 Review | Staff | "Needs attention" first, source line highlighted, inline format checks, form preview. |
| 6 Approve and export | Staff | Only possible with nothing open. Export as an editable Word or PDF form, CSV, or JSON with the origin of every value and the audit log. |

Architecture and data model: [docs/architecture.md](docs/architecture.md) · API: [docs/api.md](docs/api.md) · Security: [SECURITY.md](SECURITY.md) · Operations: [docs/operations.md](docs/operations.md) · Roadmap: [docs/roadmap.md](docs/roadmap.md)

## Run it locally

Requirements: Python 3.13, [Tesseract](https://github.com/tesseract-ocr/tesseract) 5, Node.js 20.19 or newer (or 22.12 and up).

```bash
# Debian/Ubuntu: the second OCR engine, with German
sudo apt install tesseract-ocr tesseract-ocr-deu

# API on http://localhost:8000 (interactive docs at /docs)
cd backend
python -m venv .venv && source .venv/bin/activate
pip install --require-hashes -r requirements.txt -r requirements-dev.txt
python -m scripts.get_ocr_model    # the first OCR engine's two networks, 31 MB, checked by hash
uvicorn app.main:app --reload

# Review screen on http://localhost:5173 (second terminal)
cd frontend
npm install
npm run dev
```

The sample case `KYC-0142` loads on start, with two flagged and two missing fields. To try an upload, use `backend/samples/kyc-0142-pdf/` or the worn scans in `backend/samples/kyc-0142-scan/`.

### Demo page without a server

`cd frontend && npm run build:demo` writes one file, `frontend/dist-demo/index.html`, that opens on any phone. It shows the app's own screens with made-up documents that the real service read beforehand; it cannot read new files. The review rules are repeated in the browser (`frontend/demo/server.js`), and `npm test` compares their answers with the service's recorded ones. Record again after changing reading or rules: `cd backend && python -m scripts.record_demo`. The numbers on its proof page come from `scripts/record_proof.py`.

### Pilot mode: sign-in and encrypted storage

By default the app runs as a demo: sample data, nothing written to disk, no sign-in. Pilot mode refuses to start unless all of these are set:

```bash
export KYC_MODE=pilot
export KYC_DEPLOYMENT=bank-austria-pilot      # name of this installation; part of every key
export KYC_DATABASE=/srv/kyc/kyc.db
export KYC_MASTER_KEY=...                     # from the bank's secret store; create with: python -m scripts.new_key
python -m scripts.add_user "First Last"
uvicorn app.main:app --no-access-log          # behind the bank's gateway, HTTPS only
```

Put the gateway from [deploy/nginx.conf](deploy/nginx.conf) in front, then check its post-quantum key exchange with `python -m scripts.check_tls kyc.bank.example`. `python -m scripts.check_gateway` runs the whole pilot setup with throwaway keys and goes through a case over that connection. To change the master key, stop the app, make a backup and run `python -m scripts.rotate_key`.

Losing the master key means losing the data. Read [SECURITY.md](SECURITY.md) before using real documents.

### Production mode: the bank's sign-in, virus scan, containers, deletion

`KYC_MODE=production` adds single sign-on with roles, a virus scan of every upload, the reader in a container without a network, automatic deletion, and checkpoints of the audit log for the bank's log system. It refuses to start if one of them is missing. Setup, backup and restore: [docs/operations.md](docs/operations.md). `python -m scripts.check_production` runs all of it with real services and made-up data.

It is not cleared for real customer data: an independent security review is still missing ([SECURITY.md](SECURITY.md#not-done-yet-required-before-real-data)).

### Language model (optional)

Off by default. `KYC_LLM_URL` and `KYC_LLM_MODEL` connect a server that speaks the OpenAI chat format, such as llama.cpp or vLLM. The address must be on the same machine, or use HTTPS and be listed in `KYC_LLM_HOSTS`. Before switching it on, a model has to beat the rules: `python -m scripts.compare_models URL MODEL`. So far none has; only a very small one could be tested ([decision 0008](docs/decisions/0008-rules-before-models.md)).

### Configuration

All limits have safe defaults and can be changed with environment variables:

| Variable | Default | Meaning |
| --- | --- | --- |
| `KYC_MAX_FILE_BYTES` | 10485760 | Largest accepted document (10 MiB) |
| `KYC_MAX_REQUEST_BYTES` | 31457280 | All documents of one upload together (30 MiB) |
| `KYC_MAX_FILES` | 10 | Documents per case |
| `KYC_MAX_PDF_PAGES` | 30 | Pages per PDF |
| `KYC_MAX_TEXT_CHARS` | 200000 | Text read from one document |
| `KYC_MAX_FIELD_CHARS` | 300 | Longest value for any field |
| `KYC_OCR_LANGUAGE` | `deu` | Main reading language |
| `KYC_QUESTIONNAIRE` | `private_customer_v1` | Form for new customers: `app/config/<name>.json` and its template |
| `KYC_QUESTIONNAIRE_CHANGES` | same | Form for existing customers with a change |
| `KYC_READ_TIMEOUT` | 180 | Seconds to read all documents of one case |
| `KYC_SESSION_IDLE` / `KYC_SESSION_MAX` | 1800 / 28800 | Seconds until a session ends |
| `KYC_CORS_ORIGINS` | `http://localhost:5173` | Comma-separated origins allowed to call the API |

## How accurate is it?

**On pictures made by others:** 105 photographed ID documents with invented people, from a public research set, never used before the code was final. 340 values:

| Right, filled automatically | Right, person asked to check | Wrong or empty, person warned | Wrong and not flagged |
| --- | --- | --- | --- |
| 53.5% | 28.5% | 18.0% | 0.0% |

Zero of 340 is a good sign, not a guarantee: the true share can still be close to 1%. In 120 real phone frames of pages the page was cut out correctly in 69% and wrongly in 6%. Sources, licences, results by document type and limits: [docs/public-data.md](docs/public-data.md).

**On this project's own made-up documents:** `python -m scripts.measure_scans 25` makes up customers, prints their passport, Meldezettel and payslip, scans or photographs them and compares the result. Measured on 23 Dec 2026, 200 values per row. The time is per customer with three documents, two customers at once on two CPU cores without a GPU:

| Layout | File | Right, filled automatically | Right, person asked to check | Wrong or empty, person warned | Wrong and not flagged | Time per customer |
| --- | --- | --- | --- | --- | --- | --- |
| Simple | Good scan | 97.5% | 1.5% | 1.0% | 0.0% | 10.8 s |
| Simple | Typical scan | 98.0% | 0.5% | 1.5% | 0.0% | 11.3 s |
| Simple | Poor scan | 96.5% | 2.0% | 1.5% | 0.0% | 11.5 s |
| Real | PDF | 86.5% | 12.5% | 1.0% | 0.0% | 1.4 s |
| Real | Typical scan | 73.0% | 26.5% | 0.5% | 0.0% | 11.5 s |
| Real | Poor scan | 82.5% | 14.0% | 3.5% | 0.0% | 8.9 s |
| Real | Phone photo | 72.5% | 25.0% | 2.5% | 0.0% | 11.3 s |
| Real | Bad phone photo | 64.0% | 31.0% | 5.0% | 0.0% | 11.4 s |

"Simple" prints one label and value per line. "Real" follows the official Meldezettel, a passport page, payslips with a letterhead and letters from employers. Letters and split addresses always go to a person, which explains most of the fourth column.

These numbers are better than the public ones because the rules and the layouts come from the same author. No public Austrian Meldezettel or payslips were found. **Repeat both with the bank's own (anonymised) samples** before trusting any number. Handwriting is not supported.

### Using the bank's own form

```bash
python -m scripts.import_form form.docx                        # lists every field and which ones can be pre-filled
python -m scripts.import_form form.docx --save bank_form_v1    # writes a draft configuration and the template
KYC_QUESTIONNAIRE=bank_form_v1 uvicorn app.main:app
```

It understands Word files with `{{placeholders}}` or with a table of labels and empty cells, and fillable PDFs. Labels are matched by wording, so read the draft before using it. Besides the field ids, `{{case_id}}`, `{{customer_type}}`, `{{approved_by}}` and `{{approved_on}}` are available. A PDF form cannot show every letter (ı, ł, ș); the export then refuses and points to the Word form.

### How much time does it save?

Not measured with bank staff yet. The demo page has a timing test, and [docs/time-study.md](docs/time-study.md) says how to run it.

## Tests

```bash
cd backend && ruff check . && mypy app && pytest    # style, types, then pipeline, API, golden and security tests
cd frontend && npm run lint && npm test && npm run build
```

`backend/tests/golden/` holds the expected output for each sample case. When a rule changes, the golden test shows which fields moved. CI runs both on every push.

## Repository layout

```
backend/
  app/main.py             puts the application together, security headers
  app/routes/             REST API: sign-in, cases, exports
  app/review.py           the rules of a review: edit, confirm, approve, audit entries
  app/state.py            the store and the bank's services that are configured
  app/limits.py           stops oversized requests while they arrive
  app/uploads.py          upload validation
  app/reader/             opens documents, prepares photos, runs OCR (separate process)
  app/auth.py             sessions, sign-in for the pilot; sso.py the bank's single sign-on; roles.py who may do what
  app/scan.py             the bank's virus scanner
  app/anchors.py          checkpoints of the audit log for a place outside; retention.py deletes what is due
  app/crypto.py           encryption and the audit chain
  app/store.py            encrypted case store (SQLite)
  app/inputs.py           field value validation and cleaning
  app/settings.py         limits (environment variables)
  app/models.py           FieldRecord, Case, AuditEntry
  app/pipeline/           read -> extract -> check and map
  app/config/             questionnaire definition (placeholder until the bank's version arrives)
  app/export_docx.py      fills the Word template; export_pdf.py the PDF form
  app/templates/          Word form with {{field_id}} placeholders, PDF form with fields of the same names
  scripts/                samples, measurements, checks of gateway and models, form import
  samples/                synthetic documents, as text and as PDF
  tests/
frontend/
  src/style.css           design tokens: spacing, type, colour
  src/validation.js       instant checks that mirror the API's
  src/views/              case list and intake, review screen
  src/components/         document viewer, enlarged line, form preview, activity log
shared/                   format cases that both test suites run
deploy/                   gateway example, both container images and how they are locked down
docs/                     architecture, API, operations, roadmap, accuracy on public pictures, decision records
```

## Project status

Working prototype ahead of the use-case work, which starts after onboarding in early 2027. Open questions that will change the code are listed in [CLAUDE.md](CLAUDE.md#open-questions-that-change-the-code). Contributions: see [CONTRIBUTING.md](CONTRIBUTING.md).

- Project hub (requirements, sprint plan): https://claude.ai/artifact/Lt4W2Pyv2FcaD9XPHXXYkD (private; ask the maintainer for access)
- Interface design: https://claude.ai/artifact/PNEDaGkK2xbEeqBSBo2ixS (private; ask the maintainer for access)

## License

[MIT](LICENSE) © 2026 Valentino Garcia Susini. All libraries used have permissive licences ([why each was chosen](docs/decisions/0004-open-source-building-blocks.md)). Colours follow Bank Austria's public brand red for the prototype; no Bank Austria logos or other brand assets are included.
