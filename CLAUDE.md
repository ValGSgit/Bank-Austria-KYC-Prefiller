# Context for coding sessions

## Project

Bank Austria × 42 Vienna use case, solo track by Valentino Garcia Susini (42 level 11.82): **KYC questionnaire pre-filling**. Three months, one day per week (about 12 working days), starting after onboarding in late January or early February 2027.

The bank's input so far (presentation of 16 Dec 2026): staff fill KYC forms by hand. The bank wants data extracted from customer documents into structured fields and the form template filled. Mainly for new customers, and for existing customers when a change needs a new form. **Staff must be able to edit the output.** The bank's environment includes Power Platform, Power BI and an Oracle-backed workflow tool; which tools and LLM services we may use is not confirmed yet.

Project hub with everything else: https://claude.ai/artifact/Lt4W2Pyv2FcaD9XPHXXYkD

## Rules

- **Synthetic data only.** Never commit real names, ID numbers, addresses or documents. Placeholders such as `[AMOUNT]` are fine.
- **Every value needs an honest origin.** Values from documents carry their `source` line; values typed by staff have method `staff`, no source, and an audit entry. A typed value must never claim a document line.
- **Only `LLMExtractor` may call a model.** Rules run first. The LLM must return candidates that point at a real line.
- **Nothing is approved automatically.** Flagged and missing fields block approval; the API enforces it, not just the UI.
- **Log every human action** in `Case.audit`.
- When a rule changes, update `tests/golden/` deliberately and say why in the commit.
- Questionnaire fields live in `backend/app/config/*.json`, not in code, including each field's `format` and `max_length`.
- **Never open an upload in the API process.** Files are opened only in `app/reader`, which must not import settings, the store or keys. Its output is untrusted.
- **A wrong value must never look fine.** After changing reading or rules, run `python -m scripts.measure_scans 25`; the line "WRONG, NOT FLAGGED" must stay at zero. Improve on public pictures only with the parts "valid" and "tune"; "test" is for final code ([docs/public-data.md](docs/public-data.md)). Never commit those pictures.
- **Security must not depend on secrecy of the code,** only on the master key. No keys, passwords or databases in the repository.
- **Symmetric encryption only, 256-bit keys.** A new method gets a new number in the record header (`crypto.py`); old numbers are never reused, and `CaseStore.rotate` must cover every table with sealed data.
- **Permissive licences only** (no GPL or AGPL): the bank must be able to use this. Add packages to `requirements.in` and rerun pip-compile.
- **Validate at the API.** Uploads go through `uploads.py`, typed values through `inputs.py`; `frontend/src/validation.js` only mirrors them. Add format cases to `shared/validation_cases.json`; both test suites run it.
- **No raw HTML rendering** (`v-html`, `innerHTML`). Use the tokens in `frontend/src/style.css` for spacing, type and colour.
- **Values read from sentences, or put together from several boxes of a scan, always carry a `note`,** so a person checks them.
- **A language model must beat the rules** in `python -m scripts.compare_models` before it is switched on.
- **The demo page must answer like the service.** `frontend/demo/server.js` repeats the review rules. After changing them in `review.py`, `routes/`, `inputs.py` or the reading, run `python -m scripts.record_demo` and `npm test`.
- **Production mode must refuse to start with a gap** (`settings.production_gaps`). A scanner, reader or checkpoint file that does not answer means refusing, never skipping.
- **Every route declares who may use it** (`routes/common.py`). The screen hides what a role may not do; the API decides.
- **The reader's container gets nothing it does not need:** no network, no setting of ours, no import from the rest of the app. Everything over its socket goes through `reader/wire.py`.
- **Checkpoints hold no customer data,** and every new way to change a case must write one (`CaseStore._writing`).
- After changing `sso.py`, `scan.py`, `reader/` or `deploy/`, run `python -m scripts.check_production`.
- See SECURITY.md for the full rule set and what is still missing before real data.

## Commands

- Backend: `cd backend && ruff check . && mypy app && pytest`
- Once: `cd backend && python -m scripts.get_ocr_model` (the two networks of the first OCR engine)
- API: `cd backend && uvicorn app.main:app --reload`
- Frontend: `cd frontend && npm install && npm run dev`, check with `npm run lint` and `npm test`, build with `npm run build`
- Demo page without a server: `npm run build:demo` writes one file, `frontend/dist-demo/index.html`

## Stack

Python 3.13, FastAPI, Pydantic 2, pypdfium2, PP-OCRv6 (ONNX Runtime, SciPy) and Tesseract, pypdf, pytest. Vue 3 (Composition API, JavaScript), Vite, vue-router. Encrypted SQLite store; demo mode keeps it in memory.

## Open questions that change the code

- Which documents and questionnaire version does the bank use? (Replace `private_customer_v1.json` and the samples.)
- May Tesseract run on the bank's servers? Is there hardware for a local language model, and is one allowed at all?
- Which sign-in server, virus scanner and log system does the bank use? (OpenID Connect, ICAP and a line file are ready.)
- Which roles, four-eyes rule and deletion periods does it want?
- Private customers only, or companies too? Today only private ones.
- Must the output be a Word file, a PDF form or a form in the workflow tool? (Word and PDF export exist; `scripts/import_form.py` prepares the bank's file.)
- May a case with an expired ID be approved once staff confirm the date? Today it may.
- Is a Power Automate or Power Apps front end required instead of the Vue screen?
