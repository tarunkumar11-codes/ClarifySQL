"""Streamlit chat interface for ClarifySQL with preview-based clarification.

Run from the project root:
    streamlit run app/ui/streamlit_app.py
"""

from __future__ import annotations

import os
import re
import sys
from pathlib import Path

# Ensure project root is on sys.path when invoked via `streamlit run app/ui/streamlit_app.py`.
_PROJECT_ROOT = str(Path(__file__).resolve().parents[2])
if _PROJECT_ROOT not in sys.path:
    sys.path.insert(0, _PROJECT_ROOT)

import pandas as pd
import streamlit as st

from app.baseline import run_baseline
from app.config import Settings, get_settings
from app.db.schema_reader import DatabaseSchema, read_schema
from app.db.seed import seed_database
from app.engine import ClarifyEngine, PipelineResponse
from app.indian.formatting import format_inr, format_inr_compact, is_currency_column
from app.llm import FakeLLMClient, LLMClient, create_llm_client
from app.safety import SafeExecutor
from app.safety.executor import ExecutionResult
from app.storage import MetadataStore
from app.viz import (
    ChartType,
    build_chart_for_type,
    decide_visualization,
    validate_and_sanitize_mermaid,
)

SAMPLE_QUESTIONS: tuple[str, ...] = (
    "What are total sales?",
    "FY 2025 ki total bikri kitna hai?",
    "How many orders in Mumbai?",
    "Show monthly net sales",
    "Show the database ER diagram",
    "How many customers are there?",
)


_USER_Q_RE = re.compile(
    r"<untrusted_user_question>\s*(.*?)\s*</untrusted_user_question>",
    re.DOTALL | re.IGNORECASE,
)


def _extract_user_question(prompt: str) -> str:
    """Return only the text inside <untrusted_user_question> tags, lowercased."""
    match = _USER_Q_RE.search(prompt)
    return (match.group(1) if match else prompt).lower()


