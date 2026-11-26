"""Tests validating ClarifyBench-IN gold SQLs, call counting, and sampling."""

from __future__ import annotations

from pathlib import Path

from app.db.schema_reader import read_schema
from app.db.seed import seed_database
from app.engine import ClarifyEngine, DEFAULT_VARIANTS, compute_result_signature
from app.llm import CountingLLMClient, FakeLLMClient, TransientLLMError
from app.safety import SafeExecutor, validate_sql
from app.storage import MetadataStore
from eval.run_eval import (
    DEFAULT_BENCHMARK_PATH,
    build_offline_benchmark_llm,
    load_benchmark,
    run_evaluation,
    sample_across_categories,
)


def test_clarifybench_in_structure_and_executable_gold_sql(tmp_path: Path) -> None:
    suite = load_benchmark(DEFAULT_BENCHMARK_PATH)
    assert suite.total_questions == 40
    assert len(suite.items) == 40
    assert suite.review_status == "unreviewed"

    categories = {c: 0 for c in ("clear", "ambiguous", "unanswerable")}
    fy_count = 0
    hinglish_count = 0
    for item in suite.items:
        assert item.review_status == "unreviewed"
        categories[item.category] += 1
        if item.is_fiscal_year:
            fy_count += 1
        if item.is_hinglish:
            hinglish_count += 1

    assert categories["clear"] >= 10
    assert categories["ambiguous"] >= 15
    assert categories["unanswerable"] >= 5
    assert fy_count >= 5
    assert hinglish_count >= 6

    db_path = tmp_path / "shop.db"
    seed_database(db_path)
    db_url = f"sqlite:///{db_path.as_posix()}"
    schema = read_schema(db_url, sample_limit=1)
    executor = SafeExecutor(db_url, allowed_tables=schema.table_names, max_rows=200)

    for item in suite.items:
        if item.category == "unanswerable":
            assert item.gold_sql is None
            continue
        assert item.gold_sql is not None
        validated_gold = validate_sql(
            item.gold_sql, allowed_tables=schema.table_names, max_rows=200
        )
        res_gold = executor.execute(validated_gold)
        sig_gold = compute_result_signature(res_gold, sql=res_gold.sql)

        if item.category == "ambiguous":
            assert item.alt_sql is not None, f"Missing alt_sql on {item.id}"
            validated_alt = validate_sql(
                item.alt_sql, allowed_tables=schema.table_names, max_rows=200
            )
            res_alt = executor.execute(validated_alt)
            sig_alt = compute_result_signature(res_alt, sql=res_alt.sql)
            assert sig_gold != sig_alt, (
                f"Ambiguous item {item.id} gold_sql and alt_sql returned identical results"
            )


def test_offline_evaluation_runner_on_all_40_items(tmp_path: Path) -> None:
    suite = load_benchmark(DEFAULT_BENCHMARK_PATH)
    db_path = tmp_path / "shop.db"
    seed_database(db_path)
    db_url = f"sqlite:///{db_path.as_posix()}"
    schema = read_schema(db_url, sample_limit=2)
    executor = SafeExecutor(db_url, allowed_tables=schema.table_names, max_rows=200)
    meta_store = MetadataStore(tmp_path / "meta.db")
    llm = build_offline_benchmark_llm(suite.items)

    report = run_evaluation(
        items=suite.items,
        schema=schema,
        executor=executor,
        llm=llm,
        metadata_store=meta_store,
        max_rows=200,
    )

    assert report["total_items"] == 40
    assert report["baseline"]["avg_llm_calls"] == 1.0
    assert report["clarifysql"]["avg_llm_calls"] > 1.0
    assert report["clarifysql"]["accuracy"] > report["baseline"]["accuracy"]
    assert report["clarifysql"]["ambiguity_f1"] >= 0.9
    assert report["clarifysql"]["fiscal_year_accuracy"] == 1.0
    assert report["clarifysql"]["hinglish_accuracy"] == 1.0


def test_counting_llm_counts_candidates_and_retries(tmp_path: Path) -> None:
    db_path = tmp_path / "shop.db"
    seed_database(db_path)
    db_url = f"sqlite:///{db_path.as_posix()}"
    schema = read_schema(db_url, sample_limit=1)
    executor = SafeExecutor(db_url, allowed_tables=schema.table_names, max_rows=50)

    # Clear question with 2 candidate variants + 1 transient retry on candidate 1:
    # 1st attempt fails (1) + retry succeeds (2) + candidate 2 (3) + judge (4) + explain (5).
    fake = FakeLLMClient(
        responses=[
            TransientLLMError("simulated 503"),
            {"can_answer": True, "interpretation": "c1", "sql": "SELECT COUNT(*) AS n FROM customers"},
            {"can_answer": True, "interpretation": "c2", "sql": "SELECT COUNT(*) AS cnt FROM customers"},
            {"is_ambiguous": False, "ambiguity_type": "none", "reason": "", "clarifying_question": ""},
            {"summary": "24 customers."},
        ],
        max_attempts=3,
        retry_wait_s=0.0,
    )
    counted = CountingLLMClient(fake)
    engine = ClarifyEngine(
        schema=schema,
        llm=counted,
        executor=executor,
        variants=DEFAULT_VARIANTS[:2],
    )
    resp = engine.ask("How many customers?")
    assert resp.status == "answered"
    assert counted.call_count == 5

    # Run evaluation on 1 clear item and 1 ambiguous item (with 3 candidates) via CountingLLMClient:
    # Baseline: 1 + 1 = 2 calls -> avg 1.0
    # Clarify: clear (3 candidates + 1 judge + 1 explain = 5) + ambiguous (3 + 1 + 1 + 1 + 1 = 7) = 12 -> avg 6.0
    suite = load_benchmark(DEFAULT_BENCHMARK_PATH)
    clear_item = next(it for it in suite.items if it.id == "CB-01")
    ambig_item = next(it for it in suite.items if it.id == "CB-15")
    pair = [clear_item, ambig_item]
    eval_llm = CountingLLMClient(build_offline_benchmark_llm(pair))
    report = run_evaluation(
        items=pair,
        schema=schema,
        executor=executor,
        llm=eval_llm,
        max_rows=50,
    )
    assert report["baseline"]["avg_llm_calls"] == 1.0
    assert report["clarifysql"]["avg_llm_calls"] == 6.0


def test_sample_across_categories_includes_all_slices() -> None:
    suite = load_benchmark(DEFAULT_BENCHMARK_PATH)
    sampled = sample_across_categories(suite.items, per_category=3)

    assert len(sampled) == 9
    assert sum(1 for it in sampled if it.category == "clear") == 3
    assert sum(1 for it in sampled if it.category == "ambiguous") == 3
    assert sum(1 for it in sampled if it.category == "unanswerable") == 3
    assert any(it.is_fiscal_year for it in sampled)
    assert any(it.is_hinglish for it in sampled)
