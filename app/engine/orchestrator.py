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
from app.indian.fiscal_year import detect_fiscal_year_ambiguity
from app.indian.hinglish import normalize_hinglish
from app.llm.client import LLMClient, LLMError
from app.safety.executor import SafeExecutor, SQLExecutionError
from app.safety.validator import SQLValidationError
from app.storage.sqlite_store import MetadataStore
from app.viz.charts import decide_visualization
from app.viz.diagrams import select_diagram_for_question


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
        metadata_store: MetadataStore | None = None,
        enable_indian_layer: bool = True,
        use_llm_hinglish: bool = False,
    ) -> None:
        self.schema = schema
        self.llm = llm
        self.executor = executor
        self.variants = variants
        self.max_rows = max_rows
        self.preview_rows = preview_rows
        self.metadata_store = metadata_store
        self.enable_indian_layer = enable_indian_layer
        self.use_llm_hinglish = use_llm_hinglish

    def _lookup_glossary(self, text: str) -> tuple[list[str], str]:
        if self.metadata_store is None:
            return [], ""
        entries = self.metadata_store.lookup_terms(text)
        if not entries:
            return [], ""
        terms = [e.term for e in entries]
        hints = "\n".join(
            f"- {e.term}: {e.meaning}" + (f" (SQL hint: {e.sql_hint})" if e.sql_hint else "")
            for e in entries
        )
        return terms, hints

    def ask(self, question: str) -> PipelineResponse:
        """Process a user question; return an answer or preview-backed clarifications."""
        effective_q = question.strip()
        normalized_q: str | None = None
        if self.enable_indian_layer:
            norm = normalize_hinglish(
                question,
                llm=self.llm if self.use_llm_hinglish else None,
            )
            effective_q = norm.normalized_text
            if norm.is_hinglish or effective_q != question.strip():
                normalized_q = effective_q

        matched_glossary, glossary_hints = self._lookup_glossary(
            f"{question} {effective_q}"
        )
        fy_ambig = (
            detect_fiscal_year_ambiguity(effective_q)
            if self.enable_indian_layer
            else None
        )
        fy_hint = fy_ambig.to_prompt_hint() if fy_ambig is not None else ""

        # Fast-path pure diagram/architecture/ER requests with 0 LLM calls.
        diag = select_diagram_for_question(effective_q, schema=self.schema)
        if diag is not None:
            viz = decide_visualization(effective_q, None, schema=self.schema)
            return PipelineResponse(
                status="answered",
                original_question=question,
                effective_question=effective_q,
                explanation=f"Here is the {diag.title} generated from the verified system structure.",
                normalized_question=normalized_q,
                matched_glossary=matched_glossary,
                fiscal_year_ambiguity=fy_ambig is not None,
                visualization=viz,
            )

        batch = generate_and_execute_candidates(
            effective_q,
            schema=self.schema,
            llm=self.llm,
            executor=self.executor,
            variants=self.variants,
            max_rows=self.max_rows,
            glossary_hints=glossary_hints,
            fiscal_year_hint=fy_hint,
        )

        if not batch.succeeded:
            if batch.rejected_errors and batch.unanswerable_count == 0:
                return PipelineResponse(
                    status="rejected",
                    original_question=question,
                    effective_question=effective_q,
                    normalized_question=normalized_q,
                    matched_glossary=matched_glossary,
                    fiscal_year_ambiguity=fy_ambig is not None,
                    error="; ".join(batch.rejected_errors),
                )
            if batch.execution_errors and batch.unanswerable_count == 0:
                return PipelineResponse(
                    status="error",
                    original_question=question,
                    effective_question=effective_q,
                    normalized_question=normalized_q,
                    matched_glossary=matched_glossary,
                    fiscal_year_ambiguity=fy_ambig is not None,
                    error="; ".join(batch.execution_errors),
                )
            diag = select_diagram_for_question(effective_q, schema=self.schema)
            if diag is not None:
                viz = decide_visualization(effective_q, None, schema=self.schema)
                return PipelineResponse(
                    status="answered",
                    original_question=question,
                    effective_question=effective_q,
                    explanation=f"Here is the {diag.title} generated from the verified system structure.",
                    normalized_question=normalized_q,
                    matched_glossary=matched_glossary,
                    fiscal_year_ambiguity=fy_ambig is not None,
                    visualization=viz,
                )
            return PipelineResponse(
                status="unanswerable",
                original_question=question,
                effective_question=effective_q,
                normalized_question=normalized_q,
                matched_glossary=matched_glossary,
                fiscal_year_ambiguity=fy_ambig is not None,
                error="Question cannot be answered from the available schema.",
            )

        distinct_groups = group_distinct_results(batch.succeeded)

        if len(distinct_groups) >= 2:
            judgment = judge_ambiguity(
                effective_q,
                schema=self.schema,
                distinct_groups=distinct_groups,
                llm=self.llm,
                fiscal_year_ambiguity=fy_ambig,
            )
            clarification = build_clarification_prompt(
                distinct_groups,
                judgment,
                preview_rows=self.preview_rows,
            )
            detected_by = "both" if judgment.is_ambiguous else "result_disagreement"
            return PipelineResponse(
                status="needs_clarification",
                original_question=question,
                effective_question=effective_q,
                clarification=clarification,
                ambiguity_detected_by=detected_by,
                candidate_count=len(batch.succeeded),
                distinct_result_count=len(distinct_groups),
                normalized_question=normalized_q,
                matched_glossary=matched_glossary,
                fiscal_year_ambiguity=fy_ambig is not None,
            )

        rep = distinct_groups[0][0]
        explanation = explain_result(effective_q, rep.execution, llm=self.llm)
        viz = decide_visualization(effective_q, rep.execution, schema=self.schema)
        return PipelineResponse(
            status="answered",
            original_question=question,
            effective_question=effective_q,
            sql=rep.validated_sql,
            execution=rep.execution,
            explanation=explanation,
            ambiguity_detected_by="none",
            candidate_count=len(batch.succeeded),
            distinct_result_count=1,
            normalized_question=normalized_q,
            matched_glossary=matched_glossary,
            fiscal_year_ambiguity=fy_ambig is not None,
            visualization=viz,
        )

    def resolve_clarification(
        self,
        original_question: str,
        chosen_option: ClarificationOption,
    ) -> PipelineResponse:
        """Rewrite the question from the user's choice, execute final SQL, and explain."""
        base_q = original_question
        normalized_q: str | None = None
        if self.enable_indian_layer:
            norm = normalize_hinglish(original_question)
            if norm.is_hinglish or norm.normalized_text != original_question.strip():
                base_q = norm.normalized_text
                normalized_q = base_q

        matched_glossary, _ = self._lookup_glossary(
            f"{original_question} {base_q}"
        )
        rewritten = f"{base_q} ({chosen_option.description})"
        candidate_sql = chosen_option.sql

        try:
            exec_res = self.executor.execute(candidate_sql)
        except SQLValidationError as exc:
            return PipelineResponse(
                status="rejected",
                original_question=original_question,
                effective_question=rewritten,
                sql=candidate_sql,
                normalized_question=normalized_q,
                matched_glossary=matched_glossary,
                error=str(exc),
            )
        except SQLExecutionError as exc:
            return PipelineResponse(
                status="error",
                original_question=original_question,
                effective_question=rewritten,
                sql=candidate_sql,
                normalized_question=normalized_q,
                matched_glossary=matched_glossary,
                error=str(exc),
            )

        explanation = explain_result(rewritten, exec_res, llm=self.llm)
        viz = decide_visualization(rewritten, exec_res, schema=self.schema)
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
            normalized_question=normalized_q,
            matched_glossary=matched_glossary,
            visualization=viz,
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
