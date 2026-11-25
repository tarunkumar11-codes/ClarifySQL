"""Result normalization and comparison for execution-based ambiguity detection.

Two candidate SQL queries can have different syntax or column aliases while
returning identical data. This module normalizes cell values and groups
candidate executions by canonical result signature.
"""

from __future__ import annotations

import hashlib
import json
from typing import Any

import sqlglot
from sqlglot import exp
from sqlglot.errors import SqlglotError

from app.engine.models import CandidateExecution
from app.safety.executor import ExecutionResult


def _normalize_cell(value: Any) -> Any:
    """Normalize a single DB value so equivalent ints/floats/strings match."""
    if value is None:
        return None
    if isinstance(value, bool):
        return value
    if isinstance(value, (int, float)):
        # Round floats to 2 decimals to ignore tiny floating-point noise.
        rounded = round(float(value), 2)
        return int(rounded) if rounded.is_integer() else rounded
    if isinstance(value, str):
        return value.strip()
    return str(value)


def _has_order_by(sql: str, dialect: str = "sqlite") -> bool:
    """Return True if the outermost query or AST specifies an ORDER BY clause."""
    try:
        ast = sqlglot.parse_one(sql, read=dialect)
    except SqlglotError:
        return False
    return ast.find(exp.Order) is not None


def compute_result_signature(
    execution: ExecutionResult,
    *,
    sql: str = "",
    dialect: str = "sqlite",
) -> str:
    """Compute a stable SHA-256 fingerprint of an execution's data payload.

    Ignores cosmetic column alias names by hashing ordered row-value tuples.
    If the SQL has no ``ORDER BY``, rows are sorted canonically so identical
    grouped results in different scan orders collapse into one signature.
    """
    normalized_rows = [
        [_normalize_cell(val) for val in row.values()] for row in execution.rows
    ]
    if not _has_order_by(sql or execution.sql, dialect=dialect):
        normalized_rows.sort(key=lambda r: json.dumps(r, sort_keys=True))

    payload = {
        "row_count": execution.row_count,
        "truncated": execution.truncated,
        "rows": normalized_rows,
    }
    encoded = json.dumps(payload, separators=(",", ":"), ensure_ascii=True).encode(
        "utf-8"
    )
    return hashlib.sha256(encoded).hexdigest()


def group_distinct_results(
    candidates: list[CandidateExecution],
) -> list[list[CandidateExecution]]:
    """Group candidate executions by identical ``result_signature``.

    Preserves first-seen order across groups so deterministic primary variants
    appear first in clarification options.
    """
    groups: dict[str, list[CandidateExecution]] = {}
    for cand in candidates:
        groups.setdefault(cand.result_signature, []).append(cand)
    return list(groups.values())
