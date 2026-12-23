"""The pre-filling pipeline: read -> extract (rules, then optional LLM) -> check and map.

Each layer is a plain function with its own tests, so accuracy can be
measured layer by layer.
"""

from __future__ import annotations

import json
from dataclasses import dataclass
from datetime import date
from pathlib import Path

from ..models import DocLine, DocumentView, FieldRecord
from .check import build_fields
from .extract import LLMExtractor, extract_rules
from .mrz import read_zone
from .read import read_documents

CONFIG_DIR = Path(__file__).resolve().parent.parent / "config"


@dataclass
class Result:
    documents: list[DocumentView]
    fields: list[FieldRecord]
    images: dict[tuple[int, int], bytes]  # (document, page), counted from 0 and 1


def load_questionnaire(name: str = "private_customer_v1") -> list[dict]:
    return json.loads((CONFIG_DIR / f"{name}.json").read_text(encoding="utf-8"))["fields"]


def run_pipeline(
    paths: list[Path],
    config: list[dict] | None = None,
    llm: LLMExtractor | None = None,
    today: date | None = None,
) -> Result:
    config = config or load_questionnaire()
    docs = read_documents(paths)

    candidates, zones = [], {}
    for doc in docs:
        found = extract_rules(doc.lines)
        zones[doc.name] = read_zone(doc.lines)
        have = {c.field for c in found} | set(zones[doc.name].values)
        types = {line.doc_type for line in doc.lines}
        missing = [f for f in config if f["id"] not in have and types & set(f.get("sources", []))]
        candidates += found + (llm.extract(doc.lines, missing) if llm and missing else [])

    documents = [
        DocumentView(
            name=doc.name, doc_type=doc.doc_type, pages=len(doc.images), scanned=any(line.scanned for line in doc.lines),
            lines=[DocLine(page=line.page, line=line.number, text=line.text) for line in doc.lines],
        )
        for doc in docs
    ]
    images = {(d, p): image for d, doc in enumerate(docs) for p, image in enumerate(doc.images, start=1)}
    return Result(documents, build_fields(config, candidates, today, zones, [line for doc in docs for line in doc.lines]), images)


def document_warnings(documents: list[DocumentView]) -> list[str]:
    """Problems with a whole document that no single field can show."""
    return [
        f"{d.name} was not recognised as a passport, Meldezettel or payslip, so no values were read from it."
        for d in documents
        if d.doc_type == "unknown"
    ]
