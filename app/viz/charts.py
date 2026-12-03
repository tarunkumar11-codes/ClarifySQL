"""Dynamic Plotly chart selection and visualization decision engine."""

from __future__ import annotations

import re
from typing import Any, Literal

import pandas as pd
import plotly.express as px
import plotly.graph_objects as go
from pydantic import BaseModel, Field

from app.indian.formatting import is_currency_column
from app.safety.executor import ExecutionResult
from app.viz.diagrams import DiagramSpec, select_diagram_for_question

ChartType = Literal[
    "bar",
    "horizontal_bar",
    "line",
    "area",
    "pie",
    "donut",
    "scatter",
    "histogram",
]

ResponseMode = Literal[
    "text_only",
    "text_table",
    "text_chart",
    "text_diagram",
    "text_table_chart",
    "text_table_diagram",
    "text_table_chart_diagram",
]

_DATE_COL_RE = re.compile(r"(date|month|year|quarter|fy|week|day)", re.IGNORECASE)
_ISO_DATE_RE = re.compile(r"^\d{4}-\d{2}(-\d{2})?$")


class ChartSpec(BaseModel):
    """Validated chart configuration derived strictly from executed SQL rows."""

    chart_type: ChartType
    title: str
    x_col: str | None = None
    y_col: str | None = None
    x_label: str = ""
    y_label: str = ""
    alt: str = ""
    figure_dict: dict[str, Any] = Field(default_factory=dict)


class VisualizationDecision(BaseModel):
    """Structured visualization plan attached to pipeline responses."""

    response_mode: ResponseMode = "text_only"
    charts: list[ChartSpec] = Field(default_factory=list)
    diagram: DiagramSpec | None = None
    metadata: dict[str, Any] = Field(default_factory=dict)


def _looks_temporal(col_name: str, series: pd.Series) -> bool:
    """Return True if a column appears to represent dates or time periods."""
    if _DATE_COL_RE.search(col_name):
        return True
    sample = series.dropna().astype(str).head(5).tolist()
    return bool(sample) and all(_ISO_DATE_RE.match(v) for v in sample)


def _pretty_label(col_name: str) -> str:
    return col_name.replace("_", " ").strip().title()


def _requested_chart_type(question: str) -> ChartType | None:
    q = question.lower()
    if "donut" in q or "doughnut" in q:
        return "donut"
    if "pie" in q or "proportion" in q or "share" in q:
        return "pie"
    if "horizontal" in q:
        return "horizontal_bar"
    if "histogram" in q or "distribution" in q:
        return "histogram"
    if "area" in q or "cumulative" in q:
        return "area"
    if "scatter" in q or "correlation" in q:
        return "scatter"
    if "line" in q or "trend" in q:
        return "line"
    if "bar" in q:
        return "bar"
    return None


