# Bank Austria KYC Pre-filler

[![ci](https://github.com/ValGSgit/Bank-Austria-KYC-Prefiller/actions/workflows/ci.yml/badge.svg)](https://github.com/ValGSgit/Bank-Austria-KYC-Prefiller/actions/workflows/ci.yml)
[![License: MIT](https://img.shields.io/badge/license-MIT-black.svg)](LICENSE)

Prototype for the Bank Austria × 42 Vienna use case **KYC questionnaire pre-filling**. Staff upload a customer's documents; the service fills the KYC questionnaire and shows, for every value, the exact line it came from. Staff review, correct and approve; every action is logged.

> All data in this repository is synthetic. No real customer data is ever committed. This is an independent student prototype, not a Bank Austria product.

## What it does

| Step | Who | What happens |
| --- | --- | --- |
| 1 Upload | Staff | Choose *new customer* or *existing customer with a change*, add documents. Files are checked before anything is read ([upload rules](SECURITY.md#uploads)). |
| 2 Read | Service | Each document becomes numbered, cleaned lines and gets a type: passport, Meldezettel, payslip. |
| 3 Extract | Service | Rules first. A language model may fill gaps later, only if the bank approves one. |
| 4 Check and map | Service | One value per field by source priority. Conflicts between documents, low confidence and expired IDs are flagged. |
| 5 Review | Staff | "Needs attention" first, source line highlighted, inline format checks, form preview. |
| 6 Approve and export | Staff | Only possible with nothing open. Export as an editable Word form, CSV, or JSON with the origin of every value and the audit log. |

Architecture and data model: [docs/architecture.md](docs/architecture.md) · API: [docs/api.md](docs/api.md) · Security: [SECURITY.md](SECURITY.md)

## Run it locally

Requirements: Python 3.11 or newer, Node.js 20.19 or newer (or 22.12 and up).

```bash
# API on http://localhost:8000 (interactive docs at /docs)
cd backend
python -m venv .venv && source .venv/bin/activate
pip install -r requirements.txt
uvicorn app.main:app --reload

# Review screen on http://localhost:5173 (second terminal)
cd frontend
npm install
npm run dev
```

The sample case `KYC-0142` loads on start, with two flagged and two missing fields. To try an upload, use the PDFs in `backend/samples/kyc-0142-pdf/`.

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
| `KYC_CORS_ORIGINS` | `http://localhost:5173` | Comma-separated origins allowed to call the API |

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
docs/                     architecture, API, decision records
```

## Project status

MVP scaffold ahead of the use-case work, which starts after onboarding in early 2027. Open questions that will change the code are listed in [CLAUDE.md](CLAUDE.md#open-questions-that-change-the-code). Contributions: see [CONTRIBUTING.md](CONTRIBUTING.md).

- Project hub (requirements, sprint plan): https://claude.ai/artifact/Lt4W2Pyv2FcaD9XPHXXYkD (private; ask the maintainer for access)
- Interface design: https://claude.ai/artifact/PNEDaGkK2xbEeqBSBo2ixS (private; ask the maintainer for access)

## License

[MIT](LICENSE) © 2026 Valentino Garcia Susini. Colours follow Bank Austria's public brand red for the prototype; no Bank Austria logos or other brand assets are included.
