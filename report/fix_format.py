"""Fix formatting inconsistencies in ClarifySQL_Major_Project_Report.docx without rewriting content."""

from __future__ import annotations

from pathlib import Path

from docx import Document
from docx.enum.table import WD_TABLE_ALIGNMENT
from docx.enum.text import WD_ALIGN_PARAGRAPH
from docx.oxml.ns import qn
from docx.shared import Pt

DOCX_PATH = Path(__file__).resolve().parent / "ClarifySQL_Major_Project_Report.docx"


def _set_style_font(style, font_name: str, size_pt: float) -> None:
    style.font.name = font_name
    style.font.size = Pt(size_pt)
    rPr = style.element.get_or_add_rPr()
    rFonts = rPr.find(qn("w:rFonts"))
    if rFonts is None:
        from docx.oxml import OxmlElement

        rFonts = OxmlElement("w:rFonts")
        rPr.append(rFonts)
    rFonts.set(qn("w:ascii"), font_name)
    rFonts.set(qn("w:hAnsi"), font_name)
    rFonts.set(qn("w:cs"), font_name)


def main() -> None:
    doc = Document(str(DOCX_PATH))

    # 1. Fix default Normal & List Bullet styles
    _set_style_font(doc.styles["Normal"], "Times New Roman", 12)
    doc.styles["Normal"].paragraph_format.line_spacing = 1.5

    if "List Bullet" in doc.styles:
        _set_style_font(doc.styles["List Bullet"], "Times New Roman", 12)
        doc.styles["List Bullet"].paragraph_format.line_spacing = 1.5

    # 2. Ensure ALL tables are centered and table cells use Times New Roman 11 pt
    for tbl in doc.tables:
        tbl.alignment = WD_TABLE_ALIGNMENT.CENTER
        for row in tbl.rows:
            for cell in row.cells:
                for p in cell.paragraphs:
                    p.paragraph_format.line_spacing = 1.0
                    for r in p.runs:
                        r.font.name = "Times New Roman"
                        r.font.size = Pt(11)

    # 3. Ensure List of Tables lists Table 2.1 (present in Chapter 2)
    for p in doc.paragraphs:
        if "[Tables and page numbers will be populated" in p.text:
            p.text = ""
            p.alignment = WD_ALIGN_PARAGRAPH.LEFT
            p.paragraph_format.line_spacing = 1.35
            r = p.add_run(
                "Table 2.1: Comparative Study of Ambiguity-Aware Text-to-SQL Approaches  ....  [Update in Word]"
            )
            r.font.name = "Times New Roman"
            r.font.size = Pt(12)
            r.italic = False
            break

    doc.save(str(DOCX_PATH))
    print(f"Formatting fixes applied and saved: {DOCX_PATH}")


if __name__ == "__main__":
    main()
