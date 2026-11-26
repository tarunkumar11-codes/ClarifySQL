"""Tests for the Indian context layer (Feature C) and SQLite glossary/feedback."""

from __future__ import annotations

from datetime import date
from pathlib import Path

import pytest

from app.db.schema_reader import read_schema
from app.db.seed import seed_database
from app.engine import ClarifyEngine
from app.indian import (
    calendar_year_range,
    current_indian_fy,
    detect_fiscal_year_ambiguity,
    detect_hinglish,
    format_indian_number,
    format_inr,
    format_inr_compact,
    indian_fy_range,
    is_currency_column,
    normalize_hinglish,
)
from app.llm import FakeLLMClient, TransientLLMError
from app.safety import SafeExecutor
from app.storage import MetadataStore


def test_inr_indian_grouping_and_lakh_crore_formatting() -> None:
    assert format_indian_number(950) == "950.00"
    assert format_indian_number(1234567.5) == "12,34,567.50"
    assert format_inr(1234567.5) == "₹12,34,567.50"
    assert format_inr(-50000) == "-₹50,000.00"

    assert format_inr_compact(45_200) == "₹45,200.00"
    assert format_inr_compact(250_000) == "₹2.50 L"
    assert format_inr_compact(15_000_000) == "₹1.50 Cr"

    assert is_currency_column("net_amount") is True
    assert is_currency_column("total_sales") is True
    assert is_currency_column("order_count") is False
    assert is_currency_column("customer_id") is False


def test_hinglish_normalization_and_english_guard() -> None:
    # Pure English containing "me" must not be corrupted.
    eng = normalize_hinglish("Show top products to me")
    assert eng.is_hinglish is False
    assert eng.normalized_text == "Show top products to me"

    assert detect_hinglish("pichle saal ki total bikri kitna hai?") is True
    norm = normalize_hinglish("pichle saal ki total bikri kitna hai?")
    assert norm.is_hinglish is True
    lowered = norm.normalized_text.lower()
    assert "last year" in lowered
    assert "sales" in lowered

    # Lakh/crore numeric expansion in queries.
    units = normalize_hinglish("orders above 2 lakh and under 1.5 crore")
    assert "200000" in units.normalized_text
    assert "15000000" in units.normalized_text

    # Optional LLM refinement + fallback on error.
    polished = normalize_hinglish(
        "Mumbai mein kitne grahak hain?",
        llm=FakeLLMClient([{"english_question": "How many customers are in Mumbai?"}]),
    )
    assert polished.normalized_text == "How many customers are in Mumbai?"

    fallback = normalize_hinglish(
        "Mumbai mein kitne grahak hain?",
        llm=FakeLLMClient([TransientLLMError("down")]),
    )
    assert "mumbai" in fallback.normalized_text.lower()
    assert "customers" in fallback.normalized_text.lower()


def test_fiscal_year_ambiguity_detection() -> None:
    assert indian_fy_range(2025) == ("2024-04-01", "2025-03-31")
    assert calendar_year_range(2025) == ("2025-01-01", "2025-12-31")
    assert current_indian_fy(date(2025, 2, 10)) == 2025
    assert current_indian_fy(date(2025, 5, 10)) == 2026

    # Explicit FY range is already clear -> no FY ambiguity.
    assert detect_fiscal_year_ambiguity("Sales in FY 2024-25") is None
    assert (
        detect_fiscal_year_ambiguity("Sales from April 2024 to March 2025")
        is None
    )

    fy_short = detect_fiscal_year_ambiguity("Total sales in FY25")
    assert fy_short is not None
    assert fy_short.interpretations[0].start_date == "2024-04-01"
    assert fy_short.interpretations[1].start_date == "2025-04-01"

    yr = detect_fiscal_year_ambiguity("Show sales in 2025")
    assert yr is not None
    assert len(yr.interpretations) == 3

    rel = detect_fiscal_year_ambiguity("Show last year revenue", today=date(2025, 6, 1))
    assert rel is not None
    assert rel.interpretations[0].start_date == "2024-04-01"
    assert rel.interpretations[1].start_date == "2024-01-01"

    qtr = detect_fiscal_year_ambiguity("Sales in Q1 2025")
    assert qtr is not None
    assert qtr.interpretations[0].start_date == "2025-04-01"
    assert qtr.interpretations[1].start_date == "2025-01-01"


