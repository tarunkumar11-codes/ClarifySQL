"""Read-only SQL executor with row cap and execution timeout.

Pairs AST validation (``validate_sql``) with an engine-level read-only
connection (SQLite ``mode=ro`` URI or PostgreSQL ``READ ONLY`` transaction) so
both defense layers are always active.
"""

from __future__ import annotations

import sqlite3
import time
from collections.abc import Collection
from pathlib import Path
from typing import Any

from pydantic import BaseModel, Field
from sqlalchemy import create_engine, text

from app.config import Settings
from app.safety.validator import validate_sql


class SQLExecutionError(RuntimeError):
    """Raised when validated SQL fails during database execution."""


class SQLTimeoutError(SQLExecutionError):
    """Raised when a query exceeds ``query_timeout_s``."""


class ExecutionResult(BaseModel):
    """Structured result returned by ``SafeExecutor.execute``."""

    sql: str
    columns: list[str] = Field(default_factory=list)
    rows: list[dict[str, Any]] = Field(default_factory=list)
    row_count: int = 0
    truncated: bool = False
    elapsed_ms: float = 0.0


def _sqlite_ro_uri(db_url: str) -> str:
    """Convert a ``sqlite:///...`` URL into a verified ``file:...?mode=ro`` URI."""
    prefix = "sqlite:///"
    if not db_url.startswith(prefix):
        raise SQLExecutionError(f"Unsupported SQLite URL format: {db_url}")
    raw_path = db_url[len(prefix) :].split("?", 1)[0]
    if raw_path == ":memory:" or not raw_path:
        raise SQLExecutionError(
            "In-memory SQLite URLs are not supported with mode=ro enforcement."
        )
    db_path = Path(raw_path).resolve()
    if not db_path.exists():
        raise SQLExecutionError(f"SQLite database file not found: {db_path}")
    return f"{db_path.as_uri()}?mode=ro"


class SafeExecutor:
    """Validates SQL and executes it over a read-only database connection."""

    def __init__(
        self,
        db_url: str,
        *,
        allowed_tables: Collection[str],
        max_rows: int = 200,
        query_timeout_s: int = 10,
    ) -> None:
        self.db_url = db_url
        self.allowed_tables = tuple(allowed_tables)
        self.max_rows = max_rows
        self.query_timeout_s = query_timeout_s
        self._dialect = "postgres" if db_url.startswith("postgresql") else "sqlite"

    @classmethod
    def from_settings(
        cls,
        settings: Settings,
        *,
        allowed_tables: Collection[str],
    ) -> SafeExecutor:
        """Build a ``SafeExecutor`` from validated ``Settings``."""
        return cls(
            settings.db_url,
            allowed_tables=allowed_tables,
            max_rows=settings.max_rows,
            query_timeout_s=settings.query_timeout_s,
        )

    def _execute_sqlite_ro(self, validated_sql: str) -> ExecutionResult:
        ro_uri = _sqlite_ro_uri(self.db_url)
        start = time.monotonic()
        deadline = start + float(self.query_timeout_s)

        def _check_deadline() -> int:
            return 1 if time.monotonic() > deadline else 0

        conn = sqlite3.connect(ro_uri, uri=True, check_same_thread=False)
        try:
            conn.set_progress_handler(_check_deadline, 10_000)
            cursor = conn.execute(validated_sql)
            columns = [desc[0] for desc in (cursor.description or [])]
            fetched = cursor.fetchmany(self.max_rows + 1)
            truncated = len(fetched) > self.max_rows
            limited = fetched[: self.max_rows]
            rows = [dict(zip(columns, row)) for row in limited]
            elapsed_ms = round((time.monotonic() - start) * 1000.0, 2)
            return ExecutionResult(
                sql=validated_sql,
                columns=columns,
                rows=rows,
                row_count=len(rows),
                truncated=truncated,
                elapsed_ms=elapsed_ms,
            )
        except sqlite3.OperationalError as exc:
            if "interrupted" in str(exc).lower():
                raise SQLTimeoutError(
                    f"Query exceeded timeout of {self.query_timeout_s}s."
                ) from exc
            raise SQLExecutionError(f"SQLite execution error: {exc}") from exc
        except sqlite3.Error as exc:
            raise SQLExecutionError(f"SQLite execution error: {exc}") from exc
        finally:
            conn.set_progress_handler(None, 0)
            conn.close()

    def _execute_postgresql_ro(self, validated_sql: str) -> ExecutionResult:
        start = time.monotonic()
        engine = create_engine(self.db_url)
        try:
            with engine.connect() as conn:
                conn.execute(text("SET TRANSACTION READ ONLY"))
                conn.execute(
                    text("SET LOCAL statement_timeout = :ms"),
                    {"ms": int(self.query_timeout_s * 1000)},
                )
                result = conn.execute(text(validated_sql))
                columns = list(result.keys())
                fetched = result.fetchmany(self.max_rows + 1)
                truncated = len(fetched) > self.max_rows
                limited = fetched[: self.max_rows]
                rows = [dict(zip(columns, row)) for row in limited]
                elapsed_ms = round((time.monotonic() - start) * 1000.0, 2)
                return ExecutionResult(
                    sql=validated_sql,
                    columns=columns,
                    rows=rows,
                    row_count=len(rows),
                    truncated=truncated,
                    elapsed_ms=elapsed_ms,
                )
        except Exception as exc:
            raise SQLExecutionError(f"PostgreSQL execution error: {exc}") from exc
        finally:
            engine.dispose()

    def execute(self, sql: str) -> ExecutionResult:
        """Validate ``sql`` and execute it safely on a read-only connection."""
        validated_sql = validate_sql(
            sql,
            allowed_tables=self.allowed_tables,
            max_rows=self.max_rows,
            dialect=self._dialect,
        )
        if self._dialect == "postgres":
            return self._execute_postgresql_ro(validated_sql)
        return self._execute_sqlite_ro(validated_sql)
