"""Export ClarifySQL_Major_Project_Report.docx to a formatted A4 PDF preview via Chrome."""

from __future__ import annotations

import html
import subprocess
from pathlib import Path

from docx import Document
from docx.enum.text import WD_ALIGN_PARAGRAPH, WD_COLOR_INDEX
from docx.oxml.ns import qn

ROOT = Path(__file__).resolve().parent.parent
DOCX_PATH = ROOT / "report" / "ClarifySQL_Major_Project_Report.docx"
PDF_PATH = ROOT / "report" / "ClarifySQL_Major_Project_Report.pdf"
HTML_PATH = ROOT / "report" / "preview_report.html"
LOGO_PATH = ROOT / "report" / "assets" / "jecrc_logo.png"
CHROME_EXE = Path(r"C:\Program Files\Google\Chrome\Application\chrome.exe")


def _align_css(align) -> str:
    if align == WD_ALIGN_PARAGRAPH.CENTER:
        return "center"
    if align == WD_ALIGN_PARAGRAPH.RIGHT:
        return "right"
    if align == WD_ALIGN_PARAGRAPH.LEFT:
        return "left"
    return "justify"


def _render_paragraph(p) -> str:
    # Check if paragraph contains an embedded image (JECRC logo)
    if p._p.findall(f".//{qn('w:drawing')}"):
        return (
            f'<p style="text-align:center;margin:12pt 0;">'
            f'<img src="{LOGO_PATH.as_uri()}" style="width:2.35in;" /></p>'
        )

    # Check if paragraph contains a page break
    has_br = any(
        br.attrib.get(qn("w:type")) == "page"
        for br in p._p.findall(f".//{qn('w:br')}")
    )
    has_sect_br = p._p.find(f"{qn('w:pPr')}/{qn('w:sectPr')}") is not None

    spans: list[str] = []
    for r in p.runs:
        txt = html.escape(r.text).replace("\n", "<br/>")
        if not txt:
            continue
        font = r.font.name or "Times New Roman"
        sz = f"{r.font.size.pt}pt" if r.font.size else "12pt"
        weight = "bold" if r.bold else "normal"
        fstyle = "italic" if r.italic else "normal"
        bg = "background:#fef08a;padding:0 2px;" if r.font.highlight_color == WD_COLOR_INDEX.YELLOW else ""
        spans.append(
            f'<span style="font-family:\'{font}\',serif;font-size:{sz};'
            f'font-weight:{weight};font-style:{fstyle};{bg}">{txt}</span>'
        )

    inner = "".join(spans) if spans else "&nbsp;"
    is_bullet = p.style and p.style.name == "List Bullet"
    align = _align_css(p.alignment)
    sb = f"{p.paragraph_format.space_before.pt}pt" if p.paragraph_format.space_before else "0pt"
    sa = f"{p.paragraph_format.space_after.pt}pt" if p.paragraph_format.space_after else "6pt"
    lh = p.paragraph_format.line_spacing if isinstance(p.paragraph_format.line_spacing, (int, float)) else 1.5

    if is_bullet:
        html_p = (
            f'<div style="display:flex;gap:8pt;margin:{sb} 0 {sa} 18pt;'
            f'text-align:{align};line-height:{lh};">'
            f'<span>&bull;</span><div>{inner}</div></div>'
        )
    else:
        html_p = (
            f'<p style="text-align:{align};margin:{sb} 0 {sa} 0;line-height:{lh};">'
            f'{inner}</p>'
        )

    if has_br or has_sect_br:
        html_p += '<div style="page-break-after:always;"></div>'
    return html_p


def _render_table(tbl) -> str:
    rows_html: list[str] = []
    for r_idx, row in enumerate(tbl.rows):
        cells_html: list[str] = []
        tag = "th" if r_idx == 0 else "td"
        for cell in row.cells:
            cell_parts: list[str] = []
            for p in cell.paragraphs:
                runs_html = []
                for r in p.runs:
                    txt = html.escape(r.text)
                    bg = "background:#fef08a;" if r.font.highlight_color == WD_COLOR_INDEX.YELLOW else ""
                    w = "bold" if (r.bold or r_idx == 0) else "normal"
                    runs_html.append(
                        f'<span style="font-family:\'Times New Roman\',serif;font-size:11pt;'
                        f'font-weight:{w};{bg}">{txt}</span>'
                    )
                cell_parts.append("".join(runs_html))
            cells_html.append(
                f'<{tag} style="border:1px solid #334155;padding:4pt 6pt;text-align:left;vertical-align:top;">'
                + "<br/>".join(cell_parts)
                + f"</{tag}>"
            )
        rows_html.append("<tr>" + "".join(cells_html) + "</tr>")
    return (
        '<table style="width:100%;border-collapse:collapse;margin:6pt auto 12pt auto;">'
        + "".join(rows_html)
        + "</table>"
    )


def main() -> None:
    doc = Document(str(DOCX_PATH))
    body_blocks: list[str] = []

    p_map = {p._p: p for p in doc.paragraphs}
    t_map = {t._tbl: t for t in doc.tables}
    for child in doc.element.body:
        if child in p_map:
            body_blocks.append(_render_paragraph(p_map[child]))
        elif child in t_map:
            body_blocks.append(_render_table(t_map[child]))

    full_html = f"""<!DOCTYPE html>
<html>
<head>
<meta charset="utf-8" />
<title>ClarifySQL Major Project Report</title>
<style>
  @page {{
    size: A4;
    margin: 1in 1in 1in 1.5in;
  }}
  body {{
    font-family: "Times New Roman", Times, serif;
    font-size: 12pt;
    color: #000000;
    margin: 0;
  }}
</style>
</head>
<body>
{''.join(body_blocks)}
</body>
</html>
"""
    HTML_PATH.write_text(full_html, encoding="utf-8")

    profile_dir = ROOT / "report" / ".chrome_pdf_profile"
    profile_dir.mkdir(parents=True, exist_ok=True)
    cmd = [
        str(CHROME_EXE),
        "--headless",
        "--disable-gpu",
        f"--user-data-dir={profile_dir}",
        "--no-first-run",
        "--no-default-browser-check",
        "--no-pdf-header-footer",
        f"--print-to-pdf={PDF_PATH}",
        HTML_PATH.as_uri(),
    ]
    res = subprocess.run(cmd, capture_output=True, text=True, timeout=35)
    if res.returncode != 0 or not PDF_PATH.exists():
        raise RuntimeError(f"PDF export failed rc={res.returncode}: {res.stderr}")
    print(f"Exported PDF: {PDF_PATH} ({PDF_PATH.stat().st_size} bytes)")


if __name__ == "__main__":
    main()