def create_demo_llm() -> FakeLLMClient:
    """Offline demo LLM handler for viva/offline showcase against shop.db."""

    def _handler(prompt: str, sys_prompt: str, temp: float, json_mode: bool) -> dict:
        lower_prompt = _extract_user_question(prompt)

        if "Candidate framing" in sys_prompt:
            if "mumbai" in lower_prompt:
                if "standard_business" in sys_prompt:
                    return {
                        "can_answer": True,
                        "interpretation": "Orders placed by customers living in Mumbai (customers.city)",
                        "sql": (
                            "SELECT COUNT(*) AS order_count FROM orders o "
                            "JOIN customers c ON o.customer_id = c.customer_id "
                            "WHERE c.city = 'Mumbai'"
                        ),
                    }
                return {
                    "can_answer": True,
                    "interpretation": "Orders shipped to Mumbai (orders.shipping_city)",
                    "sql": (
                        "SELECT COUNT(*) AS order_count FROM orders "
                        "WHERE shipping_city = 'Mumbai'"
                    ),
                }

            if "monthly" in lower_prompt:
                return {
                    "can_answer": True,
                    "interpretation": "Monthly net sales (fulfilled orders)",
                    "sql": (
                        "SELECT substr(order_date, 1, 7) AS month, "
                        "ROUND(SUM(net_amount), 2) AS net_sales "
                        "FROM orders WHERE status IN ('completed', 'delivered') "
                        "GROUP BY month ORDER BY month"
                    ),
                }

            if "customers" in lower_prompt and "how many" in lower_prompt:
                return {
                    "can_answer": True,
                    "interpretation": "Total count of customers",
                    "sql": "SELECT COUNT(*) AS total_customers FROM customers",
                }

            if "2025" in lower_prompt:
                if "standard_business" in sys_prompt:
                    return {
                        "can_answer": True,
                        "interpretation": "Indian FY 2024-25 (2024-04-01 to 2025-03-31) fulfilled net sales",
                        "sql": (
                            "SELECT ROUND(SUM(net_amount), 2) AS total_sales FROM orders "
                            "WHERE status IN ('completed', 'delivered') "
                            "AND order_date BETWEEN '2024-04-01' AND '2025-03-31'"
                        ),
                    }
                if "broad_inclusive" in sys_prompt:
                    return {
                        "can_answer": True,
                        "interpretation": "Calendar Year 2025 (2025-01-01 to 2025-12-31) fulfilled net sales",
                        "sql": (
                            "SELECT ROUND(SUM(net_amount), 2) AS total_sales FROM orders "
                            "WHERE status IN ('completed', 'delivered') "
                            "AND order_date BETWEEN '2025-01-01' AND '2025-12-31'"
                        ),
                    }
                return {
                    "can_answer": True,
                    "interpretation": "Indian FY 2025-26 (2025-04-01 to 2026-03-31) fulfilled net sales",
                    "sql": (
                        "SELECT ROUND(SUM(net_amount), 2) AS total_sales FROM orders "
                        "WHERE status IN ('completed', 'delivered') "
                        "AND order_date BETWEEN '2025-04-01' AND '2026-03-31'"
                    ),
                }

            if "sales" in lower_prompt or "revenue" in lower_prompt:
                if "standard_business" in sys_prompt:
                    return {
                        "can_answer": True,
                        "interpretation": "Net sales (after discount) for completed & delivered orders",
                        "sql": (
                            "SELECT ROUND(SUM(net_amount), 2) AS total_sales FROM orders "
                            "WHERE status IN ('completed', 'delivered')"
                        ),
                    }
                if "broad_inclusive" in sys_prompt:
                    return {
                        "can_answer": True,
                        "interpretation": "Gross order value across all orders",
                        "sql": "SELECT ROUND(SUM(gross_amount), 2) AS total_sales FROM orders",
                    }
                return {
                    "can_answer": True,
                    "interpretation": "Net sales broken down by order status",
                    "sql": (
                        "SELECT status, ROUND(SUM(net_amount), 2) AS net_sales "
                        "FROM orders GROUP BY status ORDER BY net_sales DESC"
                    ),
                }

            return {
                "can_answer": False,
                "interpretation": "",
                "sql": "",
            }

        if "You detect ambiguity" in sys_prompt:
            if "2025" in lower_prompt or "fy" in lower_prompt:
                return {
                    "is_ambiguous": True,
                    "ambiguity_type": "fiscal_year",
                    "reason": "Year/FY queries in India can mean FY 2024-25, Calendar 2025, or FY 2025-26.",
                    "clarifying_question": "Which fiscal/calendar year window did you mean?",
                }
            if "mumbai" in lower_prompt:
                return {
                    "is_ambiguous": True,
                    "ambiguity_type": "entity_scope",
                    "reason": "'Mumbai' could mean customer home city or shipping destination.",
                    "clarifying_question": "Which Mumbai filter did you mean?",
                }
            if "sales" in lower_prompt and "monthly" not in lower_prompt:
                return {
                    "is_ambiguous": True,
                    "ambiguity_type": "metric",
                    "reason": "'Total sales' can mean fulfilled net revenue, gross value, or per-status totals.",
                    "clarifying_question": "Which definition of sales should I calculate?",
                }
            return {
                "is_ambiguous": False,
                "ambiguity_type": "none",
                "reason": "",
                "clarifying_question": "",
            }

        if "You rewrite ambiguous database questions" in sys_prompt:
            return {"rewritten_question": prompt.split("Chosen clarification:")[-1].strip()}

        if "You are a precise Text-to-SQL generator" in sys_prompt or "Text-to-SQL assistant" in sys_prompt:
            if "2024-04-01" in lower_prompt or "2024-25" in lower_prompt:
                return {
                    "can_answer": True,
                    "sql": (
                        "SELECT ROUND(SUM(net_amount), 2) AS total_sales FROM orders "
                        "WHERE status IN ('completed', 'delivered') "
                        "AND order_date BETWEEN '2024-04-01' AND '2025-03-31'"
                    ),
                    "reasoning": "Indian FY 2024-25 fulfilled net sales.",
                }
            if "calendar" in lower_prompt or "2025-01-01" in lower_prompt:
                return {
                    "can_answer": True,
                    "sql": (
                        "SELECT ROUND(SUM(net_amount), 2) AS total_sales FROM orders "
                        "WHERE status IN ('completed', 'delivered') "
                        "AND order_date BETWEEN '2025-01-01' AND '2025-12-31'"
                    ),
                    "reasoning": "Calendar Year 2025 fulfilled net sales.",
                }
            if "2025-26" in lower_prompt or "2025-04-01" in lower_prompt:
                return {
                    "can_answer": True,
                    "sql": (
                        "SELECT ROUND(SUM(net_amount), 2) AS total_sales FROM orders "
                        "WHERE status IN ('completed', 'delivered') "
                        "AND order_date BETWEEN '2025-04-01' AND '2026-03-31'"
                    ),
                    "reasoning": "Indian FY 2025-26 fulfilled net sales.",
                }
            if "gross" in lower_prompt:
                return {
                    "can_answer": True,
                    "sql": "SELECT ROUND(SUM(gross_amount), 2) AS total_sales FROM orders",
                    "reasoning": "Gross order value across all orders.",
                }
            if "broken down" in lower_prompt or "status" in lower_prompt:
                return {
                    "can_answer": True,
                    "sql": (
                        "SELECT status, ROUND(SUM(net_amount), 2) AS net_sales "
                        "FROM orders GROUP BY status ORDER BY net_sales DESC"
                    ),
                    "reasoning": "Net sales grouped by order status.",
                }
            if "shipped to mumbai" in lower_prompt:
                return {
                    "can_answer": True,
                    "sql": "SELECT COUNT(*) AS order_count FROM orders WHERE shipping_city = 'Mumbai'",
                    "reasoning": "Orders shipped to Mumbai.",
                }
            if "living in mumbai" in lower_prompt or "customers.city" in lower_prompt:
                return {
                    "can_answer": True,
                    "sql": (
                        "SELECT COUNT(*) AS order_count FROM orders o "
                        "JOIN customers c ON o.customer_id = c.customer_id "
                        "WHERE c.city = 'Mumbai'"
                    ),
                    "reasoning": "Orders placed by customers in Mumbai.",
                }
            if "monthly" in lower_prompt:
                return {
                    "can_answer": True,
                    "sql": (
                        "SELECT substr(order_date, 1, 7) AS month, "
                        "ROUND(SUM(net_amount), 2) AS net_sales "
                        "FROM orders WHERE status IN ('completed', 'delivered') "
                        "GROUP BY month ORDER BY month"
                    ),
                    "reasoning": "Monthly fulfilled net sales.",
                }
            return {
                "can_answer": True,
                "sql": (
                    "SELECT ROUND(SUM(net_amount), 2) AS total_sales FROM orders "
                    "WHERE status IN ('completed', 'delivered')"
                ),
                "reasoning": "Net sales for completed and delivered orders.",
            }

        if "You explain SQL query results" in sys_prompt:
            return {
                "summary": (
                    "Here are the verified read-only results from the database, "
                    "along with the generated SQL and visualization below."
                )
            }

        return {"can_answer": False, "sql": "", "reasoning": "Unsupported prompt."}

    return FakeLLMClient(handler=lambda p, s, t, j: _handler(p, s, t, j))


