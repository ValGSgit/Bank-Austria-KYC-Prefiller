# Bank Austria KYC Pre-filler

MVP for the Bank Austria × 42 Vienna use case **KYC questionnaire pre-filling**: staff upload a customer's documents, the service fills the KYC questionnaire, and every value shows the exact line it came from. Staff review, edit and approve; every action goes into an audit log.

> All data in this repository is synthetic. No real customer data is ever committed.

## How it works

1. **Upload:** staff add the customer's documents (passport, Meldezettel, payslip).
2. **Read:** each file becomes numbered lines and gets a document type (`backend/app/pipeline/read.py`).
3. **Extract:** rules first; an LLM only for fields the rules missed, and only if the bank approves one (`extract.py`).
4. **Check and map:** one value per field by source priority; conflicts, low confidence and expired IDs are flagged (`check.py`).
5. **Review and edit:** flagged and missing fields first, source line highlighted (`frontend/src/views/ReviewView.vue`).
6. **Approve and export:** possible only when nothing is flagged or missing.

Details: [docs/architecture.md](docs/architecture.md).

## Run it

```bash
# API: http://localhost:8000/docs
cd backend
pip install -r requirements.txt
uvicorn app.main:app --reload

# Review screen: http://localhost:5173
cd frontend
npm install
npm run dev
```

A sample case `KYC-0142` loads on start, with two flagged and two missing fields.

## Test

```bash
cd backend && pytest
```

`tests/golden/` holds the expected output for each sample case. When a rule changes, the golden test shows which fields moved.

## Repository layout

```
backend/
  app/main.py             REST API
  app/models.py           FieldRecord, Case, AuditEntry
  app/pipeline/           read -> extract -> check and map
  app/config/             questionnaire definitions (placeholder until the bank's version arrives)
  samples/                synthetic documents
  tests/                  pipeline, API and golden tests
frontend/                 Vue 3 + Vite review screen
docs/                     architecture and decision records
```

## Links

- Project hub (requirements, sprint plan, open questions): https://claude.ai/artifact/Lt4W2Pyv2FcaD9XPHXXYkD
- Interface design: https://claude.ai/artifact/PNEDaGkK2xbEeqBSBo2ixS
