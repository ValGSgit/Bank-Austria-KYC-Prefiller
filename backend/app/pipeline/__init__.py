"""The pre-filling pipeline: read -> extract (rules, then optional LLM) -> check and map.

Each layer is a plain function with its own tests, so accuracy can be
measured layer by layer.
"""

from __future__ import annotations

import json
from datetime import date
from pathlib import Path

from ..models import DocLine, DocumentView, FieldRecord
from .check import build_fields
from .extract import DisabledLLM, LLMExtractor, extract_rules
from .read import Line, read_document

CONFIG_DIR = Path(__file__).resolve().parent.parent / "config"


def load_questionnaire(name: str = "private_customer_v1") -> list[dict]:
    return json.loads((CONFIG_DIR / f"{name}.json").read_text(encoding="utf-8"))["fields"]


def run_pipeline(
    paths: list[Path],
    config: list[dict] | None = None,
    llm: LLMExtractor | None = None,
    today: date | None = None,
) -> tuple[list[DocumentView], list[FieldRecord]]:
    config = config or load_questionnaire()
    llm = llm or DisabledLLM()

    per_doc: list[list[Line]] = [read_document(p) for p in paths]
    all_lines = [line for doc in per_doc for line in doc]

    candidates = extract_rules(all_lines)
    found = {c.field for c in candidates}
    missing = [f["id"] for f in config if f.get("sources") and f["id"] not in found]
    if missing:
        for doc in per_doc:
            candidates += llm.extract(doc, missing)

    documents = [
        DocumentView(
            name=doc[0].document if doc else p.name,
            doc_type=doc[0].doc_type if doc else "unknown",
            lines=[DocLine(page=l.page, line=l.number, text=l.text) for l in doc],
        )
        for p, doc in zip(paths, per_doc)
    ]
    return documents, build_fields(config, candidates, today)


def document_warnings(documents: list[DocumentView]) -> list[str]:
    """Problems with a whole document that no single field can show."""
    return [
        f"{d.name} was not recognised as a passport, Meldezettel or payslip, so no values were read from it."
        for d in documents
        if d.doc_type == "unknown"
    ]
