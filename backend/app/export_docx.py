"""Fills a Word template with the approved questionnaire. The result stays editable.

A template is an ordinary .docx with placeholders such as {{full_name}} or
{{case_id}}. To use the bank's own form, put placeholders into it and save it
in app/templates/ under the questionnaire's name. No code changes are needed.
"""

from __future__ import annotations

import io
import re
from collections.abc import Iterator
from pathlib import Path

from docx import Document
from docx.text.paragraph import Paragraph

from .models import Case

TEMPLATES = Path(__file__).resolve().parent / "templates"
PLACEHOLDER = re.compile(r"\{\{\s*([a-z_]+)\s*\}\}")


def _paragraphs(container) -> Iterator[Paragraph]:
    yield from container.paragraphs
    for table in container.tables:
        for row in table.rows:
            for cell in row.cells:
                yield from _paragraphs(cell)


def _all_paragraphs(doc) -> Iterator[Paragraph]:
    yield from _paragraphs(doc)
    for section in doc.sections:
        yield from _paragraphs(section.header)
        yield from _paragraphs(section.footer)


def placeholders(name: str) -> set[str]:
    doc = Document(str(TEMPLATES / f"{name}.docx"))
    return {m for p in _all_paragraphs(doc) for m in PLACEHOLDER.findall(p.text)}


def fill_template(name: str, values: dict[str, str]) -> bytes:
    doc = Document(str(TEMPLATES / f"{name}.docx"))
    for p in _all_paragraphs(doc):
        if not PLACEHOLDER.search(p.text):
            continue
        # Word may split one placeholder over several runs, so the text is joined into the
        # first run. One pass only: a value that looks like a placeholder is never expanded.
        text = PLACEHOLDER.sub(lambda m: values.get(m[1], ""), p.text)
        p.runs[0].text = text
        for run in p.runs[1:]:
            run.text = ""
    out = io.BytesIO()
    doc.save(out)
    return out.getvalue()


def case_values(case: Case) -> dict[str, str]:
    approval = next(a for a in reversed(case.audit) if a.action == "approved")
    return {
        **{f.id: f.value for f in case.fields},
        "case_id": case.id,
        "customer_type": case.customer_type,
        "approved_by": approval.actor,
        "approved_on": approval.at.strftime("%d.%m.%Y"),
    }
