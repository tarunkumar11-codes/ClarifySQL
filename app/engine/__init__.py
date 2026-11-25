"""Core clarification and execution engine for ClarifySQL."""

from app.engine.ambiguity import build_clarification_prompt, build_preview, judge_ambiguity
from app.engine.candidates import (
    DEFAULT_VARIANTS,
    CandidateBatch,
    CandidateVariant,
    generate_and_execute_candidates,
)
from app.engine.comparator import compute_result_signature, group_distinct_results
from app.engine.models import (
    AmbiguityJudgment,
    CandidateExecution,
    CandidateSQLOutput,
    ClarificationOption,
    ClarificationPrompt,
    FinalSQLOutput,
    PipelineResponse,
    PreviewData,
    QueryRewriteOutput,
    ResultExplanationOutput,
)
from app.engine.orchestrator import ClarifyEngine
from app.engine.rewriter import explain_result, generate_final_sql, rewrite_question

__all__ = [
    "AmbiguityJudgment",
    "CandidateBatch",
    "CandidateExecution",
    "CandidateSQLOutput",
    "CandidateVariant",
    "ClarificationOption",
    "ClarificationPrompt",
    "ClarifyEngine",
    "DEFAULT_VARIANTS",
    "FinalSQLOutput",
    "PipelineResponse",
    "PreviewData",
    "QueryRewriteOutput",
    "ResultExplanationOutput",
    "build_clarification_prompt",
    "build_preview",
    "compute_result_signature",
    "explain_result",
    "generate_and_execute_candidates",
    "generate_final_sql",
    "group_distinct_results",
    "judge_ambiguity",
    "rewrite_question",
]
