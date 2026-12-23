"""Builds the placeholder Word template from the questionnaire config.

Only needed until Bank Austria shares its own form. Run from backend/:
    python -m scripts.make_template
"""

from itertools import groupby

from docx import Document
from docx.oxml import OxmlElement
from docx.oxml.ns import qn
from docx.shared import Cm, Pt, RGBColor
from reportlab.lib.pagesizes import A4
from reportlab.pdfgen.canvas import Canvas

from app.export_docx import TEMPLATES
from app.pipeline import load_questionnaire

NAME = "private_customer_v1"
GREY = RGBColor(0x5C, 0x5C, 0x58)


def underline_row(cell) -> None:
    borders = OxmlElement("w:tcBorders")
    bottom = OxmlElement("w:bottom")
    for key, value in (("val", "single"), ("sz", "4"), ("color", "D6D5CF")):
        bottom.set(qn(f"w:{key}"), value)
    borders.append(bottom)
    cell._tc.get_or_add_tcPr().append(borders)


def add_rows(doc, rows: list[tuple[str, str]]) -> None:
    table = doc.add_table(rows=0, cols=2)
    table.autofit = False
    for label, key in rows:
        cells = table.add_row().cells
        for cell, width, text in zip(cells, (Cm(6), Cm(11)), (label, "{{" + key + "}}"), strict=True):
            cell.width = width
            p = cell.paragraphs[0]
            p.paragraph_format.space_before = p.paragraph_format.space_after = Pt(5)
            run = p.add_run(text)
            if cell is cells[0]:
                run.font.color.rgb = GREY
            underline_row(cell)


def pdf_form() -> None:
    """The same form as a fillable PDF."""
    c = Canvas(str(TEMPLATES / f"{NAME}.pdf"), pagesize=A4, invariant=1)
    c.setFont("Helvetica-Bold", 18)
    c.drawString(57, 780, "KYC questionnaire, private customer")
    c.setFont("Helvetica", 10)
    c.drawString(57, 762, "Placeholder form for the prototype. Not an official Bank Austria document.")
    groups = [("Case", [("Case", "case_id"), ("Customer type", "customer_type")])]
    groups += [(s, [(f["label"], f["id"]) for f in fields]) for s, fields in groupby(load_questionnaire(NAME), key=lambda f: f["section"])]
    groups += [("Approval", [("Approved by", "approved_by"), ("Approved on", "approved_on")])]
    y = 730
    for section, rows in groups:
        c.setFont("Helvetica-Bold", 12)
        c.drawString(57, y, section)
        y -= 26
        for label, key in rows:
            c.setFont("Helvetica", 10)
            c.drawString(57, y + 5, label)
            c.acroForm.textfield(name=key, tooltip=label, x=220, y=y, width=318, height=19, fontSize=10, borderWidth=0.5, forceBorder=True)
            y -= 25
        y -= 8
    c.save()


def main() -> None:
    pdf_form()
    doc = Document()
    doc.core_properties.author = "KYC Pre-fill prototype"
    doc.core_properties.title = "KYC questionnaire, private customer"
    page = doc.sections[0]
    page.page_width, page.page_height = Cm(21), Cm(29.7)
    page.left_margin = page.right_margin = Cm(2)
    page.top_margin = page.bottom_margin = Cm(1.8)
    normal = doc.styles["Normal"]
    normal.font.name, normal.font.size = "Calibri", Pt(11)
    for level, size in ((1, 20), (2, 13)):
        style = doc.styles[f"Heading {level}"]
        style.font.name, style.font.size, style.font.color.rgb = "Calibri", Pt(size), RGBColor(0x1C, 0x1C, 0x1E)
        style.element.rPr.rFonts.attrib.pop(qn("w:asciiTheme"), None)
        style.element.rPr.rFonts.attrib.pop(qn("w:hAnsiTheme"), None)

    doc.add_heading("KYC questionnaire, private customer", 1)
    intro = doc.add_paragraph().add_run("Placeholder form for the prototype. Not an official Bank Austria document.")
    intro.font.color.rgb = GREY
    add_rows(doc, [("Case", "case_id"), ("Customer type", "customer_type")])
    for section, fields in groupby(load_questionnaire(NAME), key=lambda f: f["section"]):
        doc.add_heading(section, 2)
        add_rows(doc, [(f["label"], f["id"]) for f in fields])
    doc.add_heading("Approval", 2)
    add_rows(doc, [("Approved by", "approved_by"), ("Approved on", "approved_on")])
    TEMPLATES.mkdir(exist_ok=True)
    doc.save(str(TEMPLATES / f"{NAME}.docx"))


if __name__ == "__main__":
    main()
