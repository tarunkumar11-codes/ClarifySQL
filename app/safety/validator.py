"""AST-based SQL safety validator using sqlglot.

Every LLM-generated SQL query must pass ``validate_sql`` before execution:
- Exactly one statement (no stacked queries or trailing garbage)
- Read-only SELECT / set-operation queries only (no DML/DDL/PRAGMA/ATTACH)
- No SQL comments (-- or /* */) outside string literals
- Allow-listed table names only (CTE aliases allowed, system/external tables blocked)
- Enforced LIMIT <= ``max_rows``
"""

from __future__ import annotations

from collections.abc import Collection

import sqlglot
from sqlglot import exp
from sqlglot.errors import SqlglotError
from sqlglot.tokens import TokenType

_ALLOWED_ROOT_TYPES = (exp.Select, exp.Union, exp.Intersect, exp.Except)

_FORBIDDEN_NODE_TYPES = (
    exp.Insert,
    exp.Update,
    exp.Delete,
    exp.Drop,
    exp.Alter,
    exp.Create,
    exp.Attach,
    exp.Pragma,
    exp.Command,
    exp.Merge,
    exp.Into,
)

_FORBIDDEN_FUNCTION_PREFIXES = ("pragma_",)
_FORBIDDEN_FUNCTIONS = frozenset(
    {
        "load_extension",
        "fts3_tokenizer",
        "sqlite_compileoption_get",
        "sqlite_compileoption_used",
    }
)


class SQLValidationError(ValueError):
    """Raised when a SQL query violates any safety validation rule."""


def _check_tokens(sql: str, dialect: str) -> None:
    """Reject comments and multiple/stray semicolons via sqlglot tokenization."""
    try:
        tokens = sqlglot.tokenize(sql, read=dialect)
    except SqlglotError as exc:
        raise SQLValidationError(f"SQL tokenization failed: {exc}") from exc

    if not tokens:
        raise SQLValidationError("SQL query is empty.")

    semicolon_indices: list[int] = []
    for idx, tok in enumerate(tokens):
        if tok.comments:
            raise SQLValidationError("SQL comments are not permitted.")
        if tok.token_type == TokenType.SEMICOLON:
            semicolon_indices.append(idx)

    if len(semicolon_indices) > 1:
        raise SQLValidationError("Multiple SQL statements are not permitted.")
    if semicolon_indices and semicolon_indices[0] != len(tokens) - 1:
        raise SQLValidationError(
            "Semicolons are only permitted at the end of a single statement."
        )


def _check_ast_safety(stmt: exp.Expr, allowed_tables: Collection[str]) -> None:
    """Verify root query type, absence of forbidden nodes, and table allow-list."""
    if not isinstance(stmt, _ALLOWED_ROOT_TYPES):
        raise SQLValidationError(
            f"Only SELECT queries are allowed (got {type(stmt).__name__})."
        )

    if stmt.args.get("into") is not None:
        raise SQLValidationError("SELECT INTO is not permitted.")

    for node in stmt.walk():
        if isinstance(node, _FORBIDDEN_NODE_TYPES):
            raise SQLValidationError(
                f"Forbidden SQL construct: {type(node).__name__}."
            )
        if isinstance(node, exp.Anonymous):
            fn_name = node.name.lower()
            if fn_name in _FORBIDDEN_FUNCTIONS or fn_name.startswith(
                _FORBIDDEN_FUNCTION_PREFIXES
            ):
                raise SQLValidationError(f"Forbidden SQL function: {node.name}.")

    cte_names = {
        cte.alias_or_name.lower()
        for cte in stmt.find_all(exp.CTE)
        if cte.alias_or_name
    }
    allowed = {name.lower() for name in allowed_tables}

    for table in stmt.find_all(exp.Table):
        if table.catalog or table.db:
            raise SQLValidationError(
                "Cross-database or schema-qualified table names are not permitted."
            )
        table_name = table.name.lower()
        if not table_name:
            raise SQLValidationError("Empty or dynamic table reference is not permitted.")
        if table_name not in allowed and table_name not in cte_names:
            raise SQLValidationError(
                f"Table '{table.name}' is not in the allow-list."
            )


def _enforce_limit(stmt: exp.Expr, max_rows: int) -> exp.Expr:
    """Ensure the outermost query has a positive integer LIMIT <= ``max_rows``."""
    limit_node = stmt.args.get("limit")
    if limit_node is None:
        return stmt.limit(max_rows)

    expr = limit_node.expression
    if isinstance(expr, exp.Literal) and not expr.is_string:
        try:
            requested = int(expr.this)
        except ValueError:
            return stmt.limit(max_rows)
        if requested <= 0:
            raise SQLValidationError("LIMIT must be a positive integer.")
        if requested > max_rows:
            return stmt.limit(max_rows)
        return stmt

    # Non-literal LIMIT expressions are clamped to max_rows for safety.
    return stmt.limit(max_rows)


def validate_sql(
    sql: str,
    *,
    allowed_tables: Collection[str],
    max_rows: int = 200,
    dialect: str = "sqlite",
) -> str:
    """Validate and normalize a single read-only SQL query.

    Args:
        sql: Candidate SQL string to validate.
        allowed_tables: Table names permitted in FROM / JOIN clauses.
        max_rows: Maximum row cap enforced via LIMIT.
        dialect: SQL dialect for sqlglot parsing/rendering.

    Returns:
        Normalized, safe SQL string with an enforced LIMIT.

    Raises:
        SQLValidationError: If any safety rule is violated.
    """
    if max_rows <= 0:
        raise ValueError("max_rows must be positive.")
    if not isinstance(sql, str) or not sql.strip():
        raise SQLValidationError("SQL query is empty.")

    _check_tokens(sql, dialect)

    try:
        parsed = sqlglot.parse(sql, read=dialect)
    except SqlglotError as exc:
        raise SQLValidationError(f"SQL syntax error: {exc}") from exc

    statements = [node for node in parsed if node is not None]
    if len(statements) != 1:
        raise SQLValidationError("Exactly one SQL statement is required.")

    stmt = statements[0]
    _check_ast_safety(stmt, allowed_tables)
    bounded_stmt = _enforce_limit(stmt, max_rows)
    return bounded_stmt.sql(dialect=dialect)