def test_metadata_store_glossary_and_feedback(tmp_path: Path) -> None:
    store = MetadataStore(tmp_path / "meta.db")
    defaults = store.list_terms()
    assert len(defaults) >= 7

    matched = store.lookup_terms("What is the GMV and munafa for FY 2025?")
    matched_terms = {m.term for m in matched}
    assert {"gmv", "munafa", "fy"}.issubset(matched_terms)

    store.upsert_term("vip share", "Percentage of revenue from VIP segment", "segment='VIP'")
    assert any(t.term == "vip share" for t in store.lookup_terms("Show vip share"))

    fb_id1 = store.save_feedback(
        question="Total bikri?",
        rewritten_question="Total net sales",
        chosen_option="Net sales",
        sql_executed="SELECT SUM(net_amount) FROM orders LIMIT 50",
        rating=1,
    )
    fb_id2 = store.save_feedback(question="Bad query", rating=-1, comment="Wrong filter")
    assert fb_id2 > fb_id1
    assert store.feedback_stats() == {"total": 2, "positive": 1, "negative": 1}
    assert len(store.list_feedback(limit=5)) == 2

    with pytest.raises(ValueError, match="rating"):
        store.save_feedback(question="q", rating=5)


def test_engine_integrates_hinglish_glossary_fy_and_inr_previews(
    tmp_path: Path,
) -> None:
    db_path = tmp_path / "shop.db"
    seed_database(db_path)
    db_url = f"sqlite:///{db_path.as_posix()}"
    schema = read_schema(db_url, sample_limit=2)
    executor = SafeExecutor(db_url, allowed_tables=schema.table_names, max_rows=50)
    store = MetadataStore(tmp_path / "meta.db")

    def handler(prompt: str, sys_prompt: str, temp: float, json_mode: bool):
        if "Candidate framing (standard_business)" in sys_prompt:
            assert "bikri" in prompt.lower()
            assert "april 1 to march 31" in prompt.lower()
            return {
                "can_answer": True,
                "interpretation": "Indian FY 2024-25 (2024-04-01 to 2025-03-31) net sales",
                "sql": (
                    "SELECT ROUND(SUM(net_amount), 2) AS total_sales FROM orders "
                    "WHERE status IN ('completed', 'delivered') "
                    "AND order_date BETWEEN '2024-04-01' AND '2025-03-31'"
                ),
            }
        if "Candidate framing (broad_inclusive)" in sys_prompt:
            return {
                "can_answer": True,
                "interpretation": "Calendar Year 2025 (2025-01-01 to 2025-12-31) net sales",
                "sql": (
                    "SELECT ROUND(SUM(net_amount), 2) AS total_sales FROM orders "
                    "WHERE status IN ('completed', 'delivered') "
                    "AND order_date BETWEEN '2025-01-01' AND '2025-12-31'"
                ),
            }
        if "Candidate framing (alternative_scope)" in sys_prompt:
            return {
                "can_answer": True,
                "interpretation": "Indian FY 2025-26 (2025-04-01 to 2026-03-31) net sales",
                "sql": (
                    "SELECT ROUND(SUM(net_amount), 2) AS total_sales FROM orders "
                    "WHERE status IN ('completed', 'delivered') "
                    "AND order_date BETWEEN '2025-04-01' AND '2026-03-31'"
                ),
            }
        if "You detect ambiguity" in sys_prompt:
            return {
                "is_ambiguous": True,
                "ambiguity_type": "time_window",
                "reason": "2025 could mean FY 2024-25, Calendar 2025, or FY 2025-26.",
                "clarifying_question": "Which 2025 date window do you mean?",
            }
        if "You rewrite ambiguous database questions" in sys_prompt:
            return {"rewritten_question": "Total fulfilled net sales for FY 2024-25"}
        if "You are a precise Text-to-SQL generator" in sys_prompt:
            return {
                "can_answer": True,
                "sql": (
                    "SELECT ROUND(SUM(net_amount), 2) AS total_sales FROM orders "
                    "WHERE status IN ('completed', 'delivered') "
                    "AND order_date BETWEEN '2024-04-01' AND '2025-03-31'"
                ),
                "reasoning": "FY 2024-25 fulfilled net sales.",
            }
        if "You explain SQL query results" in sys_prompt:
            assert "<untrusted_inr_formatted>" in prompt
            return {"summary": "FY 2024-25 net sales totaled ₹..."}
        raise AssertionError(f"Unexpected prompt: {sys_prompt[:80]}")

    engine = ClarifyEngine(
        schema=schema,
        llm=FakeLLMClient(handler=handler),
        executor=executor,
        metadata_store=store,
    )
    resp = engine.ask("2025 ki total bikri kitna hai?")
    assert resp.status == "needs_clarification"
    assert resp.normalized_question is not None
    assert "sales" in resp.normalized_question.lower()
    assert "bikri" in resp.matched_glossary
    assert resp.fiscal_year_ambiguity is True
    assert resp.clarification is not None
    # Promoted from time_window to first-class fiscal_year.
    assert resp.clarification.ambiguity_type == "fiscal_year"
    assert len(resp.clarification.options) == 3
    assert "₹" in resp.clarification.options[0].preview.summary_text

    final_resp = engine.resolve_by_option_id(
        "2025 ki total bikri kitna hai?",
        resp.clarification,
        "opt_1",
    )
    assert final_resp.status == "answered"
    assert "bikri" in final_resp.matched_glossary
