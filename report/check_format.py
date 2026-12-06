"""Compliance checker for ClarifySQL_Major_Project_Report.docx against JECRC sample rules."""

from __future__ import annotations

from pathlib import Path

from docx import Document
from docx.enum.table import WD_TABLE_ALIGNMENT
from docx.enum.text import WD_ALIGN_PARAGRAPH
from docx.oxml.ns import qn

DOCX_PATH = Path(__file__).resolve().parent / "ClarifySQL_Major_Project_Report.docx"


def main() -> None:
    doc = Document(str(DOCX_PATH))
    issues: list[str] = []

    # 1. Default styles check
    normal = doc.styles["Normal"]
    if normal.font.name != "Times New Roman":
        issues.append(f"Normal style font is {normal.font.name!r}, expected 'Times New Roman'.")

    # 2. Sections: A4, Margins, Page Numbering
    expected_fmts = [None, "lowerRoman", "decimal"]
    for idx, sec in enumerate(doc.sections):
        w, h = round(sec.page_width.inches, 2), round(sec.page_height.inches, 2)
        if (w, h) != (8.27, 11.69):
            issues.append(f"Section {idx} size is ({w}, {h}), expected A4 (8.27, 11.69).")
        if (
            round(sec.top_margin.inches, 2),
            round(sec.bottom_margin.inches, 2),
            round(sec.left_margin.inches, 2),
            round(sec.right_margin.inches, 2),
        ) != (1.0, 1.0, 1.5, 1.0):
            issues.append(f"Section {idx} margins do not match (1.0, 1.0, 1.5, 1.0).")

        pg = sec._sectPr.find(qn("w:pgNumType"))
        fmt = pg.attrib.get(qn("w:fmt")) if pg is not None else None
        if idx < len(expected_fmts) and fmt != expected_fmts[idx]:
            issues.append(f"Section {idx} pgNumType fmt={fmt!r}, expected {expected_fmts[idx]!r}.")

        footer_text = "".join(p.text for p in sec.footer.paragraphs)
        has_page_fld = any("PAGE" in (el.text or "") for p in sec.footer.paragraphs for el in p._p.findall(f".//{qn('w:instrText')}"))
        if idx == 0 and (footer_text.strip() or has_page_fld):
            issues.append("Section 0 (Cover) footer should have no page number.")
        if idx > 0 and not has_page_fld:
            issues.append(f"Section {idx} footer is missing PAGE field.")

    # 3. Tables: centered, caption above
    for idx, tbl in enumerate(doc.tables):
        if tbl.alignment != WD_TABLE_ALIGNMENT.CENTER:
            issues.append(f"Table {idx} is not centered (alignment={tbl.alignment}).")

    # 4. Headings, Captions & Body Paragraphs
    seen_texts = [p.text.strip() for p in doc.paragraphs if p.text.strip()]
    for p in doc.paragraphs:
        txt = p.text.strip()
        if not txt or "...." in txt:
            continue
        if txt.startswith("Table ") and ":" in txt:
            if p.alignment != WD_ALIGN_PARAGRAPH.CENTER:
                issues.append(f"Table caption not centered: {txt}")
            for r in p.runs:
                if r.font.name != "Garamond" or not r.bold or (r.font.size and r.font.size.pt != 10):
                    issues.append(f"Table caption style mismatch ({r.font.name}, bold={r.bold}, pt={r.font.size.pt if r.font.size else None}): {txt}")
        if txt.startswith("CHAPTER "):
            for r in p.runs:
                if r.font.name != "Times New Roman" or not r.bold or (r.font.size and r.font.size.pt != 18):
                    issues.append(f"Chapter title style mismatch: {txt}")

    # 5. Missing sections check (ignore TOC lines containing '....')
    body_headings = {t for t in seen_texts if "...." not in t}
    expected_markers = [
        "DECLARATION",
        "CERTIFICATE",
        "ACKNOWLEDGEMENT",
        "ABSTRACT",
        "TABLE OF CONTENTS",
        "LIST OF FIGURES",
        "LIST OF TABLES",
        "LIST OF ABBREVIATIONS",
        "CHAPTER 1: INTRODUCTION",
        "CHAPTER 2: LITERATURE REVIEW / ANALYSIS",
        "CHAPTER 3: SYSTEM DESIGN",
        "CHAPTER 4: IMPLEMENTATION",
        "CHAPTER 5: TESTING & RESULTS",
        "CHAPTER 6: CONCLUSION & FUTURE WORK",
        "BIBLIOGRAPHY / REFERENCES",
    ]
    missing_sections = [m for m in expected_markers if m not in body_headings]

    print("=== COMPLIANCE CHECK RESULTS ===")
    print(f"Document: {DOCX_PATH}")
    print(f"Sections: {len(doc.sections)} | Paragraphs: {len(doc.paragraphs)} | Tables: {len(doc.tables)}")
    print("Formatting issues found:", len(issues))
    for iss in issues:
        print("  [ISSUE]", iss)
    print("Unwritten / pending report sections:", len(missing_sections))
    for m in missing_sections:
        print("  [PENDING]", m)


if __name__ == "__main__":
    main()
