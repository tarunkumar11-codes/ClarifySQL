"""Tests for the FastAPI endpoints and offline UI demo handler."""

from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path
from typing import Any, get_type_hints

from fastapi import FastAPI, HTTPException
from fastapi.routing import APIRoute
from pydantic import BaseModel, ValidationError

from app.api import create_app
from app.config import Settings
from app.db.schema_reader import read_schema
from app.db.seed import seed_database
from app.engine import ClarifyEngine
from app.llm import FakeLLMClient
from app.safety import SafeExecutor
from app.storage import MetadataStore
from app.ui.streamlit_app import create_demo_llm


@dataclass
class _RouteResponse:
    status_code: int
    data: Any

    def json(self) -> Any:
        return self.data


class _RouterTestClient:
    """In-process FastAPI route dispatcher (no sockets or event loop needed)."""

    def __init__(self, app: FastAPI) -> None:
        self.app = app

    def _dispatch(
        self, method: str, path: str, payload: dict[str, Any] | None = None
    ) -> _RouteResponse:
        for route in self.app.routes:
            if isinstance(route, APIRoute) and route.path == path and method in route.methods:
                hints = get_type_hints(route.endpoint)
                kwargs: dict[str, Any] = {}
                for param_name, param_type in hints.items():
                    if param_name == "return":
                        continue
                    if isinstance(param_type, type) and issubclass(param_type, BaseModel):
                        try:
                            kwargs[param_name] = param_type.model_validate(payload or {})
                        except ValidationError as exc:
                            return _RouteResponse(422, {"detail": exc.errors()})
                try:
                    result = route.endpoint(**kwargs)
                except HTTPException as exc:
                    return _RouteResponse(exc.status_code, {"detail": exc.detail})
                if isinstance(result, BaseModel):
                    return _RouteResponse(200, result.model_dump(mode="json"))
                if isinstance(result, list):
                    return _RouteResponse(
                        200,
                        [
                            item.model_dump(mode="json")
                            if isinstance(item, BaseModel)
                            else item
                            for item in result
                        ],
                    )
                return _RouteResponse(200, result)
        raise AssertionError(f"Route not found: {method} {path}")

    def get(self, path: str) -> _RouteResponse:
        return self._dispatch("GET", path)

    def post(self, path: str, *, json: dict[str, Any]) -> _RouteResponse:
        return self._dispatch("POST", path, payload=json)


def _make_test_client(tmp_path: Path) -> _RouterTestClient:
    db_path = tmp_path / "shop.db"
    seed_database(db_path)
    db_url = f"sqlite:///{db_path.as_posix()}"
    cfg = Settings(_env_file=None, db_url=db_url, max_rows=50, query_timeout_s=5)
    schema = read_schema(db_url, sample_limit=2)
    executor = SafeExecutor.from_settings(cfg, allowed_tables=schema.table_names)
    meta_store = MetadataStore(tmp_path / "meta.db")
    app = create_app(
        settings=cfg,
        schema=schema,
        llm=create_demo_llm(),
        executor=executor,
        metadata_store=meta_store,
    )
    return _RouterTestClient(app)


def test_health_and_schema_endpoints(tmp_path: Path) -> None:
    client = _make_test_client(tmp_path)

    r_health = client.get("/health")
    assert r_health.status_code == 200
    body = r_health.json()
    assert body["status"] == "ok"
    assert "orders" in body["tables"]

    r_schema = client.get("/api/schema")
    assert r_schema.status_code == 200
    assert len(r_schema.json()["tables"]) == 5


