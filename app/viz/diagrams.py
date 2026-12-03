"""Safe Mermaid diagram generation, syntax validation, and sanitization."""

from __future__ import annotations

import re
from typing import Literal

from pydantic import BaseModel, Field

from app.db.schema_reader import DatabaseSchema

DiagramType = Literal["flowchart", "sequence", "er", "architecture"]

_ALLOWED_HEADERS = (
    "flowchart ",
    "graph ",
    "sequencediagram",
    "erdiagram",
    "classdiagram",
    "statediagram-v2",
    "statediagram",
)

_FORBIDDEN_PATTERNS: tuple[re.Pattern[str], ...] = (
    re.compile(r"<\s*/?\s*(script|iframe|object|embed|svg|img|style)\b", re.IGNORECASE),
    re.compile(r"\bjavascript\s*:", re.IGNORECASE),
    re.compile(r"\bon(?:click|load|error|mouseover|focus)\s*=", re.IGNORECASE),
    re.compile(r"\bclick\s+\S+\s+(?:call|href)\b", re.IGNORECASE),
    re.compile(r"%%\{.*\}%%", re.DOTALL),
)


class DiagramSpec(BaseModel):
    """Validated, sanitized Mermaid diagram specification."""

    diagram_type: DiagramType
    title: str
    mermaid_source: str
    alt: str = Field(default="ClarifySQL system diagram")


def validate_and_sanitize_mermaid(source: str) -> str:
    """Validate basic Mermaid syntax and strip/reject unsafe directives.

    Raises:
        ValueError: If the diagram is empty, unsafe, or syntactically invalid.
    """
    if not isinstance(source, str) or not source.strip():
        raise ValueError("Mermaid diagram source is empty.")

    cleaned = source.replace("\r\n", "\n").strip()
    if len(cleaned) > 12_000:
        raise ValueError("Mermaid diagram exceeds maximum allowed length.")

    for pattern in _FORBIDDEN_PATTERNS:
        if pattern.search(cleaned):
            raise ValueError("Mermaid diagram contains disallowed HTML, script, or callback syntax.")

    lines = [ln.strip() for ln in cleaned.splitlines() if ln.strip() and not ln.strip().startswith("%%")]
    if not lines:
        raise ValueError("Mermaid diagram has no statements.")

    first_lower = lines[0].lower()
    if not any(first_lower.startswith(hdr) for hdr in _ALLOWED_HEADERS):
        raise ValueError(f"Unsupported or invalid Mermaid header: {lines[0]!r}")

    # Check balanced delimiters across diagram source (ignoring Mermaid ER cardinality 'o{' / '|{' / '}o' / '}|').
    bracket_text = re.sub(r"[|}o]\{|\}[|{o]", "", cleaned)
    for opener, closer in (("(", ")"), ("[", "]"), ("{", "}")):
        if bracket_text.count(opener) != bracket_text.count(closer):
            raise ValueError(f"Unbalanced '{opener}{closer}' brackets in Mermaid diagram.")
    if cleaned.count('"') % 2 != 0:
        raise ValueError("Unbalanced double quotes in Mermaid diagram.")

    return cleaned


def build_er_diagram(schema: DatabaseSchema) -> DiagramSpec:
    """Build a Mermaid ER diagram directly from the inspected ``DatabaseSchema``."""
    lines: list[str] = ["erDiagram"]
    for table in schema.tables:
        for fk in table.foreign_keys:
            ref_tbl = fk.referred_table.upper()
            src_tbl = table.name.upper()
            fk_col = ", ".join(fk.constrained_columns)
            lines.append(f"    {ref_tbl} ||--o{{ {src_tbl} : \"via {fk_col}\"")

    for table in schema.tables:
        t_name = table.name.upper()
        lines.append(f"    {t_name} {{")
        for col in table.columns[:10]:
            dtype = re.sub(r"[^A-Za-z0-9_]", "", col.data_type.split("(")[0]) or "TEXT"
            key_tag = " PK" if col.primary_key else ""
            safe_col = re.sub(r"[^A-Za-z0-9_]", "_", col.name)
            lines.append(f"        {dtype} {safe_col}{key_tag}")
        lines.append("    }")

    src = validate_and_sanitize_mermaid("\n".join(lines))
    return DiagramSpec(
        diagram_type="er",
        title="Database Entity-Relationship (ER) Diagram",
        mermaid_source=src,
        alt=f"ER diagram of {', '.join(schema.table_names)} tables",
    )


