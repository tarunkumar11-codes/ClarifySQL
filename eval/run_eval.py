"""Evaluation runner comparing single-shot baseline vs. ClarifySQL on ClarifyBench-IN.

Usage:
    python -m eval.run_eval --mode offline
    python -m eval.run_eval --mode live --limit 10
"""

from __future__ import annotations

import argparse
import json
import re
import time
from dataclasses import dataclass
from pathlib import Path
from typing import Any, Literal

from pydantic import BaseModel, Field

from app.baseline import run_baseline
from app.config import Settings, get_settings
from app.db.schema_reader import DatabaseSchema, read_schema
from app.db.seed import seed_database
from app.engine import ClarifyEngine, compute_result_signature
from app.indian.hinglish import normalize_hinglish
from app.llm import CountingLLMClient, FakeLLMClient, LLMClient, create_llm_client
from app.safety import SafeExecutor
from app.storage import MetadataStore

DEFAULT_BENCHMARK_PATH = Path("eval/clarifybench_in.json")
_USER_Q_RE = re.compile(
    r"<untrusted_user_question>\s*(.*?)\s*</untrusted_user_question>",
    re.DOTALL | re.IGNORECASE,
)


class BenchmarkItem(BaseModel):
    """One question record from ClarifyBench-IN."""

    id: str
    category: Literal["clear", "ambiguous", "unanswerable"]
    ambiguity_type: str
    is_hinglish: bool = False
    is_fiscal_year: bool = False
    question: str
    gold_sql: str | None = None
    alt_sql: str | None = None
    clarification_choice: str = ""
    review_status: str = "unreviewed"


class BenchmarkSuite(BaseModel):
    """Full ClarifyBench-IN dataset."""

    benchmark_name: str
    version: str
    review_status: str
    total_questions: int
    items: list[BenchmarkItem]


@dataclass
class _EvalOutcome:
    correct: bool
    asked_clarification: bool
    status: str
    elapsed_ms: float
    llm_calls: int


def load_benchmark(path: Path = DEFAULT_BENCHMARK_PATH) -> BenchmarkSuite:
    """Load and validate ClarifyBench-IN JSON."""
    raw = json.loads(path.read_text(encoding="utf-8"))
    return BenchmarkSuite.model_validate(raw)


def _extract_question(prompt: str) -> str:
    m = _USER_Q_RE.search(prompt)
    return m.group(1).strip() if m else prompt.strip()


def sample_across_categories(
    items: list[BenchmarkItem],
    per_category: int,
) -> list[BenchmarkItem]:
    """Sample ``per_category`` items from each category, ensuring FY & Hinglish coverage."""
    if per_category <= 0:
        return list(items)

    selected: list[BenchmarkItem] = []
    for category in ("clear", "ambiguous", "unanswerable"):
        bucket = [it for it in items if it.category == category]
        chosen: list[BenchmarkItem] = []
        chosen_ids: set[str] = set()

        # Prioritize diversity: pick a Hinglish item and a fiscal-year item first.
        for predicate in (
            lambda it: it.is_hinglish,
            lambda it: it.is_fiscal_year,
        ):
            if len(chosen) >= per_category:
                break
            for it in bucket:
                if it.id not in chosen_ids and predicate(it):
                    chosen.append(it)
                    chosen_ids.add(it.id)
                    break

        for it in bucket:
            if len(chosen) >= per_category:
                break
            if it.id not in chosen_ids:
                chosen.append(it)
                chosen_ids.add(it.id)

        selected.extend(chosen)
    return selected


