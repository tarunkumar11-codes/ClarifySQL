"""Build ClarifySQL JECRC University Major Project Report (.docx).

Stage 1: Front Matter + Chapter 1 (Introduction).
Follows JU_Sample_Major_Project_Report.docx formatting and structure strictly.
"""

from __future__ import annotations

from pathlib import Path

from docx import Document
from docx.enum.section import WD_SECTION
from docx.enum.text import WD_ALIGN_PARAGRAPH, WD_COLOR_INDEX
from docx.oxml import OxmlElement
from docx.oxml.ns import qn
from docx.shared import Inches, Pt

ROOT = Path(__file__).resolve().parent.parent
LOGO_PATH = ROOT / "report" / "assets" / "jecrc_logo.png"
OUTPUT_DOCX = ROOT / "report" / "ClarifySQL_Major_Project_Report.docx"

FONT_BODY = "Times New Roman"
FONT_CAPTION = "Garamond"


def _apply_page_setup(section) -> None:
    """Configure A4 paper and JECRC margins (Top/Bottom/Right 1\", Left 1.5\")."""
    section.page_width = Inches(8.27)
    section.page_height = Inches(11.69)
    section.top_margin = Inches(1.0)
    section.bottom_margin = Inches(1.0)
    section.left_margin = Inches(1.5)
    section.right_margin = Inches(1.0)
    section.header_distance = Inches(0.5)
    section.footer_distance = Inches(0.5)


def _set_page_number_format(section, fmt: str, start: int | None = None) -> None:
    """Set XML w:pgNumType (e.g., 'lowerRoman' or 'decimal') on a section."""
    sectPr = section._sectPr
    for existing in sectPr.findall(qn("w:pgNumType")):
        sectPr.remove(existing)
    pg_num = OxmlElement("w:pgNumType")
    pg_num.set(qn("w:fmt"), fmt)
    if start is not None:
        pg_num.set(qn("w:start"), str(start))
    sectPr.append(pg_num)


def _add_page_number_footer(section) -> None:
    """Add centered dynamic PAGE field to the section footer."""
    footer = section.footer
    footer.is_linked_to_previous = False
    p = footer.paragraphs[0] if footer.paragraphs else footer.add_paragraph()
    p.alignment = WD_ALIGN_PARAGRAPH.CENTER
    p.text = ""

    run_begin = p.add_run()
    fld_begin = OxmlElement("w:fldChar")
    fld_begin.set(qn("w:fldCharType"), "begin")
    run_begin._r.append(fld_begin)

    run_instr = p.add_run()
    instr = OxmlElement("w:instrText")
    instr.set(qn("xml:space"), "preserve")
    instr.text = " PAGE "
    run_instr._r.append(instr)

    run_sep = p.add_run()
    fld_sep = OxmlElement("w:fldChar")
    fld_sep.set(qn("w:fldCharType"), "separate")
    run_sep._r.append(fld_sep)

    run_num = p.add_run("1")
    run_num.font.name = FONT_BODY
    run_num.font.size = Pt(11)

    run_end = p.add_run()
    fld_end = OxmlElement("w:fldChar")
    fld_end.set(qn("w:fldCharType"), "end")
    run_end._r.append(fld_end)


def _clear_footer(section) -> None:
    """Ensure cover page footer has no page number."""
    footer = section.footer
    footer.is_linked_to_previous = False
    for p in footer.paragraphs:
        p.text = ""