def _build_figure(
    df: pd.DataFrame,
    *,
    chart_type: ChartType,
    x_col: str | None,
    y_col: str | None,
    title: str,
    x_label: str,
    y_label: str,
) -> go.Figure:
    """Build a styled, responsive Plotly figure for the chosen ``chart_type``."""
    if chart_type == "line" and x_col and y_col:
        plot_df = df.sort_values(x_col)
        fig = px.line(
            plot_df,
            x=x_col,
            y=y_col,
            markers=True,
            title=title,
            labels={x_col: x_label, y_col: y_label},
        )
    elif chart_type == "area" and x_col and y_col:
        plot_df = df.sort_values(x_col)
        fig = px.area(
            plot_df,
            x=x_col,
            y=y_col,
            markers=True,
            title=title,
            labels={x_col: x_label, y_col: y_label},
        )
    elif chart_type == "horizontal_bar" and x_col and y_col:
        plot_df = df.head(15).iloc[::-1]
        fig = px.bar(
            plot_df,
            x=y_col,
            y=x_col,
            orientation="h",
            title=title,
            labels={x_col: x_label, y_col: y_label},
        )
    elif chart_type in ("pie", "donut") and x_col and y_col:
        plot_df = df.head(10)
        fig = px.pie(
            plot_df,
            names=x_col,
            values=y_col,
            title=title,
            hole=0.45 if chart_type == "donut" else 0.0,
        )
    elif chart_type == "scatter" and x_col and y_col:
        fig = px.scatter(
            df,
            x=x_col,
            y=y_col,
            title=title,
            labels={x_col: x_label, y_col: y_label},
        )
    elif chart_type == "histogram" and y_col:
        fig = px.histogram(
            df,
            x=y_col,
            title=title,
            labels={y_col: y_label},
        )
    elif x_col and y_col:
        plot_df = df.head(15)
        fig = px.bar(
            plot_df,
            x=x_col,
            y=y_col,
            title=title,
            labels={x_col: x_label, y_col: y_label},
        )
    else:
        fig = px.histogram(df, x=df.columns[0], title=title)

    fig.update_layout(
        margin=dict(l=24, r=24, t=50, b=28),
        hovermode="closest",
        legend=dict(orientation="h", yanchor="bottom", y=1.02, xanchor="right", x=1),
    )
    if y_col and is_currency_column(y_col) and chart_type not in ("pie", "donut", "histogram", "horizontal_bar"):
        fig.update_yaxes(tickprefix="₹", separatethousands=True)
    elif y_col and is_currency_column(y_col) and chart_type == "horizontal_bar":
        fig.update_xaxes(tickprefix="₹", separatethousands=True)
    return fig


def build_chart_for_type(
    execution: ExecutionResult,
    chart_type: ChartType,
    *,
    y_col: str | None = None,
) -> go.Figure | None:
    """Render a specific supported chart type from an ``ExecutionResult``."""
    if execution.row_count < 2 or not execution.columns or not execution.rows:
        return None
    df = pd.DataFrame(execution.rows)
    numeric_cols = [c for c in df.columns if pd.api.types.is_numeric_dtype(df[c])]
    if not numeric_cols:
        return None
    non_numeric_cols = [c for c in df.columns if c not in numeric_cols]
    target_y = y_col if y_col in numeric_cols else numeric_cols[0]

    if chart_type == "histogram":
        x_col = None
    elif chart_type == "scatter" and len(numeric_cols) >= 2:
        x_col = numeric_cols[0]
        target_y = y_col if (y_col in numeric_cols and y_col != x_col) else numeric_cols[1]
    elif non_numeric_cols:
        x_col = non_numeric_cols[0]
    elif len(numeric_cols) >= 2:
        x_col = numeric_cols[0]
        target_y = numeric_cols[1]
    else:
        x_col = None
        chart_type = "histogram"

    x_lbl = _pretty_label(x_col) if x_col else ""
    y_lbl = _pretty_label(target_y)
    title = f"{y_lbl} Distribution" if chart_type == "histogram" else (
        f"{y_lbl} over {x_lbl}" if chart_type in ("line", "area") and x_lbl else (
            f"{y_lbl} vs {x_lbl}" if chart_type == "scatter" and x_lbl else f"{y_lbl} by {x_lbl}"
        )
    )
    return _build_figure(
        df,
        chart_type=chart_type,
        x_col=x_col,
        y_col=target_y,
        title=title,
        x_label=x_lbl,
        y_label=y_lbl,
    )


def build_chart(
    execution: ExecutionResult,
    *,
    question: str = "",
) -> go.Figure | None:
    """Build the primary Plotly figure from an ``ExecutionResult`` (backward-compatible)."""
    specs = select_charts(execution, question=question)
    if not specs:
        return None
    return go.Figure(specs[0].figure_dict)