@st.cache_resource
def load_schema_and_executor(db_url: str, max_rows: int, timeout_s: int) -> tuple[DatabaseSchema, SafeExecutor]:
    """Load and cache the database schema and read-only SafeExecutor."""
    if db_url.startswith("sqlite:///") and db_url.endswith("data/shop.db"):
        shop_path = Path(db_url.removeprefix("sqlite:///"))
        if not shop_path.exists():
            seed_database(shop_path)
    schema = read_schema(db_url, sample_limit=3)
    executor = SafeExecutor(
        db_url,
        allowed_tables=schema.table_names,
        max_rows=max_rows,
        query_timeout_s=timeout_s,
    )
    return schema, executor


@st.cache_resource
def load_metadata_store() -> MetadataStore:
    """Load and cache the SQLite glossary and feedback store."""
    return MetadataStore()


def _format_inr_dataframe(df: pd.DataFrame) -> pd.DataFrame:
    """Add a formatted display copy for INR monetary columns."""
    out = df.copy()
    for col in out.columns:
        if is_currency_column(col) and pd.api.types.is_numeric_dtype(out[col]):
            out[col] = out[col].map(
                lambda v: (
                    f"{format_inr_compact(v)} ({format_inr(v)})"
                    if pd.notna(v) and abs(float(v)) >= 1_00_000
                    else (format_inr(v) if pd.notna(v) else "")
                )
            )
    return out