def build_execution_sequence_diagram() -> DiagramSpec:
    """Build a Mermaid sequence diagram of ClarifySQL's safe clarification flow."""
    src = validate_and_sanitize_mermaid(
        """sequenceDiagram
    actor User
    participant UI as Streamlit / FastAPI
    participant Engine as ClarifyEngine
    participant LLM as LLMClient
    participant Safe as sqlglot + SafeExecutor
    participant DB as SQLite (mode=ro)

    User->>UI: Ask question (English or Hinglish)
    UI->>Engine: ask(question)
    Engine->>Engine: Hinglish + Glossary + FY Check
    loop 3 Candidate Variants (t=0.0, 0.3, 0.5)
        Engine->>LLM: generate_structured(CandidateSQLOutput)
        LLM-->>Engine: Candidate SQL + Interpretation
        Engine->>Safe: execute(sql)
        Safe->>DB: SELECT ... LIMIT N (read-only)
        DB-->>Safe: ExecutionResult
    end
    Engine->>Engine: SHA-256 Signature Comparison
    alt 2+ distinct results
        Engine-->>UI: Live Preview Cards
        User->>UI: Select Option
        UI->>Engine: resolve_clarification()
        Engine->>Safe: execute(final_sql)
    end
    Engine-->>UI: Table + Chart + Explanation"""
    )
    return DiagramSpec(
        diagram_type="sequence",
        title="ClarifySQL Execution & Clarification Sequence",
        mermaid_source=src,
        alt="Sequence diagram of ClarifySQL candidate execution and clarification",
    )


def build_safety_flowchart() -> DiagramSpec:
    """Build a Mermaid flowchart of ClarifySQL's SQL safety validation pipeline."""
    src = validate_and_sanitize_mermaid(
        """flowchart TD
    A["LLM Candidate SQL"] --> B["Token Check (No comments, 1 statement)"]
    B --> C["sqlglot AST Parse"]
    C --> D{"Root is SELECT / Set-Op?"}
    D -- No --> X["Reject: SQLValidationError"]
    D -- Yes --> E{"Any DML / DDL / PRAGMA?"}
    E -- Yes --> X
    E -- No --> F{"All tables in allow-list?"}
    F -- No --> X
    F -- Yes --> G["Enforce LIMIT <= max_rows"]
    G --> H["SQLite mode=ro + Timeout Handler"]
    H --> I["Verified Read-Only Result"]"""
    )
    return DiagramSpec(
        diagram_type="flowchart",
        title="SQL Safety Validation Workflow",
        mermaid_source=src,
        alt="Flowchart of sqlglot AST validation and read-only SQLite execution",
    )


def build_architecture_diagram() -> DiagramSpec:
    """Build a Mermaid system architecture diagram for ClarifySQL."""
    src = validate_and_sanitize_mermaid(
        """flowchart LR
    U["User Question"] --> IC["Indian Context Layer (Hinglish, Glossary, FY)"]
    IC --> ENG["ClarifyEngine (3 Candidate Variants)"]
    SCH["Schema Reader (SQLAlchemy)"] --> ENG
    ENG --> VAL["sqlglot AST Validator"]
    VAL --> RO["SafeExecutor (mode=ro)"]
    RO --> CMP["SHA-256 Result Comparator"]
    CMP -->|1 result| VIZ["Plotly Charts + INR Table"]
    CMP -->|2+ results| CLR["Preview Clarification Cards"]
    CLR -->|User choice| RW["Query Rewriter & Final SQL"]
    RW --> VIZ"""
    )
    return DiagramSpec(
        diagram_type="architecture",
        title="ClarifySQL System Architecture",
        mermaid_source=src,
        alt="System architecture diagram of ClarifySQL layers",
    )


def select_diagram_for_question(
    question: str,
    *,
    schema: DatabaseSchema | None = None,
) -> DiagramSpec | None:
    """Return a relevant Mermaid diagram only when the question asks for one."""
    q = question.lower()
    wants_diagram = any(
        kw in q
        for kw in (
            "diagram",
            "flowchart",
            "sequence",
            "er diagram",
            "erd",
            "entity relationship",
            "architecture",
            "workflow",
            "pipeline",
            "schema relationship",
            "how does clarifysql work",
        )
    )
    if not wants_diagram:
        return None

    if any(kw in q for kw in ("er ", "er diagram", "erd", "entity", "schema relationship", "tables relation")) and schema is not None:
        return build_er_diagram(schema)
    if any(kw in q for kw in ("sequence", "step by step", "interaction")):
        return build_execution_sequence_diagram()
    if any(kw in q for kw in ("safety", "security", "validation", "sqlglot", "flowchart", "flow chart")):
        return build_safety_flowchart()
    return build_architecture_diagram()
