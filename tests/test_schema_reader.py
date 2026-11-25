"""Tests for the synthetic DB seeder and SQLAlchemy schema reader."""

from __future__ import annotations

import sqlite3
from pathlib import Path

from app.db.schema_reader import read_schema
from app.db.seed import seed_database


def test_seed_database_populates_tables_and_ambiguities(tmp_path: Path) -> None:
    db_path = tmp_path / "shop.db"
    counts = seed_database(db_path)

    assert counts == {
        "customers": 24,
        "products": 18,
        "orders": 90,
        "order_items": counts["order_items"],
        "returns": counts["returns"],
    }
    assert counts["order_items"] >= 90
    assert counts["returns"] >= 1

    conn = sqlite3.connect(db_path)
    try:
        # Verify dates span two Indian fiscal years (FY 2024-25 and FY 2025-26).
        fy25_count = conn.execute(
            "SELECT COUNT(*) FROM orders WHERE order_date BETWEEN '2024-04-01' AND '2025-03-31'"
        ).fetchone()[0]
        fy26_count = conn.execute(
            "SELECT COUNT(*) FROM orders WHERE order_date BETWEEN '2025-04-01' AND '2026-03-31'"
        ).fetchone()[0]
        assert fy25_count > 0
        assert fy26_count > 0

        # Verify late-March orders delivered in April cross the FY boundary.
        cross_fy = conn.execute(
            """
            SELECT COUNT(*) FROM orders
            WHERE order_date BETWEEN '2025-03-28' AND '2025-03-31'
              AND delivery_date >= '2025-04-01'
            """
        ).fetchone()[0]
        assert cross_fy >= 1

        # Verify shipping_city sometimes differs from customer's home city.
        diff_city = conn.execute(
            """
            SELECT COUNT(*) FROM orders o
            JOIN customers c ON o.customer_id = c.customer_id
            WHERE o.shipping_city != c.city
            """
        ).fetchone()[0]
        assert diff_city >= 1
    finally:
        conn.close()


def test_read_schema_extracts_keys_columns_and_samples(tmp_path: Path) -> None:
    db_path = tmp_path / "shop.db"
    seed_database(db_path)

    schema = read_schema(f"sqlite:///{db_path.as_posix()}", sample_limit=3)
    assert schema.dialect == "sqlite"
    assert schema.table_names == [
        "customers",
        "order_items",
        "orders",
        "products",
        "returns",
    ]

    orders_table = next(t for t in schema.tables if t.name == "orders")
    col_map = {c.name: c for c in orders_table.columns}
    assert col_map["order_id"].primary_key is True
    assert "gross_amount" in col_map
    assert "net_amount" in col_map
    assert "order_date" in col_map
    assert "delivery_date" in col_map
    assert 1 <= len(col_map["status"].sample_values) <= 3

    assert len(orders_table.foreign_keys) == 1
    assert orders_table.foreign_keys[0].referred_table == "customers"
    assert orders_table.foreign_keys[0].constrained_columns == ["customer_id"]

    prompt_text = schema.to_prompt_text()
    assert "<untrusted_db_samples>" in prompt_text
    assert "</untrusted_db_samples>" in prompt_text
    assert "TABLE orders:" in prompt_text


def test_read_schema_respects_include_tables_and_zero_samples(tmp_path: Path) -> None:
    db_path = tmp_path / "shop.db"
    seed_database(db_path)

    schema = read_schema(
        f"sqlite:///{db_path.as_posix()}",
        sample_limit=0,
        include_tables=["customers", "orders"],
    )
    assert schema.table_names == ["customers", "orders"]
    for table in schema.tables:
        for col in table.columns:
            assert col.sample_values == []