def build_offline_benchmark_llm(
    items: list[BenchmarkItem],
) -> FakeLLMClient:
    """Deterministic offline LLM for testing the evaluation harness end-to-end.

    Simulates realistic single-shot baseline mistakes on ambiguous queries
    (picking the alternative interpretation) while supplying candidate variants
    to ClarifyEngine so the harness measures the full pipeline deterministically.
    """
    by_question: dict[str, BenchmarkItem] = {}
    for item in items:
        by_question[item.question.lower()] = item
        norm_q = normalize_hinglish(item.question).normalized_text.lower()
        by_question[norm_q] = item

    def _find_item(text: str) -> BenchmarkItem | None:
        low = text.lower()
        if low in by_question:
            return by_question[low]
        for q, item in by_question.items():
            if q in low:
                return item
        for item in items:
            if item.id.lower() in low:
                return item
        return None

    def _handler(prompt: str, sys_prompt: str, temp: float, json_mode: bool) -> dict[str, Any]:
        q_text = _extract_question(prompt)
        item = _find_item(q_text)

        if "Text-to-SQL assistant" in sys_prompt:
            # Single-shot baseline: guesses alt_sql on ambiguous items (~realistic ambiguity failure).
            if item is None or item.category == "unanswerable" or not item.gold_sql:
                return {
                    "can_answer": False,
                    "sql": "",
                    "reasoning": "Question cannot be answered from this schema.",
                }
            chosen = item.alt_sql if (item.category == "ambiguous" and item.alt_sql) else item.gold_sql
            return {
                "can_answer": True,
                "sql": chosen,
                "reasoning": f"Baseline SQL for {item.id}",
            }

        if "Candidate framing" in sys_prompt:
            if item is None or item.category == "unanswerable" or not item.gold_sql:
                return {"can_answer": False, "interpretation": "", "sql": ""}
            if item.category == "ambiguous" and item.alt_sql:
                if "standard_business" in sys_prompt:
                    return {
                        "can_answer": True,
                        "interpretation": item.clarification_choice or "Primary interpretation",
                        "sql": item.gold_sql,
                    }
                return {
                    "can_answer": True,
                    "interpretation": "Alternative interpretation",
                    "sql": item.alt_sql,
                }
            return {
                "can_answer": True,
                "interpretation": "Direct interpretation",
                "sql": item.gold_sql,
            }

        if "You detect ambiguity" in sys_prompt:
            if item and item.category == "ambiguous":
                return {
                    "is_ambiguous": True,
                    "ambiguity_type": item.ambiguity_type,
                    "reason": f"Ambiguous {item.ambiguity_type} in question.",
                    "clarifying_question": f"Clarify {item.ambiguity_type}?",
                }
            return {
                "is_ambiguous": False,
                "ambiguity_type": "none",
                "reason": "",
                "clarifying_question": "",
            }

        if "You rewrite ambiguous database questions" in sys_prompt:
            if item is not None:
                return {"rewritten_question": f"[{item.id}] {item.question} ({item.clarification_choice})"}
            return {"rewritten_question": q_text}

        if "You are a precise Text-to-SQL generator" in sys_prompt:
            if item and item.gold_sql:
                return {"can_answer": True, "sql": item.gold_sql, "reasoning": "Resolved SQL."}
            return {"can_answer": False, "sql": "", "reasoning": "Unanswerable."}

        if "You explain SQL query results" in sys_prompt:
            return {"summary": "Query executed successfully."}

        return {"can_answer": False, "sql": "", "reasoning": "Unsupported prompt."}

    return FakeLLMClient(handler=_handler)


def _gold_signature(
    gold_sql: str, executor: SafeExecutor, dialect: str
) -> str:
    res = executor.execute(gold_sql)
    return compute_result_signature(res, sql=res.sql, dialect=dialect)


