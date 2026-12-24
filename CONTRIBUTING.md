# Contributing

## Ground rules

- **Synthetic data only.** Never commit real names, ID numbers, addresses, account numbers or documents. Use placeholders such as `[AMOUNT]`.
- **Every value needs a source.** Extraction code must return the document, page and line a value came from.
- **The API enforces the rules,** not only the screen: validation, approval and locking all happen in the backend.
- **No raw HTML rendering** in the frontend (`v-html`, `innerHTML`).

## Workflow

1. Branch from `main`: `feature/<topic>` or `fix/<topic>`.
2. Keep commits small. Explain *why* in the message body.
3. Before pushing, run:
   ```bash
   cd backend && ruff check . && mypy app && pytest
   cd frontend && npm run lint && npm test && npm run build
   ```
4. Open a pull request. CI must be green before merging.

## Changing extraction rules

Measure before and after with `python -m scripts.measure_scans 25`. No wrong value may go unflagged. After a change to reading, also run `python -m scripts.evaluate_public` on the parts "valid" and "tune" ([public data](docs/public-data.md)). Leave "test" alone until the code is final, and report its result whatever it is.

Rules live in `backend/app/pipeline/`: `extract.py` (labels), `layout.py` (boxes) and `prose.py` (letters). When a rule changes the output for a sample case, update `backend/tests/golden/<case>.json` in the same commit and say in the message which fields changed and why.

## Changing the questionnaire

Fields, their order, source priority, format and length live in `backend/app/config/*.json`. Code should not hard-code field ids except in tests.

## Style

- Python: type hints, small pure functions per pipeline layer, docstrings that say *why*.
- Ruff and mypy settings are in `backend/pyproject.toml`, ESLint's in `frontend/eslint.config.js`. Every exception there says why.
- Vue: Composition API with `<script setup>`, JavaScript. Use the tokens in `frontend/src/style.css` for every spacing, colour and font size; add a token rather than a one-off value.
- Text in the interface: short, plain English, sentence case.

## Decisions

Record significant choices as a short file in `docs/decisions/` (context, decision, consequences).
