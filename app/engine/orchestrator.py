"""Orchestrator for ClarifySQL's execution-based clarification pipeline."""

from __future__ import annotations

from app.db.schema_reader import DatabaseSchema
from app.engine.ambiguity import build_clarification_prompt, judge_ambiguity
from app.engine.candidates import (
    DEFAULT_VARIANTS,
    CandidateVariant,
    generate_and_execute_candidates,
)
from app.engine.comparator import group_distinct_results
from app.engine.models import ClarificationOption, ClarificationPrompt, PipelineResponse
from app.engine.rewriter import explain_result, generate_final_sql, rewrite_question
from app.llm.client import LLMClient, LLMError
from app.safety.executor import SafeExecutor, SQLExecutionError
from app.safety.validator import SQLValidationError


class ClarifyEngine:
    """Coordinates candidate generation, result comparison, clarification, and execution."""

    def __init__(
        self,
        *,
        schema: DatabaseSchema,
        llm: LLMClient,
        executor: SafeExecutor,
        variants: tuple[CandidateVariant, ...] = DEFAULT_VARIANTS,
        max_rows: int = 200,
        preview_rows: int = 3,
    ) -> None:
        self.schema = schema
        self.llm = llm
        self.executor = executor
        self.variants = variants
        self.max_rows = max_rows
        self.preview_rows = preview_rows

    def ask(self, question: str) -> PipelineResponse:
        """Process a user question; return an answer or preview-backed clarifications."""
        batch = generate_and_execute_candidates(
            question,
            schema=self.schema,
            llm=self.llm,
            executor=self.executor,
            variants=self.variants,
            max_rows=self.max_rows,
        )

        if not batch.succeeded:
            if batch.rejected_errors and batch.unanswerable_count == 0:
                return PipelineResponse(
                    status="rejected",
                    original_question=question,
                    effective_question=question,
                    error="; ".join(batch.rejected_errors),
                )
            if batch.execution_errors and batch.unanswerable_count == 0:
                return PipelineResponse(
                    status="error",
                    original_question=question,
                    effective_question=question,
                    error="; ".join(batch.execution_errors),
                )
            return PipelineResponse(
                status="unanswerable",
                original_question=question,
                effective_question=question,
                error="Question cannot be answered from the available schema.",
            )

        distinct_groups = group_distinct_results(batch.succeeded)
        judgment = judge_ambiguity(
            question,
            schema=self.schema,
            distinct_groups=distinct_groups,
            llm=self.llm,
        )

        if len(distinct_groups) >= 2:
            clarification = build_clarification_prompt(
                distinct_groups,
                judgment,
                preview_rows=self.preview_rows,
            )
            detected_by = "both" if judgment.is_ambiguous else "result_disagreement"
            return PipelineResponse(
                status="needs_clarification",
                original_question=question,
                effective_question=question,
                clarification=clarification,
                ambiguity_detected_by=detected_by,
                candidate_count=len(batch.succeeded),
                distinct_result_count=len(distinct_groups),
            )

        rep = distinct_groups[0][0]
        explanation = explain_result(question, rep.execution, llm=self.llm)
        detected_by = "llm_judgment" if judgment.is_ambiguous else "none"
        return PipelineResponse(
            status="answered",
            original_question=question,
            effective_question=question,
            sql=rep.validated_sql,
            execution=rep.execution,
            explanation=explanation,
            ambiguity_detected_by=detected_by,
            candidate_count=len(batch.succeeded),
            distinct_result_count=1,
        )

    def resolve_clarification(
        self,
        original_question: str,
        chosen_option: ClarificationOption,
    ) -> PipelineResponse:
        """Rewrite the question from the user's choice, execute final SQL, and explain."""
        rewritten = rewrite_question(
            original_question, chosen_option, llm=self.llm
        )

        candidate_sql = ""
        try:
            final_out = generate_final_sql(
                rewritten,
                schema=self.schema,
                llm=self.llm,
                max_rows=self.max_rows,
            )
            if final_out.can_answer and final_out.sql.strip():
                candidate_sql = final_out.sql
            else:
                candidate_sql = chosen_option.sql
        except LLMError:
            candidate_sql = chosen_option.sql

        try:
            exec_res = self.executor.execute(candidate_sql)
        except SQLValidationError as exc:
            return PipelineResponse(
                status="rejected",
                original_question=original_question,
                effective_question=rewritten,
                sql=candidate_sql,
                error=str(exc),
            )
        except SQLExecutionError as exc:
            return PipelineResponse(
                status="error",
                original_question=original_question,
                effective_question=rewritten,
                sql=candidate_sql,
                error=str(exc),
            )

        explanation = explain_result(rewritten, exec_res, llm=self.llm)
        return PipelineResponse(
            status="answered",
            original_question=original_question,
            effective_question=rewritten,
            sql=exec_res.sql,
            execution=exec_res,
            explanation=explanation,
            ambiguity_detected_by="none",
            candidate_count=1,
            distinct_result_count=1,
        )

    def resolve_by_option_id(
        self,
        original_question: str,
        clarification: ClarificationPrompt,
        option_id: str,
    ) -> PipelineResponse:
        """Look up ``option_id`` in ``clarification`` and resolve it."""
        for opt in clarification.options:
            if opt.option_id == option_id:
                return self.resolve_clarification(original_question, opt)
        raise ValueError(f"Unknown clarification option_id: {option_id}")
