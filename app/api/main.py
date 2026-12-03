"""FastAPI application exposing ClarifySQL's ask and clarification endpoints."""

from __future__ import annotations

from collections import OrderedDict
from typing import Any, Literal
from uuid import uuid4

from fastapi import FastAPI, HTTPException
from pydantic import BaseModel, Field

from app.baseline import run_baseline
from app.config import Settings, get_settings
from app.db.schema_reader import DatabaseSchema, read_schema
from app.engine import ClarifyEngine, ClarificationPrompt, PipelineResponse
from app.llm import LLMClient, create_llm_client
from app.safety import SafeExecutor
from app.storage import GlossaryEntry, MetadataStore
from app.viz.charts import decide_visualization


class AskRequest(BaseModel):
    """Request body for ``POST /api/ask``."""

    question: str = Field(..., min_length=1, max_length=500)
    mode: Literal["clarify", "baseline"] = "clarify"


class ClarifyRequest(BaseModel):
    """Request body for ``POST /api/clarify``."""

    session_id: str = Field(..., min_length=1, max_length=100)
    option_id: str = Field(..., min_length=1, max_length=50)


class FeedbackRequest(BaseModel):
    """Request body for ``POST /api/feedback``."""

    question: str = Field(..., min_length=1, max_length=500)
    rewritten_question: str = Field(default="", max_length=500)
    chosen_option: str = Field(default="", max_length=200)
    sql_executed: str = Field(default="", max_length=2000)
    rating: Literal[-1, 1]
    comment: str = Field(default="", max_length=500)


class FeedbackResponse(BaseModel):
    """Response returned by ``POST /api/feedback``."""

    feedback_id: int
    status: str = "saved"


class AskResponse(PipelineResponse):
    """Response returned by ``POST /api/ask`` and ``POST /api/clarify``."""

    session_id: str | None = None
    mode: Literal["clarify", "baseline"] = "clarify"


class HealthResponse(BaseModel):
    """Health check payload."""

    status: str
    dialect: str
    tables: list[str]


class _PendingClarificationStore:
    """Bounded in-memory store mapping ``session_id`` to pending clarifications."""

    def __init__(self, max_entries: int = 500) -> None:
        self._max_entries = max_entries
        self._items: OrderedDict[str, tuple[str, ClarificationPrompt]] = OrderedDict()

    def put(self, original_question: str, prompt: ClarificationPrompt) -> str:
        session_id = uuid4().hex
        self._items[session_id] = (original_question, prompt)
        while len(self._items) > self._max_entries:
            self._items.popitem(last=False)
        return session_id

    def pop(self, session_id: str) -> tuple[str, ClarificationPrompt] | None:
        return self._items.pop(session_id, None)


def _baseline_to_pipeline(res: Any, schema: DatabaseSchema | None = None) -> AskResponse:
    status_map = {
        "ok": "answered",
        "unanswerable": "unanswerable",
        "rejected": "rejected",
        "error": "error",
    }
    exec_payload = None
    if res.status == "ok":
        from app.safety.executor import ExecutionResult

        exec_payload = ExecutionResult(
            sql=res.validated_sql,
            columns=res.columns,
            rows=res.rows,
            row_count=res.row_count,
            truncated=res.truncated,
        )
    viz = (
        decide_visualization(res.question, exec_payload, schema=schema)
        if res.status == "ok"
        else None
    )
    return AskResponse(
        status=status_map[res.status],
        original_question=res.question,
        effective_question=res.question,
        sql=res.validated_sql or res.raw_sql,
        execution=exec_payload,
        explanation=res.reasoning,
        visualization=viz,
        error=res.error,
        mode="baseline",
    )


def create_app(
    *,
    settings: Settings | None = None,
    schema: DatabaseSchema | None = None,
    llm: LLMClient | None = None,
    executor: SafeExecutor | None = None,
    metadata_store: MetadataStore | None = None,
) -> FastAPI:
    """Create and wire the FastAPI application.

    Optional arguments allow tests to inject a temporary SQLite schema,
    ``FakeLLMClient``, isolated ``SafeExecutor``, and isolated ``MetadataStore``.
    """
    cfg = settings or get_settings()
    db_schema = schema or read_schema(cfg.db_url, sample_limit=3)
    safe_exec = executor or SafeExecutor.from_settings(
        cfg, allowed_tables=db_schema.table_names
    )
    llm_client = llm or create_llm_client(cfg)
    meta_store = metadata_store or MetadataStore()
    engine = ClarifyEngine(
        schema=db_schema,
        llm=llm_client,
        executor=safe_exec,
        max_rows=cfg.max_rows,
        metadata_store=meta_store,
    )
    pending_store = _PendingClarificationStore()

    application = FastAPI(
        title="ClarifySQL API",
        description="Text-to-SQL with execution-based ambiguity detection and previews.",
        version="0.1.0",
    )

    @application.get("/health", response_model=HealthResponse)
    def health() -> HealthResponse:
        return HealthResponse(
            status="ok",
            dialect=db_schema.dialect,
            tables=db_schema.table_names,
        )

    @application.get("/api/schema", response_model=DatabaseSchema)
    def get_schema_info() -> DatabaseSchema:
        return db_schema

    @application.post("/api/ask", response_model=AskResponse)
    def ask_question(payload: AskRequest) -> AskResponse:
        question = payload.question.strip()
        if not question:
            raise HTTPException(status_code=422, detail="Question must not be empty.")

        if payload.mode == "baseline":
            try:
                base_res = run_baseline(
                    question,
                    schema=db_schema,
                    llm=llm_client,
                    executor=safe_exec,
                    max_rows=cfg.max_rows,
                )
            except ValueError as exc:
                raise HTTPException(status_code=400, detail=str(exc)) from exc
            return _baseline_to_pipeline(base_res, schema=db_schema)

        try:
            res = engine.ask(question)
        except ValueError as exc:
            raise HTTPException(status_code=400, detail=str(exc)) from exc

        session_id: str | None = None
        if res.status == "needs_clarification" and res.clarification is not None:
            session_id = pending_store.put(question, res.clarification)

        return AskResponse(
            **res.model_dump(),
            session_id=session_id,
            mode="clarify",
        )

    @application.post("/api/clarify", response_model=AskResponse)
    def clarify_question(payload: ClarifyRequest) -> AskResponse:
        pending = pending_store.pop(payload.session_id)
        if pending is None:
            raise HTTPException(
                status_code=404,
                detail="Clarification session not found or already resolved.",
            )
        original_question, clarification_prompt = pending
        try:
            res = engine.resolve_by_option_id(
                original_question, clarification_prompt, payload.option_id
            )
        except ValueError as exc:
            raise HTTPException(status_code=400, detail=str(exc)) from exc

        return AskResponse(**res.model_dump(), session_id=None, mode="clarify")

    @application.get("/api/glossary", response_model=list[GlossaryEntry])
    def list_glossary() -> list[GlossaryEntry]:
        return meta_store.list_terms()

    @application.post("/api/feedback", response_model=FeedbackResponse)
    def submit_feedback(payload: FeedbackRequest) -> FeedbackResponse:
        fb_id = meta_store.save_feedback(
            question=payload.question,
            rewritten_question=payload.rewritten_question,
            chosen_option=payload.chosen_option,
            sql_executed=payload.sql_executed,
            rating=payload.rating,
            comment=payload.comment,
        )
        return FeedbackResponse(feedback_id=fb_id)

    @application.get("/api/feedback/stats", response_model=dict[str, int])
    def get_feedback_stats() -> dict[str, int]:
        return meta_store.feedback_stats()

    return application


app = create_app()
