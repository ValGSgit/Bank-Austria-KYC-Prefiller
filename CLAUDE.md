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
- **Validate at the API.** Uploads go through `uploads.py`, typed values through `inputs.py`; `frontend/src/validation.js` only mirrors them. Add format cases to `shared/validation_cases.json`; both test suites run it.
- **No raw HTML rendering** (`v-html`, `innerHTML`). Use the tokens in `frontend/src/style.css` for spacing, type and colour.
- See SECURITY.md for the full rule set and what is still missing before real data.

## Commands

- Backend tests: `cd backend && pytest`
- API: `cd backend && uvicorn app.main:app --reload`
- Frontend: `cd frontend && npm install && npm run dev`, test with `npm test`, build with `npm run build`

## Stack

Python 3.11+, FastAPI, Pydantic 2, PyMuPDF, pytest. Vue 3 (Composition API, JavaScript), Vite, vue-router. In-memory store for now; PostgreSQL when the schema settles.

## Open questions that change the code

- Which documents and questionnaire version does the bank use? (Replace `private_customer_v1.json` and the samples.)
- Which OCR and LLM services are allowed inside the bank?
- Must the output be a Word file, a PDF form or a form in the workflow tool? (Word export exists; swap in the bank's file with placeholders.)
- May a case with an expired ID be approved once staff confirm the date? Today it may.
- Is a Power Automate or Power Apps front end required instead of the Vue screen?
