"""Pydantic models for the ClarifySQL clarification and execution engine."""

from __future__ import annotations

from typing import Any, Literal

from pydantic import BaseModel, Field

from app.safety.executor import ExecutionResult
from app.viz.charts import VisualizationDecision


class CandidateSQLOutput(BaseModel):
    """Structured LLM response for one candidate SQL generation attempt."""

    can_answer: bool
    interpretation: str = ""
    sql: str = ""


class CandidateExecution(BaseModel):
    """A validated, executed candidate SQL and its canonical result signature."""

    variant_name: str
    interpretation: str
    raw_sql: str
    validated_sql: str
    execution: ExecutionResult
    result_signature: str


class AmbiguityJudgment(BaseModel):
    """Structured LLM judgment on whether a question is ambiguous or unanswerable."""

    is_ambiguous: bool
    ambiguity_type: Literal[
        "none",
        "metric",
        "time_window",
        "entity_scope",
        "status_filter",
        "fiscal_year",
        "unanswerable",
        "other",
    ] = "none"
    reason: str = ""
    clarifying_question: str = ""


class PreviewData(BaseModel):
    """Small live result preview attached to each clarification option (Feature B)."""

    columns: list[str] = Field(default_factory=list)
    sample_rows: list[dict[str, Any]] = Field(default_factory=list)
    total_rows: int = 0
    truncated: bool = False
    summary_text: str = ""


class ClarificationOption(BaseModel):
    """One selectable interpretation option with its live query preview."""

    option_id: str
    label: str
    description: str
    sql: str
    preview: PreviewData


class ClarificationPrompt(BaseModel):
    """Clarification prompt presented to the user when ambiguity is detected."""

    question: str
    ambiguity_type: str
    reason: str
    options: list[ClarificationOption] = Field(default_factory=list)


class QueryRewriteOutput(BaseModel):
    """Structured LLM output for rewriting a question after clarification."""

    rewritten_question: str


class FinalSQLOutput(BaseModel):
    """Structured LLM output for final SQL generation on a clarified question."""

    can_answer: bool
    sql: str = ""
    reasoning: str = ""


class ResultExplanationOutput(BaseModel):
    """Structured LLM output for a plain-English summary of query results."""

    summary: str


class PipelineResponse(BaseModel):
    """Unified output returned by ``ClarifyEngine.ask`` and ``resolve_clarification``."""

    status: Literal[
        "answered",
        "needs_clarification",
        "unanswerable",
        "rejected",
        "error",
    ]
    original_question: str
    effective_question: str
    sql: str = ""
    execution: ExecutionResult | None = None
    explanation: str = ""
    clarification: ClarificationPrompt | None = None
    ambiguity_detected_by: Literal[
        "none", "result_disagreement", "llm_judgment", "both"
    ] = "none"
    candidate_count: int = 0
    distinct_result_count: int = 0
    normalized_question: str | None = None
    matched_glossary: list[str] = Field(default_factory=list)
    fiscal_year_ambiguity: bool = False
    visualization: VisualizationDecision | None = None
    error: str | None = None
