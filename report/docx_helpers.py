"""Shared formatting helpers for appending chapters to ClarifySQL_Major_Project_Report.docx."""

from __future__ import annotations

from docx import Document
from docx.enum.table import WD_TABLE_ALIGNMENT
from docx.enum.text import WD_ALIGN_PARAGRAPH, WD_COLOR_INDEX
from docx.shared import Pt

FONT_BODY = "Times New Roman"
FONT_CAPTION = "Garamond"


def style_run(
    run,
    *,
    font_name: str = FONT_BODY,
    size_pt: float = 12,
    bold: bool = False,
    italic: bool = False,
    highlight: WD_COLOR_INDEX | None = None,
) -> None:
    run.font.name = font_name
    run.font.size = Pt(size_pt)
    run.bold = bold
    run.italic = italic
    if highlight is not None:
        run.font.highlight_color = highlight


def add_rich_paragraph(
    doc: Document,
    segments: list[tuple[str, dict]],
    *,
    align: WD_ALIGN_PARAGRAPH = WD_ALIGN_PARAGRAPH.JUSTIFY,
    line_spacing: float = 1.5,
    space_before: float = 0,
    space_after: float = 6,
):
    p = doc.add_paragraph()
    p.alignment = align
    p.paragraph_format.line_spacing = line_spacing
    p.paragraph_format.space_before = Pt(space_before)
    p.paragraph_format.space_after = Pt(space_after)
    for text, opts in segments:
        r = p.add_run(text)
        style_run(r, **opts)
    return p


def add_body(doc: Document, text: str, *, italic: bool = False, space_after: float = 6) -> None:
    add_rich_paragraph(
        doc,
        [(text, {"size_pt": 12, "italic": italic})],
        align=WD_ALIGN_PARAGRAPH.JUSTIFY,
        line_spacing=1.5,
        space_after=space_after,
    )


def add_bullet(doc: Document, text: str, *, bold_prefix: str = "") -> None:
    p = doc.add_paragraph(style="List Bullet")
    p.alignment = WD_ALIGN_PARAGRAPH.JUSTIFY
    p.paragraph_format.line_spacing = 1.5
    p.paragraph_format.space_after = Pt(4)
    if bold_prefix:
        r_pre = p.add_run(bold_prefix)
        style_run(r_pre, size_pt=12, bold=True)
    r = p.add_run(text)
    style_run(r, size_pt=12)


def add_chapter_title(doc: Document, title: str) -> None:
    add_rich_paragraph(
        doc,
        [(title, {"size_pt": 18, "bold": True})],
        align=WD_ALIGN_PARAGRAPH.CENTER,
        line_spacing=1.5,
        space_before=0,
        space_after=14,
    )


def add_h2(doc: Document, title: str) -> None:
    add_rich_paragraph(
        doc,
        [(title, {"size_pt": 14, "bold": True})],
        align=WD_ALIGN_PARAGRAPH.LEFT,
        line_spacing=1.5,
        space_before=12,
        space_after=6,
    )


def add_h3(doc: Document, title: str) -> None:
    add_rich_paragraph(
        doc,
        [(title, {"size_pt": 12, "bold": True})],
        align=WD_ALIGN_PARAGRAPH.LEFT,
        line_spacing=1.5,
        space_before=12,
        space_after=4,
    )


def add_table_caption(doc: Document, caption: str) -> None:
    """Table caption ABOVE table: Garamond, Bold, 10 pt, Centered."""
    add_rich_paragraph(
        doc,
        [(caption, {"font_name": FONT_CAPTION, "size_pt": 10, "bold": True})],
        align=WD_ALIGN_PARAGRAPH.CENTER,
        line_spacing=1.15,
        space_before=8,
        space_after=4,
    )


def add_figure_caption(doc: Document, caption: str) -> None:
    """Figure caption BELOW figure: Garamond, Bold, 10 pt, Centered."""
    add_rich_paragraph(
        doc,
        [(caption, {"font_name": FONT_CAPTION, "size_pt": 10, "bold": True})],
        align=WD_ALIGN_PARAGRAPH.CENTER,
        line_spacing=1.15,
        space_before=4,
        space_after=10,
    )


def add_styled_table(doc: Document, headers: list[str], rows: list[list[str]]) -> None:
    """Create a centered Table Grid with Times New Roman 11 pt single-spaced cells."""
    tbl = doc.add_table(rows=1, cols=len(headers))
    tbl.style = "Table Grid"
    tbl.alignment = WD_TABLE_ALIGNMENT.CENTER

    hdr_cells = tbl.rows[0].cells
    for idx, text in enumerate(headers):
        hdr_cells[idx].text = text
        for p in hdr_cells[idx].paragraphs:
            p.paragraph_format.line_spacing = 1.0
            p.paragraph_format.space_before = Pt(2)
            p.paragraph_format.space_after = Pt(2)
            for r in p.runs:
                style_run(r, size_pt=11, bold=True)

    for row_data in rows:
        cells = tbl.add_row().cells
        for idx, text in enumerate(row_data):
            cells[idx].text = ""
            p = cells[idx].paragraphs[0]
            p.paragraph_format.line_spacing = 1.0
            p.paragraph_format.space_before = Pt(2)
            p.paragraph_format.space_after = Pt(2)
            if "[VERIFY]" in text:
                parts = text.split("[VERIFY]")
                for i_part, part in enumerate(parts):
                    if part:
                        style_run(p.add_run(part), size_pt=11)
                    if i_part < len(parts) - 1:
                        style_run(
                            p.add_run("[VERIFY]"),
                            size_pt=11,
                            bold=True,
                            highlight=WD_COLOR_INDEX.YELLOW,
                        )
            else:
                style_run(p.add_run(text), size_pt=11)