def run_evaluation(
    *,
    items: list[BenchmarkItem],
    schema: DatabaseSchema,
    executor: SafeExecutor,
    llm: LLMClient,
    metadata_store: MetadataStore | None = None,
    max_rows: int = 200,
) -> dict[str, Any]:
    """Run baseline vs. ClarifyEngine on ``items`` and return real metrics."""
    counted_llm = llm if isinstance(llm, CountingLLMClient) else CountingLLMClient(llm)
    engine = ClarifyEngine(
        schema=schema,
        llm=counted_llm,
        executor=executor,
        max_rows=max_rows,
        metadata_store=metadata_store,
    )

    gold_sigs: dict[str, str] = {}
    for item in items:
        if item.gold_sql:
            gold_sigs[item.id] = _gold_signature(item.gold_sql, executor, schema.dialect)

    baseline_outcomes: list[tuple[BenchmarkItem, _EvalOutcome]] = []
    clarify_outcomes: list[tuple[BenchmarkItem, _EvalOutcome]] = []

    for item in items:
        # 1. Baseline (single shot, no clarification)
        c_before = counted_llm.call_count
        t0 = time.monotonic()
        b_res = run_baseline(
            item.question,
            schema=schema,
            llm=counted_llm,
            executor=executor,
            max_rows=max_rows,
        )
        b_ms = (time.monotonic() - t0) * 1000.0
        b_calls = counted_llm.call_count - c_before

        if item.category == "unanswerable":
            b_ok = b_res.status in ("unanswerable", "rejected")
        elif b_res.status == "ok":
            from app.safety.executor import ExecutionResult

            exec_obj = ExecutionResult(
                sql=b_res.validated_sql,
                columns=b_res.columns,
                rows=b_res.rows,
                row_count=b_res.row_count,
                truncated=b_res.truncated,
            )
            b_sig = compute_result_signature(exec_obj, sql=exec_obj.sql, dialect=schema.dialect)
            b_ok = b_sig == gold_sigs[item.id]
        else:
            b_ok = False

        baseline_outcomes.append(
            (item, _EvalOutcome(b_ok, False, b_res.status, b_ms, b_calls))
        )

        # 2. ClarifyEngine (Features A + B + C)
        c_before = counted_llm.call_count
        t0 = time.monotonic()
        c_res = engine.ask(item.question)
        asked_clar = c_res.status == "needs_clarification"

        if asked_clar and c_res.clarification and c_res.clarification.options:
            # Choose option matching gold_sql or clarification_choice
            chosen_opt = c_res.clarification.options[0]
            gold_sig = gold_sigs.get(item.id)
            if gold_sig:
                for opt in c_res.clarification.options:
                    opt_sig = compute_result_signature(
                        executor.execute(opt.sql), sql=opt.sql, dialect=schema.dialect
                    )
                    if opt_sig == gold_sig:
                        chosen_opt = opt
                        break
            c_res = engine.resolve_clarification(item.question, chosen_opt)

        c_ms = (time.monotonic() - t0) * 1000.0
        c_calls = counted_llm.call_count - c_before

        if item.category == "unanswerable":
            c_ok = c_res.status in ("unanswerable", "rejected")
        elif c_res.status == "answered" and c_res.execution is not None:
            c_sig = compute_result_signature(
                c_res.execution, sql=c_res.sql, dialect=schema.dialect
            )
            c_ok = c_sig == gold_sigs[item.id]
        else:
            c_ok = False

        clarify_outcomes.append(
            (item, _EvalOutcome(c_ok, asked_clar, c_res.status, c_ms, c_calls))
        )

    def _summarize(records: list[tuple[BenchmarkItem, _EvalOutcome]]) -> dict[str, Any]:
        total = len(records)
        correct = sum(1 for _, o in records if o.correct)
        by_cat: dict[str, float] = {}
        for cat in ("clear", "ambiguous", "unanswerable"):
            sub = [o for it, o in records if it.category == cat]
            by_cat[cat] = round(sum(o.correct for o in sub) / len(sub), 3) if sub else 0.0

        fy_sub = [o for it, o in records if it.is_fiscal_year]
        hing_sub = [o for it, o in records if it.is_hinglish]

        tp = sum(1 for it, o in records if it.category == "ambiguous" and o.asked_clarification)
        fp = sum(1 for it, o in records if it.category == "clear" and o.asked_clarification)
        fn = sum(1 for it, o in records if it.category == "ambiguous" and not o.asked_clarification)
        prec = tp / (tp + fp) if (tp + fp) else 0.0
        rec = tp / (tp + fn) if (tp + fn) else 0.0
        f1 = (2 * prec * rec / (prec + rec)) if (prec + rec) else 0.0

        return {
            "total": total,
            "correct": correct,
            "accuracy": round(correct / total, 3) if total else 0.0,
            "accuracy_by_category": by_cat,
            "fiscal_year_accuracy": round(sum(o.correct for o in fy_sub) / len(fy_sub), 3) if fy_sub else 0.0,
            "hinglish_accuracy": round(sum(o.correct for o in hing_sub) / len(hing_sub), 3) if hing_sub else 0.0,
            "ambiguity_precision": round(prec, 3),
            "ambiguity_recall": round(rec, 3),
            "ambiguity_f1": round(f1, 3),
            "avg_llm_calls": round(sum(o.llm_calls for _, o in records) / total, 2) if total else 0.0,
            "avg_latency_ms": round(sum(o.elapsed_ms for _, o in records) / total, 2) if total else 0.0,
        }

    return {
        "total_items": len(items),
        "baseline": _summarize(baseline_outcomes),
        "clarifysql": _summarize(clarify_outcomes),
    }


def main() -> None:
    """CLI entry point to run ClarifyBench-IN evaluation."""
    parser = argparse.ArgumentParser(description="Run ClarifyBench-IN evaluation.")
    parser.add_argument(
        "--mode",
        choices=["offline", "live"],
        default="offline",
        help="Use 'offline' FakeLLM harness or 'live' provider from .env.",
    )
    parser.add_argument(
        "--limit",
        type=int,
        default=0,
        help="Optional cap on number of benchmark questions (0 = all 40).",
    )
    parser.add_argument(
        "--per-category",
        type=int,
        default=0,
        help="Sample N items from each category (clear, ambiguous, unanswerable), including FY and Hinglish.",
    )
    parser.add_argument(
        "--benchmark",
        type=Path,
        default=DEFAULT_BENCHMARK_PATH,
        help="Path to ClarifyBench-IN JSON.",
    )
    args = parser.parse_args()

    suite = load_benchmark(args.benchmark)
    items = (
        sample_across_categories(suite.items, args.per_category)
        if args.per_category > 0
        else list(suite.items)
    )
    if args.limit > 0:
        items = items[: args.limit]

    settings: Settings = get_settings()
    if args.mode == "offline":
        db_path = Path("data/shop.db")
        if not db_path.exists():
            seed_database(db_path)
        db_url = f"sqlite:///{db_path.as_posix()}"
        llm: LLMClient = build_offline_benchmark_llm(items)
        meta_store = MetadataStore(Path("data/clarifysql_meta.db"))
    else:
        db_url = settings.db_url
        llm = create_llm_client(settings)
        meta_store = MetadataStore()

    schema = read_schema(db_url, sample_limit=3)
    executor = SafeExecutor(
        db_url,
        allowed_tables=schema.table_names,
        max_rows=settings.max_rows,
        query_timeout_s=settings.query_timeout_s,
    )
    report = run_evaluation(
        items=items,
        schema=schema,
        executor=executor,
        llm=llm,
        metadata_store=meta_store,
        max_rows=settings.max_rows,
    )
    report["mode"] = args.mode
    report["benchmark_review_status"] = suite.review_status
    print(json.dumps(report, indent=2))


if __name__ == "__main__":
    main()