def _render_answer(
    resp: PipelineResponse,
    key_prefix: str,
    meta_store: MetadataStore | None = None,
    schema: DatabaseSchema | None = None,
) -> None:
    import plotly.graph_objects as go

    st.markdown(resp.explanation or "Query completed.")
    if resp.normalized_question:
        st.caption(f"Hinglish normalized: *{resp.normalized_question}*")
    if resp.matched_glossary:
        st.caption(f"Glossary matched: `{', '.join(resp.matched_glossary)}`")
    if resp.effective_question != resp.original_question:
        st.caption(f"Rewritten question: *{resp.effective_question}*")

    viz = resp.visualization or decide_visualization(
        resp.effective_question, resp.execution, schema=schema
    )
    df = pd.DataFrame(resp.execution.rows) if (resp.execution is not None and resp.execution.rows) else pd.DataFrame()
    has_rows = not df.empty
    has_charts = bool(viz.charts) and has_rows

    if has_charts:
        c_view, c_type = st.columns([2, 1], vertical_alignment="bottom")
        with c_view:
            view_mode = st.segmented_control(
                "View",
                options=["Chart & Table", "Chart", "Table"],
                default="Chart & Table",
                key=f"view_{key_prefix}",
            )
        with c_type:
            chart_override = st.selectbox(
                "Chart Type",
                options=["Auto", "bar", "horizontal_bar", "line", "area", "pie", "donut", "scatter", "histogram"],
                index=0,
                key=f"ctype_{key_prefix}",
            )
    else:
        view_mode = "Table"
        chart_override = "Auto"

    if has_charts and view_mode in ("Chart & Table", "Chart"):
        for c_idx, spec in enumerate(viz.charts):
            fig = None
            if chart_override != "Auto" and resp.execution is not None:
                fig = build_chart_for_type(
                    resp.execution,
                    chart_override,  # type: ignore[arg-type]
                    y_col=spec.y_col,
                )
            if fig is None and spec.figure_dict:
                fig = go.Figure(spec.figure_dict)
            if fig is not None:
                st.plotly_chart(
                    fig,
                    width="stretch",
                    config={
                        "displaylogo": False,
                        "scrollZoom": False,
                        "toImageButtonOptions": {
                            "format": "png",
                            "filename": f"clarifysql_chart_{key_prefix}_{c_idx}",
                            "scale": 2,
                        },
                    },
                    alt=spec.alt or spec.title,
                    key=f"chart_{key_prefix}_{c_idx}",
                )
                d1, d2 = st.columns([1, 3], vertical_alignment="center")
                with d1:
                    st.download_button(
                        "Download Chart (HTML)",
                        data=fig.to_html(include_plotlyjs="cdn"),
                        file_name=f"clarifysql_chart_{key_prefix}_{c_idx}.html",
                        mime="text/html",
                        key=f"dl_chart_{key_prefix}_{c_idx}",
                    )
                with d2:
                    st.caption("Use the camera icon in the chart toolbar to download a PNG image.")

    if resp.execution is not None:
        if has_rows and view_mode in ("Chart & Table", "Table"):
            st.dataframe(
                _format_inr_dataframe(df),
                width="stretch",
                alt="Query results table",
            )
            st.download_button(
                "Download Data (CSV)",
                data=df.to_csv(index=False).encode("utf-8"),
                file_name=f"clarifysql_data_{key_prefix}.csv",
                mime="text/csv",
                key=f"dl_csv_{key_prefix}",
            )
        elif not has_rows:
            st.info("Query returned 0 rows.")

    if viz.diagram is not None:
        st.markdown(f"**{viz.diagram.title}**")
        try:
            safe_mermaid = validate_and_sanitize_mermaid(viz.diagram.mermaid_source)
            st.mermaid_chart(safe_mermaid, width="stretch", alt=viz.diagram.alt)
            with st.expander("Mermaid Diagram Source"):
                st.code(safe_mermaid, language="mermaid")
        except Exception as exc:
            st.warning(f"Could not render Mermaid diagram safely: {exc}")

    if resp.sql:
        with st.expander("Executed SQL (read-only & sqlglot-validated)"):
            st.code(resp.sql, language="sql")

    if meta_store is not None:
        fb_key = f"fb_saved_{key_prefix}"
        if st.session_state.get(fb_key):
            st.caption("Thanks! Feedback saved to SQLite.")
        else:
            c1, c2, _ = st.columns([1, 1, 6])
            with c1:
                if st.button("👍 Helpful", key=f"fb_up_{key_prefix}"):
                    meta_store.save_feedback(
                        question=resp.original_question,
                        rewritten_question=resp.effective_question,
                        sql_executed=resp.sql,
                        rating=1,
                    )
                    st.session_state[fb_key] = True
                    st.rerun()
            with c2:
                if st.button("👎 Not helpful", key=f"fb_down_{key_prefix}"):
                    meta_store.save_feedback(
                        question=resp.original_question,
                        rewritten_question=resp.effective_question,
                        sql_executed=resp.sql,
                        rating=-1,
                    )
                    st.session_state[fb_key] = True
                    st.rerun()


