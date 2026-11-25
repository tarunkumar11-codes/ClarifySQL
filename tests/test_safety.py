"""Tests for the sqlglot AST validator and read-only SafeExecutor."""

from __future__ import annotations

import sqlite3
from pathlib import Path

import pytest

from app.config import Settings
from app.db.seed import seed_database
from app.safety import (
    SafeExecutor,
    SQLExecutionError,
    SQLTimeoutError,
    SQLValidationError,
    validate_sql,
)
from app.safety.executor import _sqlite_ro_uri

ALLOWED = ("customers", "products", "orders", "order_items", "returns")


@pytest.mark.parametrize(
    "sql",
    [
        "SELECT customer_id, name FROM customers",
        "SELECT o.order_id, c.name FROM orders o JOIN customers c ON o.customer_id = c.customer_id;",
        "WITH vip AS (SELECT customer_id FROM customers WHERE segment = 'VIP') SELECT * FROM vip",
        "SELECT city FROM customers UNION SELECT shipping_city FROM orders",
        "SELECT name FROM customers WHERE name = 'A--B'",
    ],
)
def test_validate_sql_accepts_safe_queries_and_enforces_limit(sql: str) -> None:
    out = validate_sql(sql, allowed_tables=ALLOWED, max_rows=50)
    assert "LIMIT 50" in out


def test_validate_sql_preserves_smaller_limit_and_clamps_excessive_limit() -> None:
    kept = validate_sql(
        "SELECT order_id FROM orders LIMIT 5", allowed_tables=ALLOWED, max_rows=200
    )
    assert "LIMIT 5" in kept

    clamped = validate_sql(
        "SELECT order_id FROM orders LIMIT 9999", allowed_tables=ALLOWED, max_rows=200
    )
    assert "LIMIT 200" in clamped
    assert "9999" not in clamped

    with pytest.raises(SQLValidationError, match="positive integer"):
        validate_sql(
            "SELECT order_id FROM orders LIMIT 0", allowed_tables=ALLOWED, max_rows=200
        )


@pytest.mark.parametrize(
    "bad_sql",
    [
        "",
        "   ",
        "DROP TABLE orders",
        "DELETE FROM orders WHERE order_id = 1",
        "INSERT INTO customers (name) VALUES ('Evil')",
        "UPDATE orders SET net_amount = 0",
        "ALTER TABLE orders ADD COLUMN hack TEXT",
        "CREATE TABLE evil (id INT)",
        "ATTACH DATABASE 'evil.db' AS evil",
        "PRAGMA table_info(orders)",
        "VACUUM",
        "SELECT * FROM orders; DROP TABLE orders",
        "SELECT * FROM orders; SELECT * FROM customers",
        "SELECT * FROM orders;;",
        "SELECT * FROM orders -- drop table",
        "SELECT/*bypass*/ * FROM orders",
        "SELECT * FROM sqlite_master",
        "SELECT * FROM sqlite_schema",
        "SELECT * FROM secret_users",
        "SELECT * FROM main.orders",
        "SELECT load_extension('evil.dll')",
        "SELECT * FROM pragma_table_info('orders')",
    ],
)
def test_validate_sql_rejects_destructive_and_injection_sql(bad_sql: str) -> None:
    with pytest.raises(SQLValidationError):
        validate_sql(bad_sql, allowed_tables=ALLOWED, max_rows=200)


def test_safe_executor_reads_db_and_enforces_row_cap(tmp_path: Path) -> None:
    db_path = tmp_path / "shop.db"
    seed_database(db_path)

    cfg = Settings(
        _env_file=None,
        db_url=f"sqlite:///{db_path.as_posix()}",
        max_rows=5,
        query_timeout_s=5,
    )
    executor = SafeExecutor.from_settings(cfg, allowed_tables=ALLOWED)
    res = executor.execute("SELECT order_id, net_amount FROM orders ORDER BY order_id")

    assert res.row_count == 5
    assert res.columns == ["order_id", "net_amount"]
    assert "LIMIT 5" in res.sql


def test_sqlite_connection_is_physically_read_only(tmp_path: Path) -> None:
    db_path = tmp_path / "shop.db"
    seed_database(db_path)

    ro_uri = _sqlite_ro_uri(f"sqlite:///{db_path.as_posix()}")
    conn = sqlite3.connect(ro_uri, uri=True)
    try:
        with pytest.raises(sqlite3.OperationalError, match="readonly"):
            conn.execute("DELETE FROM orders WHERE order_id = 1")
    finally:
        conn.close()


def test_safe_executor_timeout_interrupts_runaway_query(tmp_path: Path) -> None:
    db_path = tmp_path / "shop.db"
    seed_database(db_path)

    executor = SafeExecutor(
        f"sqlite:///{db_path.as_posix()}",
        allowed_tables=ALLOWED,
        max_rows=200,
        query_timeout_s=1,
    )
    heavy_sql = (
        "WITH RECURSIVE cnt(x) AS ("
        "SELECT 1 UNION ALL SELECT x + 1 FROM cnt WHERE x < 50000000"
        ") SELECT COUNT(*) AS total FROM cnt"
    )
    with pytest.raises(SQLTimeoutError, match="timeout"):
        executor.execute(heavy_sql)


def test_safe_executor_missing_db_raises_execution_error(tmp_path: Path) -> None:
    missing = tmp_path / "does_not_exist.db"
    executor = SafeExecutor(
        f"sqlite:///{missing.as_posix()}",
        allowed_tables=ALLOWED,
    )
    with pytest.raises(SQLExecutionError, match="not found"):
        executor.execute("SELECT 1")