def select_charts(
    execution: ExecutionResult,
    *,
    question: str = "",
) -> list[ChartSpec]:
    """Select one or more appropriate Plotly charts from ``execution`` and ``question``."""
    if execution.row_count < 2 or not execution.columns or not execution.rows:
        return []

    df = pd.DataFrame(execution.rows)
    numeric_cols = [c for c in df.columns if pd.api.types.is_numeric_dtype(df[c])]
    if not numeric_cols:
        return []

    non_numeric_cols = [c for c in df.columns if c not in numeric_cols]
    explicit_type = _requested_chart_type(question)
    specs: list[ChartSpec] = []

    if non_numeric_cols:
        x_col = non_numeric_cols[0]
        is_temp = _looks_temporal(x_col, df[x_col])
        q_lower = question.lower()

        # Choose chart type for each numeric metric (up to 2 charts for multi-metric tables).
        for y_col in numeric_cols[:2]:
            if explicit_type is not None:
                chosen: ChartType = explicit_type
            elif is_temp:
                chosen = "line"
            elif any(kw in q_lower for kw in ("top ", "rank", "highest", "lowest")) or df[x_col].astype(str).str.len().max() > 16:
                chosen = "horizontal_bar"
            else:
                chosen = "bar"

            # Avoid pie/donut when there are too many categories.
            if chosen in ("pie", "donut") and len(df) > 10:
                chosen = "horizontal_bar"

            fig = build_chart_for_type(execution, chosen, y_col=y_col)
            if fig is None:
                continue
            x_lbl = _pretty_label(x_col)
            y_lbl = _pretty_label(y_col)
            title = str(fig.layout.title.text or f"{y_lbl} by {x_lbl}")
            specs.append(
                ChartSpec(
                    chart_type=chosen,
                    title=title,
                    x_col=x_col,
                    y_col=y_col,
                    x_label=x_lbl,
                    y_label=y_lbl,
                    alt=f"{title} ({chosen.replace('_', ' ')} chart)",
                    figure_dict=fig.to_plotly_json(),
                )
            )
        return specs

    # All columns are numeric.
    if len(numeric_cols) >= 2:
        chosen_num: ChartType = explicit_type if explicit_type in ("scatter", "histogram", "bar") else "scatter"
        fig = build_chart_for_type(execution, chosen_num)
        if fig is not None:
            x_c = numeric_cols[0]
            y_c = numeric_cols[1]
            title = str(fig.layout.title.text or f"{_pretty_label(y_c)} vs {_pretty_label(x_c)}")
            specs.append(
                ChartSpec(
                    chart_type=chosen_num,
                    title=title,
                    x_col=None if chosen_num == "histogram" else x_c,
                    y_col=y_c if chosen_num != "histogram" else x_c,
                    x_label=_pretty_label(x_c),
                    y_label=_pretty_label(y_c),
                    alt=f"{title} ({chosen_num} chart)",
                    figure_dict=fig.to_plotly_json(),
                )
            )
        return specs

    # Single numeric column with >= 2 rows -> histogram when distribution/multiple rows.
    if len(numeric_cols) == 1 and execution.row_count >= 3:
        y_c = numeric_cols[0]
        fig = build_chart_for_type(execution, "histogram", y_col=y_c)
        if fig is not None:
            title = str(fig.layout.title.text or f"{_pretty_label(y_c)} Distribution")
            specs.append(
                ChartSpec(
                    chart_type="histogram",
                    title=title,
                    x_col=None,
                    y_col=y_c,
                    y_label=_pretty_label(y_c),
                    alt=f"{title} (histogram)",
                    figure_dict=fig.to_plotly_json(),
                )
            )
    return specs


def decide_visualization(
    question: str,
    execution: ExecutionResult | None,
    *,
    schema: Any = None,
) -> VisualizationDecision:
    """Choose text_only / table / chart / diagram cleanly from data and intent."""
    diagram = select_diagram_for_question(question, schema=schema)
    charts = select_charts(execution, question=question) if execution is not None else []
    has_table = execution is not None and execution.row_count > 0

    if has_table and charts and diagram:
        mode: ResponseMode = "text_table_chart_diagram"
    elif has_table and charts:
        mode = "text_table_chart"
    elif has_table and diagram:
        mode = "text_table_diagram"
    elif has_table:
        mode = "text_table"
    elif diagram:
        mode = "text_diagram"
    else:
        mode = "text_only"

    return VisualizationDecision(
        response_mode=mode,
        charts=charts,
        diagram=diagram,
        metadata={
            "row_count": execution.row_count if execution else 0,
            "chart_count": len(charts),
            "has_diagram": diagram is not None,
        },
    )
