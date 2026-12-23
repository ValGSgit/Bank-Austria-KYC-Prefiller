"""Fills a PDF form with the approved questionnaire. The fields stay editable.

The template is a fillable PDF in app/templates/ whose form fields are named like the
questionnaire's fields (full_name, case_id and so on). A flat PDF without form fields
cannot be filled; use the Word file or have the fields added once.
"""

from __future__ import annotations

import io
from pathlib import Path

from pypdf import PdfReader, PdfWriter
from pypdf.generic import BooleanObject, NameObject

from .export_docx import TEMPLATES


def template(name: str) -> Path:
    return TEMPLATES / f"{name}.pdf"


def form_fields(path: Path) -> list[str]:
    return list(PdfReader(str(path)).get_fields() or {})


def not_showable(values: dict[str, str]) -> list[str]:
    """Letters the standard fonts of PDF forms do not have. Some viewers would leave them out without a word."""
    return sorted({c for v in values.values() for c in v if not c.encode("cp1252", "ignore")})


def fill_pdf(name: str, values: dict[str, str]) -> bytes:
    writer = PdfWriter(clone_from=PdfReader(str(template(name))))
    for page in writer.pages:
        writer.update_page_form_field_values(page, values, auto_regenerate=False)
    # Viewers draw the values again, so they look right after an edit too.
    writer.root_object["/AcroForm"][NameObject("/NeedAppearances")] = BooleanObject(True)
    out = io.BytesIO()
    writer.write(out)
    return out.getvalue()