def _render_clarification(
    resp: PipelineResponse,
    engine: ClarifyEngine,
    msg_idx: int,
) -> None:
    clar = resp.clarification
    if clar is None:
        return
    st.markdown(f"**{clar.question}**")
    st.caption(
        f"Ambiguity type: `{clar.ambiguity_type}` | "
        f"Detected by: `{resp.ambiguity_detected_by}` — {clar.reason}"
    )

    for opt in clar.options:
        with st.container(border=True):
            col_info, col_btn = st.columns([3, 1])
            with col_info:
                st.markdown(f"**{opt.label}**")
                st.caption(f"Preview: {opt.preview.summary_text}")
                if opt.preview.sample_rows:
                    st.dataframe(
                        pd.DataFrame(opt.preview.sample_rows),
                        width="stretch",
                        hide_index=True,
                    )
            with col_btn:
                if st.button(
                    "Select",
                    key=f"clarify_{msg_idx}_{opt.option_id}",
                    width="stretch",
                ):
                    with st.spinner("Rewriting question and executing final query..."):
                        resolved = engine.resolve_clarification(
                            resp.original_question, opt
                        )
                    st.session_state.messages.append(
                        {"role": "user", "content": f"Selected: {opt.label}"}
                    )
                    st.session_state.messages.append(
                        {"role": "assistant", "response": resolved}
                    )
                    st.rerun()


def _run_question(
    question: str,
    *,
    mode: str,
    engine: ClarifyEngine,
    schema: DatabaseSchema,
    llm: LLMClient,
    executor: SafeExecutor,
    max_rows: int,
) -> PipelineResponse:
    if mode == "Baseline (No Clarification)":
        base = run_baseline(
            question,
            schema=schema,
            llm=llm,
            executor=executor,
            max_rows=max_rows,
        )
        status_map = {
            "ok": "answered",
            "unanswerable": "unanswerable",
            "rejected": "rejected",
            "error": "error",
        }
        exec_res = (
            ExecutionResult(
                sql=base.validated_sql,
                columns=base.columns,
                rows=base.rows,
                row_count=base.row_count,
                truncated=base.truncated,
            )
            if base.status == "ok"
            else None
        )
        viz = (
            decide_visualization(question, exec_res, schema=schema)
            if base.status == "ok"
            else None
        )
        return PipelineResponse(
            status=status_map[base.status],
            original_question=question,
            effective_question=question,
            sql=base.validated_sql or base.raw_sql,
            execution=exec_res,
            explanation=base.reasoning,
            visualization=viz,
            error=base.error,
        )
    return engine.ask(question)


_SECRET_ENV_KEYS = (
    "LLM_PROVIDER",
    "GEMINI_API_KEY",
    "GEMINI_MODEL",
    "OPENAI_API_KEY",
    "OPENAI_MODEL",
    "OLLAMA_MODEL",
    "DB_URL",
    "MAX_ROWS",
    "QUERY_TIMEOUT_S",
)


def _flatten_secrets(mapping: object, out: dict[str, str]) -> None:
    """Recursively collect upper-cased string secrets from nested TOML sections."""
    try:
        items = mapping.items()  # type: ignore[union-attr]
    except Exception:
        return
    for k, v in items:
        if isinstance(v, dict) or hasattr(v, "items"):
            _flatten_secrets(v, out)
        elif v is not None and str(v).strip():
            out[str(k).strip().upper()] = str(v).strip()