def test_ask_and_clarify_flow(tmp_path: Path) -> None:
    client = _make_test_client(tmp_path)

    r_ask = client.post(
        "/api/ask",
        json={"question": "What are total sales?", "mode": "clarify"},
    )
    assert r_ask.status_code == 200
    ask_data = r_ask.json()
    assert ask_data["status"] == "needs_clarification"
    assert ask_data["session_id"]
    options = ask_data["clarification"]["options"]
    assert len(options) >= 2
    assert options[0]["preview"]["summary_text"]

    r_clarify = client.post(
        "/api/clarify",
        json={
            "session_id": ask_data["session_id"],
            "option_id": options[1]["option_id"],
        },
    )
    assert r_clarify.status_code == 200
    clar_data = r_clarify.json()
    assert clar_data["status"] == "answered"
    assert clar_data["execution"]["row_count"] >= 1
    assert clar_data["explanation"]

    # Reusing the same session_id after resolution returns 404.
    r_reuse = client.post(
        "/api/clarify",
        json={
            "session_id": ask_data["session_id"],
            "option_id": options[0]["option_id"],
        },
    )
    assert r_reuse.status_code == 404


def test_baseline_mode_and_validation_errors(tmp_path: Path) -> None:
    client = _make_test_client(tmp_path)

    r_base = client.post(
        "/api/ask",
        json={"question": "What are total sales?", "mode": "baseline"},
    )
    assert r_base.status_code == 200
    base_data = r_base.json()
    assert base_data["status"] == "answered"
    assert base_data["mode"] == "baseline"
    assert base_data["execution"]["row_count"] == 1

    r_empty = client.post("/api/ask", json={"question": "   ", "mode": "clarify"})
    assert r_empty.status_code == 422

    r_bad_opt = client.post(
        "/api/clarify",
        json={"session_id": "nonexistent", "option_id": "opt_1"},
    )
    assert r_bad_opt.status_code == 404


def test_demo_llm_runs_with_clarify_engine_for_clear_and_ambiguous(
    tmp_path: Path,
) -> None:
    db_path = tmp_path / "shop.db"
    seed_database(db_path)
    db_url = f"sqlite:///{db_path.as_posix()}"
    schema = read_schema(db_url, sample_limit=2)
    executor = SafeExecutor(db_url, allowed_tables=schema.table_names, max_rows=50)
    demo_llm: FakeLLMClient = create_demo_llm()
    engine = ClarifyEngine(schema=schema, llm=demo_llm, executor=executor)

    clear = engine.ask("Show monthly net sales")
    assert clear.status == "answered"
    assert clear.execution is not None
    assert clear.execution.row_count >= 2
    assert clear.visualization is not None
    assert clear.visualization.response_mode == "text_table_chart"
    assert clear.visualization.charts[0].chart_type == "line"

    er_resp = engine.ask("Show the database ER diagram")
    assert er_resp.status == "answered"
    assert er_resp.visualization is not None
    assert er_resp.visualization.response_mode == "text_diagram"
    assert er_resp.visualization.diagram is not None
    assert er_resp.visualization.diagram.diagram_type == "er"

    ambig = engine.ask("How many orders in Mumbai?")
    assert ambig.status == "needs_clarification"
    assert ambig.clarification is not None
    assert len(ambig.clarification.options) == 2

    fy_hinglish = engine.ask("FY 2025 ki total bikri kitna hai?")
    assert fy_hinglish.status == "needs_clarification"
    assert fy_hinglish.normalized_question is not None
    assert fy_hinglish.fiscal_year_ambiguity is True
    assert fy_hinglish.clarification is not None
    assert fy_hinglish.clarification.ambiguity_type == "fiscal_year"


def test_glossary_and_feedback_endpoints(tmp_path: Path) -> None:
    client = _make_test_client(tmp_path)

    r_gloss = client.get("/api/glossary")
    assert r_gloss.status_code == 200
    terms = {item["term"] for item in r_gloss.json()}
    assert {"gmv", "fy", "bikri", "munafa"}.issubset(terms)

    r_fb = client.post(
        "/api/feedback",
        json={
            "question": "What are total sales?",
            "chosen_option": "Net sales",
            "sql_executed": "SELECT SUM(net_amount) FROM orders LIMIT 50",
            "rating": 1,
            "comment": "Preview helped!",
        },
    )
    assert r_fb.status_code == 200
    assert r_fb.json()["status"] == "saved"

    r_stats = client.get("/api/feedback/stats")
    assert r_stats.status_code == 200
    assert r_stats.json() == {"total": 1, "positive": 1, "negative": 0}
