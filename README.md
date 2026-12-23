# Bank Austria KYC Pre-filler

[![ci](https://github.com/ValGSgit/Bank-Austria-KYC-Prefiller/actions/workflows/ci.yml/badge.svg)](https://github.com/ValGSgit/Bank-Austria-KYC-Prefiller/actions/workflows/ci.yml)
[![License: MIT](https://img.shields.io/badge/license-MIT-black.svg)](LICENSE)

Prototype for the Bank Austria × 42 Vienna use case **KYC questionnaire pre-filling**. Staff upload a customer's documents; the service fills the KYC questionnaire and shows, for every value, the exact line it came from. Staff review, correct and approve; every action is logged.

> All data in this repository is synthetic. No real customer data is ever committed. This is an independent student prototype, not a Bank Austria product.

## What it does

| Step | Who | What happens |
| --- | --- | --- |
| 1 Upload | Staff | Choose *new customer* or *existing customer with a change*, add documents. Files are checked before anything is read ([upload rules](SECURITY.md#uploads)). |
| 2 Read | Service | PDFs, scans and photos are opened in a separate, restricted process. Scans are straightened and read with Tesseract. |
| 3 Extract | Service | Rules first. An optional language model on the bank's own hardware may point at values the rules missed. |
| 4 Check and map | Service | One value per field by source priority. The passport's check digits prove numbers and dates. Conflicts, unconfirmed scan values and expired IDs are flagged. |
| 5 Review | Staff | "Needs attention" first, source line highlighted, inline format checks, form preview. |
| 6 Approve and export | Staff | Only possible with nothing open. Export as an editable Word form, CSV, or JSON with the origin of every value and the audit log. |

Architecture and data model: [docs/architecture.md](docs/architecture.md) · API: [docs/api.md](docs/api.md) · Security: [SECURITY.md](SECURITY.md)

## Run it locally

Requirements: Python 3.13, [Tesseract](https://github.com/tesseract-ocr/tesseract) 5, Node.js 20.19 or newer (or 22.12 and up).

```bash
# Debian/Ubuntu: OCR with German and the languages used for a second look at names
sudo apt install tesseract-ocr tesseract-ocr-{deu,ces,hrv,pol,fra,spa,tur}

# API on http://localhost:8000 (interactive docs at /docs)
cd backend
python -m venv .venv && source .venv/bin/activate
pip install --require-hashes -r requirements.txt -r requirements-dev.txt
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

Put the gateway from [deploy/nginx.conf](deploy/nginx.conf) in front, then check its post-quantum key exchange with `python -m scripts.check_tls kyc.bank.example`. To change the master key, stop the app, make a backup and run `python -m scripts.rotate_key`.

Losing the master key means losing the data. Read [SECURITY.md](SECURITY.md) before using real documents.

### Language model (optional)

Off by default. `KYC_LLM_URL` and `KYC_LLM_MODEL` connect a server that speaks the OpenAI chat format, such as llama.cpp or vLLM. The address must be on the same machine, or use HTTPS and be listed in `KYC_LLM_HOSTS`. This layer is tested against a stand-in server; no real model has been evaluated yet.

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
| `KYC_OCR_NAME_LANGUAGES` | `ces+hrv+pol,fra+spa+tur` | Further readings of lines with names, one per group |
| `KYC_READ_TIMEOUT` | 180 | Seconds to read all documents of one case |
| `KYC_SESSION_IDLE` / `KYC_SESSION_MAX` | 1800 / 28800 | Seconds until a session ends |
| `KYC_CORS_ORIGINS` | `http://localhost:5173` | Comma-separated origins allowed to call the API |

## How accurate are scans?

`python -m scripts.measure_scans 25` makes up customers, prints their documents, turns them into scans and compares the result. Measured on 22 Dec 2026, 200 values per row, on two CPU cores without a GPU:

| Scan | Right, filled automatically | Right, person asked to check | Wrong, person warned | Wrong and not flagged | Time per customer |
| --- | --- | --- | --- | --- | --- |
| Good (300 dpi) | 79.0% | 11.5% | 9.5% | 0.0% | 2.6 s |
| Typical (200 dpi) | 83.5% | 8.0% | 8.5% | 0.0% | 1.9 s |
| Poor (150 dpi) | 76.5% | 13.5% | 10.0% | 0.0% | 2.4 s |

About 60% of the made-up customers have non-German letters in their names, which is harder than usual; nearly all wrong readings are lost accents. These are clean layouts with artificial wear. **Real documents will do worse** until the rules are adapted to them, so repeat this with the bank's own (anonymised) samples before trusting any number.

### Using the bank's own form

Put placeholders such as `{{full_name}}` into the Word file, save it as `backend/app/templates/private_customer_v1.docx` and run the tests: they fail if a questionnaire field has no placeholder. Available besides the field ids: `{{case_id}}`, `{{customer_type}}`, `{{approved_by}}`, `{{approved_on}}`.

## Tests

```bash
cd backend && pytest        # pipeline, API, golden and security tests
cd frontend && npm test && npm run build
```

`backend/tests/golden/` holds the expected output for each sample case. When a rule changes, the golden test shows which fields moved. CI runs both on every push.

## Repository layout

```
backend/
  app/main.py             REST API, security headers
  app/limits.py           stops oversized requests while they arrive
  app/uploads.py          upload validation
  app/reader.py           opens documents, runs OCR (separate process)
  app/auth.py             sign-in for the pilot
  app/crypto.py           encryption and the audit chain
  app/store.py            encrypted case store (SQLite)
  app/inputs.py           field value validation and cleaning
  app/settings.py         limits (environment variables)
  app/models.py           FieldRecord, Case, AuditEntry
  app/pipeline/           read -> extract -> check and map
  app/config/             questionnaire definition (placeholder until the bank's version arrives)
  app/export_docx.py      fills the Word template
  app/templates/          Word form with {{field_id}} placeholders
  scripts/                rebuild the placeholder template and the sample PDFs
  samples/                synthetic documents, as text and as PDF
  tests/
frontend/
  src/style.css           design tokens: spacing, type, colour
  src/validation.js       instant checks that mirror the API's
  src/views/              case list and intake, review screen
shared/                   format cases that both test suites run
deploy/                   example gateway configuration
docs/                     architecture, API, decision records
```

## Project status

MVP scaffold ahead of the use-case work, which starts after onboarding in early 2027. Open questions that will change the code are listed in [CLAUDE.md](CLAUDE.md#open-questions-that-change-the-code). Contributions: see [CONTRIBUTING.md](CONTRIBUTING.md).

- Project hub (requirements, sprint plan): https://claude.ai/artifact/Lt4W2Pyv2FcaD9XPHXXYkD (private; ask the maintainer for access)
- Interface design: https://claude.ai/artifact/PNEDaGkK2xbEeqBSBo2ixS (private; ask the maintainer for access)

## License

[MIT](LICENSE) © 2026 Valentino Garcia Susini. All libraries used have permissive licences ([why each was chosen](docs/decisions/0004-open-source-building-blocks.md)). Colours follow Bank Austria's public brand red for the prototype; no Bank Austria logos or other brand assets are included.