def _sync_streamlit_secrets_to_env() -> None:
    """Copy Streamlit Cloud secrets (top-level or sectioned, any case) into os.environ."""
    changed = False
    flat: dict[str, str] = {}
    try:
        secrets_obj = st.secrets.to_dict() if hasattr(st.secrets, "to_dict") else dict(st.secrets)
        _flatten_secrets(secrets_obj, flat)
    except Exception:
        return

    for key in _SECRET_ENV_KEYS:
        if key in flat and not os.environ.get(key, "").strip():
            os.environ[key] = flat[key]
            changed = True
    if changed:
        get_settings.cache_clear()


def main() -> None:
    """Render the ClarifySQL Streamlit chat application."""
    st.set_page_config(page_title="ClarifySQL", page_icon="🔎", layout="wide")
    st.title("ClarifySQL")
    st.caption("Ask database questions safely with execution-based ambiguity previews.")

    _sync_streamlit_secrets_to_env()
    settings: Settings = get_settings()
    schema, executor = load_schema_and_executor(
        settings.db_url, settings.max_rows, settings.query_timeout_s
    )
    meta_store = load_metadata_store()

    with st.sidebar:
        st.header("Settings")
        mode = st.radio(
            "Pipeline Mode",
            ["ClarifySQL (Ambiguity + Previews)", "Baseline (No Clarification)"],
        )
        offline_demo = st.checkbox(
            "Offline Demo Mode (FakeLLM)",
            value=False,
            help="Use deterministic offline responses against data/shop.db without calling a live LLM API.",
        )
        if not offline_demo:
            has_key = bool(settings.gemini_api_key or settings.openai_api_key)
            has_model = bool(settings.gemini_model or settings.openai_model or settings.ollama_model)
            st.caption(
                f"Live config: `{settings.llm_provider}` | "
                f"key: `{'set' if has_key else 'missing'}` | "
                f"model: `{'set' if has_model else 'missing'}`"
            )
        if st.button("Clear Chat"):
            st.session_state.messages = []
            st.rerun()

        st.divider()
        st.subheader("Sample Questions")
        for sample_q in SAMPLE_QUESTIONS:
            if st.button(sample_q, width="stretch"):
                st.session_state.pending_question = sample_q

        st.divider()
        with st.expander("Database Schema"):
            for table in schema.tables:
                cols = ", ".join(c.name for c in table.columns)
                st.markdown(f"**{table.name}**: `{cols}`")

    llm: LLMClient = create_demo_llm() if offline_demo else create_llm_client(settings)
    engine = ClarifyEngine(
        schema=schema,
        llm=llm,
        executor=executor,
        max_rows=settings.max_rows,
        metadata_store=meta_store,
    )

    if "messages" not in st.session_state:
        st.session_state.messages = []

    for idx, msg in enumerate(st.session_state.messages):
        with st.chat_message(msg["role"]):
            if msg["role"] == "user":
                st.markdown(msg["content"])
                continue
            resp: PipelineResponse = msg["response"]
            if resp.status == "answered":
                _render_answer(
                    resp, key_prefix=str(idx), meta_store=meta_store, schema=schema
                )
            elif resp.status == "needs_clarification":
                _render_clarification(resp, engine, msg_idx=idx)
            elif resp.status == "unanswerable":
                st.warning(resp.error or "Question cannot be answered from this schema.")
            elif resp.status == "rejected":
                st.error(f"Blocked by SQL safety validator: {resp.error}")
            else:
                st.error(resp.error or "An error occurred while running the query.")

    user_input = st.chat_input("Ask a question about the e-commerce database...")
    queued = st.session_state.pop("pending_question", None)
    prompt_text = user_input or queued

    if prompt_text:
        st.session_state.messages.append({"role": "user", "content": prompt_text})
        with st.spinner("Analyzing question and checking interpretations..."):
            try:
                response = _run_question(
                    prompt_text,
                    mode=mode,
                    engine=engine,
                    schema=schema,
                    llm=llm,
                    executor=executor,
                    max_rows=settings.max_rows,
                )
            except ValueError as exc:
                response = PipelineResponse(
                    status="error",
                    original_question=prompt_text,
                    effective_question=prompt_text,
                    error=str(exc),
                )
        st.session_state.messages.append({"role": "assistant", "response": response})
        st.rerun()


if __name__ == "__main__":
    main()