def _style_run(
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


def _add_rich_paragraph(
    doc: Document,
    segments: list[tuple[str, dict]],
    *,
    align: WD_ALIGN_PARAGRAPH = WD_ALIGN_PARAGRAPH.JUSTIFY,
    line_spacing: float = 1.5,
    space_before: float = 0,
    space_after: float = 6,
) -> None:
    p = doc.add_paragraph()
    p.alignment = align
    p.paragraph_format.line_spacing = line_spacing
    p.paragraph_format.space_before = Pt(space_before)
    p.paragraph_format.space_after = Pt(space_after)
    for text, opts in segments:
        r = p.add_run(text)
        _style_run(r, **opts)
    return p


def _add_body(doc: Document, text: str, *, italic: bool = False, space_after: float = 6) -> None:
    _add_rich_paragraph(
        doc,
        [(text, {"size_pt": 12, "italic": italic})],
        align=WD_ALIGN_PARAGRAPH.JUSTIFY,
        line_spacing=1.5,
        space_after=space_after,
    )


def _add_front_heading(doc: Document, title: str, *, italic: bool = False, space_after: float = 12) -> None:
    _add_rich_paragraph(
        doc,
        [(title, {"size_pt": 16, "bold": True, "italic": italic})],
        align=WD_ALIGN_PARAGRAPH.CENTER,
        line_spacing=1.5,
        space_before=0,
        space_after=space_after,
    )


def _add_chapter_title(doc: Document, title: str) -> None:
    _add_rich_paragraph(
        doc,
        [(title, {"size_pt": 18, "bold": True})],
        align=WD_ALIGN_PARAGRAPH.CENTER,
        line_spacing=1.5,
        space_before=0,
        space_after=14,
    )


def _add_h2(doc: Document, title: str) -> None:
    """Second-order heading (e.g., 1.1 Background of the Study): 14 pt Bold, 12 pt before."""
    _add_rich_paragraph(
        doc,
        [(title, {"size_pt": 14, "bold": True})],
        align=WD_ALIGN_PARAGRAPH.LEFT,
        line_spacing=1.5,
        space_before=12,
        space_after=6,
    )


def _add_h3(doc: Document, title: str) -> None:
    """Third-order heading (e.g., 2.3.1 ...): 12 pt Bold, 12 pt before."""
    _add_rich_paragraph(
        doc,
        [(title, {"size_pt": 12, "bold": True})],
        align=WD_ALIGN_PARAGRAPH.LEFT,
        line_spacing=1.5,
        space_before=12,
        space_after=4,
    )


def _ph(text: str) -> tuple[str, dict]:
    """Yellow-highlighted placeholder run segment."""
    return (text, {"size_pt": 12, "highlight": WD_COLOR_INDEX.YELLOW})


def _build_cover_page(doc: Document) -> None:
    _add_rich_paragraph(
        doc,
        [("MAJOR PROJECT REPORT", {"size_pt": 18, "bold": True})],
        align=WD_ALIGN_PARAGRAPH.CENTER,
        line_spacing=1.15,
        space_after=8,
    )
    _add_rich_paragraph(
        doc,
        [("on", {"size_pt": 14, "bold": False})],
        align=WD_ALIGN_PARAGRAPH.CENTER,
        line_spacing=1.15,
        space_after=8,
    )
    _add_rich_paragraph(
        doc,
        [
            (
                "“ClarifySQL: Execution-Based Ambiguity Detection and Preview Clarification for Safe Text-to-SQL”",
                {"size_pt": 16, "bold": True},
            )
        ],
        align=WD_ALIGN_PARAGRAPH.CENTER,
        line_spacing=1.25,
        space_after=14,
    )
    _add_rich_paragraph(
        doc,
        [
            (
                "Submitted in partial fulfillment of the requirements for the award of the degree of",
                {"size_pt": 12, "italic": True},
            )
        ],
        align=WD_ALIGN_PARAGRAPH.CENTER,
        line_spacing=1.25,
        space_after=10,
    )
    _add_rich_paragraph(
        doc,
        [("BACHELOR OF TECHNOLOGY", {"size_pt": 14, "bold": True})],
        align=WD_ALIGN_PARAGRAPH.CENTER,
        line_spacing=1.15,
        space_after=4,
    )
    _add_rich_paragraph(
        doc,
        [("in", {"size_pt": 12, "italic": True})],
        align=WD_ALIGN_PARAGRAPH.CENTER,
        line_spacing=1.15,
        space_after=4,
    )
    _add_rich_paragraph(
        doc,
        [("COMPUTER SCIENCE AND ENGINEERING", {"size_pt": 14, "bold": True})],
        align=WD_ALIGN_PARAGRAPH.CENTER,
        line_spacing=1.15,
        space_after=16,
    )

    if LOGO_PATH.exists():
        p_logo = doc.add_paragraph()
        p_logo.alignment = WD_ALIGN_PARAGRAPH.CENTER
        p_logo.paragraph_format.space_after = Pt(16)
        p_logo.add_run().add_picture(str(LOGO_PATH), width=Inches(2.35))

    _add_rich_paragraph(
        doc,
        [("Submitted By:", {"size_pt": 12, "bold": True})],
        align=WD_ALIGN_PARAGRAPH.CENTER,
        line_spacing=1.3,
        space_after=4,
    )
    _add_rich_paragraph(
        doc,
        [
            ("[STUDENT NAME]", {"size_pt": 12, "bold": True, "highlight": WD_COLOR_INDEX.YELLOW}),
            (" (", {"size_pt": 12}),
            ("[REG. NO.]", {"size_pt": 12, "highlight": WD_COLOR_INDEX.YELLOW}),
            (")", {"size_pt": 12}),
        ],
        align=WD_ALIGN_PARAGRAPH.CENTER,
        line_spacing=1.3,
        space_after=14,
    )

    _add_rich_paragraph(
        doc,
        [("Under the Supervision of", {"size_pt": 12, "bold": True})],
        align=WD_ALIGN_PARAGRAPH.CENTER,
        line_spacing=1.3,
        space_after=4,
    )
    _add_rich_paragraph(
        doc,
        [
            ("[GUIDE NAME]", {"size_pt": 12, "bold": True, "highlight": WD_COLOR_INDEX.YELLOW}),
            ("\n", {"size_pt": 12}),
            ("(", {"size_pt": 12}),
            ("[DESIGNATION]", {"size_pt": 12, "highlight": WD_COLOR_INDEX.YELLOW}),
            (")", {"size_pt": 12}),
        ],
        align=WD_ALIGN_PARAGRAPH.CENTER,
        line_spacing=1.3,
        space_after=20,
    )

    _add_rich_paragraph(
        doc,
        [
            ("Department of Computer Science and Engineering\n", {"size_pt": 16, "bold": True}),
            ("JECRC University, Jaipur\n", {"size_pt": 16, "bold": True}),
            ("Session: ", {"size_pt": 16, "bold": True}),
            ("[SESSION]", {"size_pt": 16, "bold": True, "highlight": WD_COLOR_INDEX.YELLOW}),
        ],
        align=WD_ALIGN_PARAGRAPH.CENTER,
        line_spacing=1.25,
        space_after=0,
    )


def _build_declaration(doc: Document) -> None:
    _add_front_heading(doc, "DECLARATION")
    _add_rich_paragraph(
        doc,
        [
            ("I, ", {"size_pt": 12}),
            _ph("[STUDENT NAME]"),
            (
                ", certify that my major project work embodied in this Report entitled “ClarifySQL: Execution-Based Ambiguity Detection and Preview Clarification for Safe Text-to-SQL” is my own bonafide work carried out by me under the supervision of ",
                {"size_pt": 12},
            ),
            _ph("[GUIDE NAME]"),
            (
                " (Guide) at the Department of Computer Science & Engineering, JECRC University, Jaipur. The work is original and has not been submitted earlier as a whole or in part for the award of any degree/diploma at this or any other Institution / University in India or abroad.",
                {"size_pt": 12},
            ),
        ],
        align=WD_ALIGN_PARAGRAPH.JUSTIFY,
        line_spacing=1.5,
        space_after=24,
    )
    _add_rich_paragraph(
        doc,
        [("Date: ", {"size_pt": 12}), _ph("[DATE]")],
        align=WD_ALIGN_PARAGRAPH.LEFT,
        space_after=4,
    )
    _add_rich_paragraph(
        doc,
        [("Place: Jaipur", {"size_pt": 12})],
        align=WD_ALIGN_PARAGRAPH.LEFT,
        space_after=24,
    )
    _add_rich_paragraph(
        doc,
        [
            ("Signature of Student\n", {"size_pt": 12, "bold": True}),
            ("[STUDENT NAME]", {"size_pt": 12, "highlight": WD_COLOR_INDEX.YELLOW}),
            ("\n(Reg. No. ", {"size_pt": 12}),
            _ph("[REG. NO.]"),
            (")", {"size_pt": 12}),
        ],
        align=WD_ALIGN_PARAGRAPH.RIGHT,
        line_spacing=1.35,
        space_after=24,
    )
    _add_rich_paragraph(
        doc,
        [("Counter Signature\nGuide", {"size_pt": 12, "bold": True})],
        align=WD_ALIGN_PARAGRAPH.RIGHT,
        line_spacing=1.35,
        space_after=0,
    )
    doc.add_page_break()


def _build_certificate(doc: Document) -> None:
    _add_front_heading(doc, "CERTIFICATE")
    _add_rich_paragraph(
        doc,
        [
            (
                "This is to certify that the Major Project titled “ClarifySQL: Execution-Based Ambiguity Detection and Preview Clarification for Safe Text-to-SQL” has been successfully completed by ",
                {"size_pt": 12},
            ),
            _ph("[STUDENT NAME]"),
            (", Reg. No. ", {"size_pt": 12}),
            _ph("[REG. NO.]"),
            (
                ", under my supervision during VII Semester of B.Tech. (CSE), JECRC University, Jaipur.",
                {"size_pt": 12},
            ),
        ],
        align=WD_ALIGN_PARAGRAPH.JUSTIFY,
        line_spacing=1.5,
        space_after=36,
    )
    _add_rich_paragraph(
        doc,
        [
            ("(Project Guide Signature)\n", {"size_pt": 12, "bold": True}),
            ("Name: ", {"size_pt": 12}),
            _ph("[GUIDE NAME]"),
            ("\nDesignation: ", {"size_pt": 12}),
            _ph("[DESIGNATION]"),
        ],
        align=WD_ALIGN_PARAGRAPH.LEFT,
        line_spacing=1.4,
        space_after=28,
    )
    _add_rich_paragraph(
        doc,
        [
            ("(HOD Signature)\n", {"size_pt": 12, "bold": True}),
            ("Head, Department of CSE", {"size_pt": 12}),
        ],
        align=WD_ALIGN_PARAGRAPH.LEFT,
        line_spacing=1.4,
        space_after=28,
    )
    _add_rich_paragraph(
        doc,
        [
            ("(Dean Signature)\n", {"size_pt": 12, "bold": True}),
            ("Dean, School of Engineering", {"size_pt": 12}),
        ],
        align=WD_ALIGN_PARAGRAPH.LEFT,
        line_spacing=1.4,
        space_after=0,
    )
    doc.add_page_break()


def _build_acknowledgement(doc: Document) -> None:
    _add_front_heading(doc, "ACKNOWLEDGEMENT")
    _add_rich_paragraph(
        doc,
        [
            (
                "[CONFIRM / WRITE IN YOUR OWN WORDS: Write a personal acknowledgement paragraph thanking the people who supported this project.]",
                {"size_pt": 12, "bold": True, "highlight": WD_COLOR_INDEX.YELLOW},
            )
        ],
        align=WD_ALIGN_PARAGRAPH.JUSTIFY,
        line_spacing=1.5,
        space_after=12,
    )
    _add_body(doc, "Points to include (per university sample guidelines):")
    for item in [
        "Project Guide ([GUIDE NAME], [DESIGNATION]) for technical guidance and feedback.",
        "Head of Department and Faculty Members of the Department of Computer Science & Engineering.",
        "JECRC University, Jaipur, for providing the academic environment and resources.",
        "Peers, classmates, and family for their encouragement throughout the project.",
    ]:
        p = doc.add_paragraph(style="List Bullet")
        p.paragraph_format.line_spacing = 1.5
        r = p.add_run(item)
        _style_run(r, size_pt=12)
    doc.add_page_break()


def _build_abstract(doc: Document) -> None:
    _add_front_heading(doc, "ABSTRACT", italic=True, space_after=0)
    # Sample rule: Two blank lines (12 pt) after the ABSTRACT heading.
    for _ in range(2):
        blank = doc.add_paragraph()
        blank.paragraph_format.line_spacing = 1.0
        blank.paragraph_format.space_before = Pt(0)
        blank.paragraph_format.space_after = Pt(0)
        r = blank.add_run("")
        _style_run(r, size_pt=12)

    abstract_text = (
        "Natural-language database interfaces often fail on underspecified business queries "
        "because a single-shot translator guesses one SQL interpretation silently, risking "
        "inaccurate reports when revenue metrics, location columns, or fiscal calendars are "
        "ambiguous. This project presents ClarifySQL, a safe Text-to-SQL system featuring an "
        "execution-based Clarification Engine tailored to Indian e-commerce analytics. Instead "
        "of relying solely on textual LLM self-reflection, ClarifySQL generates three candidate "
        "SQL variants, validates every query through a sqlglot AST allow-list, executes them "
        "over a read-only SQLite connection with row caps and timeouts, and hashes canonical "
        "result sets to detect true semantic disagreement. When outcomes diverge, the interface "
        "presents grounded live previews so users choose by inspecting verified rows, while an "
        "Indian context layer handles April–March fiscal windows, Hinglish normalization, and "
        "lakh/crore formatting. Built with Python 3.12, FastAPI, Pydantic, SQLAlchemy, "
        "Streamlit, and Plotly, the system passes all 72 offline automated tests and achieves "
        "100% pipeline accuracy on the 40-item ClarifyBench-IN offline harness versus 55% for "
        "the baseline; live LLM evaluation remains [PENDING: run full evaluation]."
    )
    word_count = len(abstract_text.split())
    assert 150 <= word_count <= 200, f"Abstract word count {word_count} outside 150-200!"

    _add_body(doc, abstract_text, italic=True, space_after=12)
    _add_rich_paragraph(
        doc,
        [
            ("Keywords: ", {"size_pt": 12, "bold": True, "italic": True}),
            (
                "Ambiguity Resolution, Natural Language Interface, Outcome Previews, "
                "Prompt Injection Defense, Read-Only Execution, Semantic Parsing",
                {"size_pt": 12, "italic": True},
            ),
        ],
        align=WD_ALIGN_PARAGRAPH.JUSTIFY,
        line_spacing=1.5,
        space_after=0,
    )
    doc.add_page_break()


def _build_contents_and_lists(doc: Document) -> None:
    _add_front_heading(doc, "TABLE OF CONTENTS")
    toc_entries = [
        ("DECLARATION", "i"),
        ("CERTIFICATE", "ii"),
        ("ACKNOWLEDGEMENT", "iii"),
        ("ABSTRACT", "iv"),
        ("TABLE OF CONTENTS", "v"),
        ("LIST OF FIGURES", "vi"),
        ("LIST OF TABLES", "vii"),
        ("LIST OF ABBREVIATIONS", "viii"),
        ("CHAPTER 1: INTRODUCTION", "1"),
        ("    1.1 Background of the Study", "1"),
        ("    1.2 Problem Statement", "2"),
        ("    1.3 Objectives of the Project", "3"),
        ("    1.4 Scope of the Project", "4"),
        ("CHAPTER 2: LITERATURE REVIEW / ANALYSIS", "[Update in Word]"),
        ("CHAPTER 3: SYSTEM DESIGN", "[Update in Word]"),
        ("CHAPTER 4: IMPLEMENTATION", "[Update in Word]"),
        ("CHAPTER 5: TESTING & RESULTS", "[Update in Word]"),
        ("CHAPTER 6: CONCLUSION & FUTURE WORK", "[Update in Word]"),
        ("BIBLIOGRAPHY / REFERENCES", "[Update in Word]"),
        ("APPENDICES (A, B, C)", "[Update in Word]"),
    ]
    for label, pg in toc_entries:
        _add_rich_paragraph(
            doc,
            [(f"{label}  ....  {pg}", {"size_pt": 12, "bold": label.startswith("CHAPTER") or label.isupper()})],
            align=WD_ALIGN_PARAGRAPH.LEFT,
            line_spacing=1.35,
            space_after=2,
        )
    doc.add_page_break()

    _add_front_heading(doc, "LIST OF FIGURES")
    _add_body(
        doc,
        "[Figures and page numbers will be populated and updated once Chapters 3–5 diagrams are inserted.]",
        italic=True,
    )
    doc.add_page_break()

    _add_front_heading(doc, "LIST OF TABLES")
    _add_body(
        doc,
        "[Tables and page numbers will be populated and updated once Chapters 2–5 tables are inserted.]",
        italic=True,
    )
    doc.add_page_break()

    _add_front_heading(doc, "LIST OF ABBREVIATIONS")
    abbreviations = [
        ("API", "Application Programming Interface"),
        ("AST", "Abstract Syntax Tree"),
        ("CRUD", "Create, Read, Update, Delete"),
        ("CTE", "Common Table Expression"),
        ("DB", "Database"),
        ("DDL", "Data Definition Language"),
        ("DFD", "Data Flow Diagram"),
        ("DML", "Data Manipulation Language"),
        ("ER", "Entity-Relationship"),
        ("FK", "Foreign Key"),
        ("FY", "Fiscal Year (Indian Financial Year: April 1 to March 31)"),
        ("GMV", "Gross Merchandise Value"),
        ("HTTP", "Hypertext Transfer Protocol"),
        ("INR", "Indian Rupee (₹)"),
        ("JSON", "JavaScript Object Notation"),
        ("LLM", "Large Language Model"),
        ("PK", "Primary Key"),
        ("REST", "Representational State Transfer"),
        ("RTO", "Return to Origin"),
        ("SQL", "Structured Query Language"),
        ("UI", "User Interface"),
        ("UML", "Unified Modeling Language"),
        ("URI", "Uniform Resource Identifier"),
    ]
    tbl = doc.add_table(rows=1, cols=2)
    tbl.style = "Table Grid"
    hdr = tbl.rows[0].cells
    hdr[0].text = "Abbreviation"
    hdr[1].text = "Full Form"
    for cell in hdr:
        for p in cell.paragraphs:
            for r in p.runs:
                _style_run(r, size_pt=11, bold=True)
    for abbr, full in abbreviations:
        row = tbl.add_row().cells
        row[0].text = abbr
        row[1].text = full
        for p in row[0].paragraphs:
            for r in p.runs:
                _style_run(r, size_pt=11, bold=True)
        for p in row[1].paragraphs:
            for r in p.runs:
                _style_run(r, size_pt=11)


def _build_chapter_1(doc: Document) -> None:
    _add_chapter_title(doc, "CHAPTER 1: INTRODUCTION")

    _add_h2(doc, "1.1 Background of the Study")
    _add_body(
        doc,
        "Business analysts, store managers, and non-technical decision makers frequently need "
        "answers from relational databases, such as total revenue, city-wise order counts, or "
        "monthly sales trends. Traditionally, obtaining these answers requires writing Structured "
        "Query Language (SQL) queries or waiting for engineering teams to build custom dashboards. "
        "Natural-language-to-SQL (Text-to-SQL) systems powered by Large Language Models (LLMs) "
        "bridge this gap by translating plain human questions into executable SQL."
    )
    _add_body(
        doc,
        "In practice, however, real-world business questions are rarely completely specified. A "
        "simple query such as \"What are total sales?\" can legitimately mean gross order value "
        "across all orders, net revenue after discounts for fulfilled orders, or a status-wise "
        "breakdown. Similarly, in an Indian e-commerce setting, users often ask mixed-language "
        "(Hinglish) questions such as \"FY 2025 ki total bikri kitna hai?\" or refer to numeric "
        "values in lakhs and crores. When a conventional single-shot Text-to-SQL pipeline encounters "
        "such ambiguity, it silently picks one interpretation and presents the resulting number as "
        "fact, leaving the user unaware that other valid definitions exist."
    )
    _add_body(
        doc,
        "ClarifySQL addresses this reliability and trust gap by introducing an execution-based "
        "Clarification Engine alongside strict SQL safety guards and an Indian business context "
        "layer. Rather than asking the LLM to guess ambiguity from text alone, ClarifySQL generates "
        "multiple candidate SQL queries, validates and executes them safely in read-only mode, "
        "compares their actual result sets, and shows live data previews when interpretations "
        "disagree."
    )

    _add_h2(doc, "1.2 Problem Statement")
    _add_body(
        doc,
        "Existing single-shot Text-to-SQL prototypes suffer from four interconnected problems in "
        "real business environments:"
    )
    for point in [
        "Silent Ambiguity Resolution: Underspecified terms (such as sales, revenue, city, or year) "
        "map to multiple valid database columns or filters, causing single-shot models to return "
        "misleading results without warning the user.",
        "Unreliable Textual Self-Reflection: Asking an LLM in plain text whether a question is "
        "ambiguous often fails—models either miss semantic differences or flag syntactic variations "
        "whose query outputs are actually identical.",
        "Lack of Indian Business Localization: Standard Text-to-SQL systems do not treat the Indian "
        "Fiscal Year (April 1 to March 31) as a distinct ambiguity from the calendar year, do not "
        "normalize Hinglish e-commerce phrasing or lakh/crore units, and format numbers in Western "
        "millions rather than Indian 2-2-3 INR grouping.",
        "Execution and Prompt-Injection Risks: Directly executing LLM-generated SQL without "
        "syntax-tree validation, read-only database isolation, row limits, and untrusted-input "
        "delimiters exposes the underlying database to destructive commands or data leaks.",
    ]:
        p = doc.add_paragraph(style="List Bullet")
        p.paragraph_format.line_spacing = 1.5
        r = p.add_run(point)
        _style_run(r, size_pt=12)

    _add_h2(doc, "1.3 Objectives of the Project")
    _add_body(doc, "The primary objectives of the ClarifySQL project are:")
    for obj in [
        "To design and implement an execution-based ambiguity detector (Feature A) that generates "
        "three candidate SQL variants, executes them safely, and hashes normalized result sets to "
        "separate genuine semantic ambiguity from cosmetic SQL differences.",
        "To build an outcome-grounded preview clarification workflow (Feature B) that presents "
        "real bounded sample rows and summary metrics for each candidate interpretation so users "
        "can resolve ambiguity confidently before final SQL execution.",
        "To integrate an Indian context layer (Feature C) supporting April–March fiscal-year "
        "ambiguity detection, guarded Hinglish and lakh/crore normalization, a business glossary, "
        "and INR (₹ / L / Cr) formatting.",
        "To enforce defense-in-depth SQL safety combining sqlglot AST and token validation, "
        "read-only SQLite execution (mode=ro) with query timeouts and row caps, and prompt-injection "
        "delimiters.",
        "To expose the engine through both a FastAPI REST backend and an interactive Streamlit chat "
        "interface with automatic Plotly visualizations and SQLite feedback persistence, and to "
        "verify the pipeline with automated offline tests and the ClarifyBench-IN benchmark.",
    ]:
        p = doc.add_paragraph(style="List Bullet")
        p.paragraph_format.line_spacing = 1.5
        r = p.add_run(obj)
        _style_run(r, size_pt=12)

    _add_h2(doc, "1.4 Scope of the Project")
    _add_body(
        doc,
        "The implemented prototype targets an Indian e-commerce relational schema (data/shop.db) "
        "comprising five tables: customers, products, orders, order_items, and returns, seeded "
        "deterministically with synthetic records spanning Indian Fiscal Years 2024–25 and 2025–26. "
        "User-facing features include English and Hinglish natural-language querying, single-round "
        "preview-based clarification, a Baseline comparison mode, an Offline Demo Mode powered by "
        "FakeLLMClient for reliable demonstrations without external API calls, automatic Plotly chart "
        "selection, and a separate writable SQLite metadata database (data/clarifysql_meta.db) for "
        "glossary terms and user ratings."
    )
    _add_body(
        doc,
        "At the same time, the scope has clear boundaries: the prototype uses an in-memory "
        "clarification session store without authentication middleware, supports single-turn "
        "clarification rather than nested multi-turn dialogues, and has been tested end-to-end on "
        "SQLite (with PostgreSQL support designed through SQLAlchemy and sqlglot but not tested "
        "against a live PostgreSQL server). Large enterprise schemas with dozens of tables would "
        "additionally require table-pruning before prompting."
    )


def main() -> None:
    doc = Document()

    # Section 0: Cover Page (no page number)
    sec_cover = doc.sections[0]
    _apply_page_setup(sec_cover)
    _clear_footer(sec_cover)
    _build_cover_page(doc)

    # Section 1: Front Matter (Roman i, ii, ...)
    sec_front = doc.add_section(WD_SECTION.NEW_PAGE)
    _apply_page_setup(sec_front)
    _set_page_number_format(sec_front, "lowerRoman", start=1)
    _add_page_number_footer(sec_front)

    _build_declaration(doc)
    _build_certificate(doc)
    _build_acknowledgement(doc)
    _build_abstract(doc)
    _build_contents_and_lists(doc)

    # Section 2: Chapter 1 onward (Arabic 1, 2, ...)
    sec_main = doc.add_section(WD_SECTION.NEW_PAGE)
    _apply_page_setup(sec_main)
    _set_page_number_format(sec_main, "decimal", start=1)
    _add_page_number_footer(sec_main)

    _build_chapter_1(doc)

    OUTPUT_DOCX.parent.mkdir(parents=True, exist_ok=True)
    doc.save(str(OUTPUT_DOCX))
    print(f"Saved report: {OUTPUT_DOCX} ({OUTPUT_DOCX.stat().st_size} bytes)")


if __name__ == "__main__":
    main()
