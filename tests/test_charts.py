"""Tests for dynamic Plotly chart selection, Mermaid diagrams, and visualization decisions."""

from __future__ import annotations

import pytest

from app.db.schema_reader import ColumnInfo, DatabaseSchema, ForeignKeyInfo, TableSchema
from app.safety.executor import ExecutionResult
from app.viz import (
    build_chart,
    build_chart_for_type,
    decide_visualization,
    select_charts,
    select_diagram_for_question,
    validate_and_sanitize_mermaid,
)


def test_build_chart_bar_for_categorical_results() -> None:
    res = ExecutionResult(
        sql="SELECT city, SUM(net_amount) AS sales FROM orders GROUP BY city",
        columns=["city", "sales"],
        rows=[
            {"city": "Mumbai", "sales": 45000.0},
            {"city": "Delhi", "sales": 32000.0},
            {"city": "Bengaluru", "sales": 51000.0},
        ],
        row_count=3,
    )
    fig = build_chart(res)
    assert fig is not None
    assert fig.data[0].type == "bar"


def test_build_chart_line_for_temporal_results() -> None:
    res = ExecutionResult(
        sql="SELECT month, SUM(net_amount) AS sales FROM orders GROUP BY month",
        columns=["month", "sales"],
        rows=[
            {"month": "2025-02", "sales": 21000.0},
            {"month": "2025-01", "sales": 18000.0},
        ],
        row_count=2,
    )
    fig = build_chart(res)
    assert fig is not None
    assert fig.data[0].type == "scatter"
    assert list(fig.data[0].x) == ["2025-01", "2025-02"]


def test_build_chart_returns_none_for_scalar_or_non_numeric() -> None:
    scalar = ExecutionResult(
        sql="SELECT COUNT(*) AS n FROM orders",
        columns=["n"],
        rows=[{"n": 90}],
        row_count=1,
    )
    assert build_chart(scalar) is None

    text_only = ExecutionResult(
        sql="SELECT name, city FROM customers",
        columns=["name", "city"],
        rows=[
            {"name": "Aarav", "city": "Mumbai"},
            {"name": "Priya", "city": "Delhi"},
        ],
        row_count=2,
    )
    assert build_chart(text_only) is None


@pytest.mark.parametrize(
    "chart_type",
    ["bar", "horizontal_bar", "line", "area", "pie", "donut", "scatter", "histogram"],
)
def test_build_chart_for_all_eight_types(chart_type: str) -> None:
    res = ExecutionResult(
        sql="SELECT category, SUM(net_amount) AS sales, COUNT(*) AS orders FROM orders GROUP BY category",
        columns=["category", "sales", "orders"],
        rows=[
            {"category": "Electronics", "sales": 120000.0, "orders": 30},
            {"category": "Fashion", "sales": 95000.0, "orders": 25},
            {"category": "Groceries", "sales": 45000.0, "orders": 20},
        ],
        row_count=3,
    )
    fig = build_chart_for_type(res, chart_type)  # type: ignore[arg-type]
    assert fig is not None
    assert len(fig.data) >= 1


def test_select_charts_multiple_metrics_and_question_hints() -> None:
    multi = ExecutionResult(
        sql="SELECT city, SUM(net_amount) AS net_sales, COUNT(*) AS order_count FROM orders GROUP BY city",
        columns=["city", "net_sales", "order_count"],
        rows=[
            {"city": "Mumbai", "net_sales": 150000.0, "order_count": 18},
            {"city": "Delhi", "net_sales": 110000.0, "order_count": 14},
            {"city": "Pune", "net_sales": 75000.0, "order_count": 9},
        ],
        row_count=3,
    )
    specs = select_charts(multi, question="Compare net sales and order count by city")
    assert len(specs) == 2

    pie_specs = select_charts(multi, question="Show pie chart of sales share by city")
    assert pie_specs[0].chart_type == "pie"

    donut_specs = select_charts(multi, question="Show donut chart of sales by city")
    assert donut_specs[0].chart_type == "donut"


def test_mermaid_generation_validation_and_sanitization() -> None:
    schema = DatabaseSchema(
        dialect="sqlite",
        tables=[
            TableSchema(
                name="customers",
                columns=[ColumnInfo(name="customer_id", data_type="INTEGER", primary_key=True)],
            ),
            TableSchema(
                name="orders",
                columns=[
                    ColumnInfo(name="order_id", data_type="INTEGER", primary_key=True),
                    ColumnInfo(name="customer_id", data_type="INTEGER"),
                ],
                foreign_keys=[
                    ForeignKeyInfo(
                        constrained_columns=["customer_id"],
                        referred_table="customers",
                        referred_columns=["customer_id"],
                    )
                ],
            ),
        ],
    )
    er = select_diagram_for_question("Show the database ER diagram", schema=schema)
    assert er is not None
    assert er.diagram_type == "er"
    assert "CUSTOMERS ||--o{ ORDERS" in er.mermaid_source

    seq = select_diagram_for_question("Show the sequence diagram of ClarifySQL")
    assert seq is not None and seq.diagram_type == "sequence"

    flow = select_diagram_for_question("Show SQL safety validation flowchart")
    assert flow is not None and flow.diagram_type == "flowchart"

    # Normal data query should NOT generate a diagram.
    assert select_diagram_for_question("What are total sales?") is None

    # Unsafe or invalid Mermaid syntax must be rejected.
    with pytest.raises(ValueError):
        validate_and_sanitize_mermaid("flowchart TD\nA[<script>alert(1)</script>] --> B")
    with pytest.raises(ValueError):
        validate_and_sanitize_mermaid("flowchart TD\nclick A call evilFn()")
    with pytest.raises(ValueError):
        validate_and_sanitize_mermaid("not_a_diagram\nA --> B")
    with pytest.raises(ValueError):
        validate_and_sanitize_mermaid("flowchart TD\nA[unclosed --> B")


def test_decide_visualization_modes() -> None:
    empty = ExecutionResult(sql="SELECT 1", columns=[], rows=[], row_count=0)
    assert decide_visualization("What is X?", empty).response_mode == "text_only"

    scalar = ExecutionResult(sql="SELECT COUNT(*) AS n FROM orders", columns=["n"], rows=[{"n": 90}], row_count=1)
    assert decide_visualization("How many orders?", scalar).response_mode == "text_table"

    diag_only = decide_visualization("Show architecture diagram", None)
    assert diag_only.response_mode == "text_diagram"
    assert diag_only.diagram is not None
