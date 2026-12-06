"""Append Chapter 2 (Literature Review / Analysis) directly to ClarifySQL_Major_Project_Report.docx."""

from __future__ import annotations

from pathlib import Path

from docx import Document

from docx_helpers import (
    add_body,
    add_bullet,
    add_chapter_title,
    add_h2,
    add_h3,
    add_styled_table,
    add_table_caption,
)

ROOT = Path(__file__).resolve().parent.parent
DOCX_PATH = ROOT / "report" / "ClarifySQL_Major_Project_Report.docx"


def append_chapter_2(doc: Document) -> None:
    doc.add_page_break()
    add_chapter_title(doc, "CHAPTER 2: LITERATURE REVIEW / ANALYSIS")

    add_h2(doc, "2.1 Related Work")
    add_body(
        doc,
        "Research in natural-language-to-SQL (Text-to-SQL) has progressed from rule-based "
        "templates to neural semantic parsers and Large Language Model (LLM) prompting pipelines. "
        "While modern LLMs generate syntactically valid SQL reliably on clear queries, published "
        "studies highlight that underspecified or ambiguous user questions remain a major source "
        "of silent execution errors. ClarifySQL draws conceptual inspiration from five lines of "
        "research noted in the project reference log (exact bibliographic metadata is marked for "
        "verification in the References section):"
    )
    add_bullet(
        doc,
        "Studies interactive ambiguity detection and clarification for natural-language-to-SQL "
        "parsing, demonstrating that surfacing targeted clarification questions reduces silent "
        "misinterpretation compared with single-shot translation.",
        bold_prefix="AmbiSQL [VERIFY CITATION]: ",
    )
    add_bullet(
        doc,
        "Introduces a two-stage paradigm that first resolves user intent on ambiguous phrases "
        "before generating the final executable SQL query, separating disambiguation from query "
        "synthesis.",
        bold_prefix="Disambiguate-then-Parse [VERIFY CITATION]: ",
    )
    add_bullet(
        doc,
        "Examines user-facing clarification dialogue and option presentation so non-technical "
        "users can select among competing database interpretations.",
        bold_prefix="PleaSQLarify [VERIFY CITATION]: ",
    )
    add_bullet(
        doc,
        "Focuses on benchmarking ambiguous Text-to-SQL queries where multiple valid SQL "
        "interpretations exist for a single natural-language question.",
        bold_prefix="AmbiQT [VERIFY CITATION]: ",
    )
    add_bullet(
        doc,
        "Investigates conversational Text-to-SQL settings where the system engages in "
        "interactive clarification when user questions are ambiguous or unanswerable against "
        "the schema.",
        bold_prefix="CoSQL [VERIFY CITATION]: ",
    )
    add_body(
        doc,
        "Across these approaches, ambiguity detection is frequently framed in text or schema space "
        "alone. ClarifySQL builds upon the two-stage disambiguate-then-parse concept by adding an "
        "objective execution-comparison step (Feature A), grounding every clarification choice in "
        "live bounded query previews (Feature B), and incorporating an Indian e-commerce context "
        "layer (Feature C) alongside strict AST and read-only database safety."
    )

    add_h2(doc, "2.2 Comparative Study")
    add_body(
        doc,
        "Table 2.1 compares ClarifySQL against its own single-shot baseline (implemented in "
        "app/baseline/text_to_sql.py) and the conceptual approaches from related literature. "
        "Because external papers are compared at a conceptual level from project reference notes, "
        "unverified implementation cells are marked [VERIFY]."
    )

    add_table_caption(
        doc,
        "Table 2.1: Comparative Study of Ambiguity-Aware Text-to-SQL Approaches",
    )
    add_styled_table(
        doc,
        headers=[
            "System / Approach",
            "Ambiguity Detection",
            "Outcome-Grounded Previews",
            "Indian FY / Hinglish Layer",
            "AST + Read-Only SQL Safety",
        ],
        rows=[
            [
                "Single-Shot Baseline (ClarifySQL app/baseline)",
                "None (guesses 1 SQL)",
                "No",
                "No",
                "Yes (sqlglot + mode=ro)",
            ],
            [
                "AmbiSQL [VERIFY CITATION]",
                "Interactive ambiguity detection [VERIFY]",
                "[VERIFY]",
                "No [VERIFY]",
                "[VERIFY]",
            ],
            [
                "Disambiguate-then-Parse [VERIFY CITATION]",
                "Two-stage intent resolution [VERIFY]",
                "[VERIFY]",
                "No [VERIFY]",
                "[VERIFY]",
            ],
            [
                "PleaSQLarify [VERIFY CITATION]",
                "Clarification dialogue options [VERIFY]",
                "[VERIFY]",
                "No [VERIFY]",
                "[VERIFY]",
            ],
            [
                "AmbiQT [VERIFY CITATION]",
                "Multi-interpretation benchmark [VERIFY]",
                "N/A (benchmark)",
                "No [VERIFY]",
                "N/A",
            ],
            [
                "CoSQL [VERIFY CITATION]",
                "Conversational clarification [VERIFY]",
                "[VERIFY]",
                "No [VERIFY]",
                "[VERIFY]",
            ],
            [
                "ClarifySQL (Proposed)",
                "Execution result signature + LLM judgment",
                "Yes (live DB rows & INR summary)",
                "Yes (Apr–Mar FY, Hinglish, INR L/Cr)",
                "Yes (sqlglot AST + mode=ro + tags)",
            ],
        ],
    )

    add_h2(doc, "2.3 Feasibility Study")
    add_body(
        doc,
        "Before full implementation, the proposed system was evaluated across technical, "
        "economic, and operational dimensions to verify that it can be built, tested, and "
        "demonstrated reliably within a final-year B.Tech environment."
    )

    add_h3(doc, "2.3.1 Technical Feasibility")
    add_body(
        doc,
        "ClarifySQL is technically feasible because it relies on mature, well-supported Python 3.12 "
        "libraries: FastAPI and Uvicorn for REST services, Pydantic v2 for strict JSON schema "
        "validation, SQLAlchemy for portable database inspection, sqlglot for Abstract Syntax Tree "
        "(AST) SQL verification, SQLite for zero-configuration local storage, and Streamlit with "
        "Plotly for interactive visualization. Provider independence is achieved through a common "
        "LLMClient protocol supporting Gemini, OpenAI, and Ollama over HTTP with tenacity retries, "
        "while FakeLLMClient enables deterministic offline testing of all 72 unit and integration "
        "tests without requiring continuous network access."
    )

    add_h3(doc, "2.3.2 Economic Feasibility")
    add_body(
        doc,
        "The project is economically feasible for an academic setting because all core software "
        "components—Python, FastAPI, Streamlit, SQLite, SQLAlchemy, sqlglot, Plotly, Pandas, "
        "pytest, and Docker—are open-source and incur zero licensing cost. Development and testing "
        "run on a standard student laptop (Windows 11, 16 GB RAM, NVIDIA MX450 with 2 GB VRAM). "
        "For live inference, the wrapper supports free-tier cloud LLM APIs (such as the Gemini "
        "free tier) as well as local Ollama models. Because external free-tier rate limits and "
        "quotas can change over time, they must be re-checked prior to live benchmarking; "
        "Offline Demo Mode ensures zero-cost demonstrations during evaluation."
    )

    add_h3(doc, "2.3.3 Operational Feasibility")
    add_body(
        doc,
        "From an operational standpoint, ClarifySQL is designed for non-technical business users "
        "who do not know SQL. Instead of requiring users to read generated SQL syntax to verify "
        "correctness, the Streamlit UI displays plain-English interpretation labels, real sample "
        "rows, INR lakh/crore summaries, and automatic Plotly charts. Users can switch between "
        "ClarifySQL and Baseline modes, test queries in English or Hinglish, and submit thumbs-up "
        "or thumbs-down feedback that persists in an isolated SQLite database without risking "
        "modification of the analytics database."
    )


def main() -> None:
    if not DOCX_PATH.exists():
        raise FileNotFoundError(f"Base report not found: {DOCX_PATH}")
    doc = Document(str(DOCX_PATH))
    append_chapter_2(doc)
    doc.save(str(DOCX_PATH))
    print(f"Updated {DOCX_PATH} ({DOCX_PATH.stat().st_size} bytes)")
    print("Paragraphs:", len(doc.paragraphs), "Tables:", len(doc.tables))


if __name__ == "__main__":
    main()
