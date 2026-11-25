"""Automatic Plotly chart builder for ClarifySQL query results."""

from __future__ import annotations

import re

import pandas as pd
import plotly.express as px
import plotly.graph_objects as go

from app.safety.executor import ExecutionResult

_DATE_COL_RE = re.compile(r"(date|month|year|quarter|fy|week|day)", re.IGNORECASE)
_ISO_DATE_RE = re.compile(r"^\d{4}-\d{2}(-\d{2})?$")


def _looks_temporal(col_name: str, series: pd.Series) -> bool:
    """Return True if a column appears to represent dates or time periods."""
    if _DATE_COL_RE.search(col_name):
        return True
    sample = series.dropna().astype(str).head(5).tolist()
    return bool(sample) and all(_ISO_DATE_RE.match(v) for v in sample)


def build_chart(execution: ExecutionResult) -> go.Figure | None:
    """Build an appropriate Plotly figure from an ``ExecutionResult``.

    Returns ``None`` when the result is empty, a single scalar row, or has no
    numeric column suitable for plotting.
    """
    if execution.row_count < 2 or not execution.columns or not execution.rows:
        return None

    df = pd.DataFrame(execution.rows)
    numeric_cols = [
        col for col in df.columns if pd.api.types.is_numeric_dtype(df[col])
    ]
    if not numeric_cols:
        return None

    non_numeric_cols = [col for col in df.columns if col not in numeric_cols]
    y_col = numeric_cols[0]

    if non_numeric_cols:
        x_col = non_numeric_cols[0]
        if _looks_temporal(x_col, df[x_col]):
            plot_df = df.sort_values(x_col)
            fig = px.line(
                plot_df,
                x=x_col,
                y=y_col,
                markers=True,
                title=f"{y_col} over {x_col}",
            )
            fig.update_layout(margin=dict(l=20, r=20, t=45, b=20))
            return fig

        plot_df = df.head(15)
        fig = px.bar(
            plot_df,
            x=x_col,
            y=y_col,
            title=f"{y_col} by {x_col}",
        )
        fig.update_layout(margin=dict(l=20, r=20, t=45, b=20))
        return fig

    if len(numeric_cols) >= 2:
        fig = px.scatter(
            df,
            x=numeric_cols[0],
            y=numeric_cols[1],
            title=f"{numeric_cols[1]} vs {numeric_cols[0]}",
        )
        fig.update_layout(margin=dict(l=20, r=20, t=45, b=20))
        return fig

    return None
