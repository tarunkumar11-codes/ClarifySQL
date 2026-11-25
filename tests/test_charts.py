"""Tests for automatic Plotly chart generation."""

from __future__ import annotations

from app.safety.executor import ExecutionResult
from app.viz import build_chart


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
