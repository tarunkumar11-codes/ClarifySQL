# CLARIFYSQL — COMPLETE PROJECT TECHNICAL DOCUMENTATION AND REPORT WRITING CONTEXT

> **Audit Basis:** Inspected directly from the `c:\Users\user\clarifysql` repository on `2026-12-01` (source code, configuration files, test suite, evaluation dataset, and attached `.docx` files). No secrets or `.env` values are included. No live LLM API calls were executed during this audit.

---

## 1. Project Overview

- **Project Title:** ClarifySQL: Execution-Based Ambiguity Detection and Preview Clarification for Safe Text-to-SQL
- **Domain:** Natural Language Interfaces to Databases (NLIDB / Text-to-SQL) for Indian e-commerce analytics.
- **Core Idea:** Standard single-shot Text-to-SQL systems translate an ambiguous business question (e.g., *"What are total sales?"* or *"FY 2025 ki total bikri kitna hai?"*) into a single guessed SQL query. ClarifySQL instead generates **three candidate SQL variants**, validates and executes each safely in read-only mode, hashes their canonical result sets to detect **execution disagreement** (**Feature A**), presents **outcome-grounded live previews** so non-technical users choose by inspecting verified rows (**Feature B**), and applies an **Indian Context Layer** (**Feature C**) supporting April–March Fiscal Years, Hinglish normalization, a business glossary, and INR (`₹` / `L` / `Cr`) formatting.
- **Interfaces:** Interactive Streamlit chat web UI (`app/ui/streamlit_app.py`) and FastAPI REST backend (`app/api/main.py`).

---

## 2. Problem Definition and Objectives

### 2.1 Problems Addressed
1. **Silent Ambiguity in Single-Shot Text-to-SQL:** Business terms such as *"sales"*, *"revenue"*, *"Mumbai orders"*, or *"2025"* map to multiple valid columns (`gross_amount` vs. `net_amount`), joins (`customers.city` vs. `orders.shipping_city`), status filters, or date windows. Single-shot pipelines guess one SQL silently and present potentially wrong numbers.
2. **Unreliable Textual Self-Reflection:** Asking an LLM in text *"is this question ambiguous?"* often misses real semantic differences or falsely flags syntactically different queries (e.g., different column aliases or join order) that return identical data.
3. **Lack of Indian Business Localization:** Generic Text-to-SQL tools do not treat Indian Fiscal Years (April 1–March 31) as a first-class ambiguity against Calendar Years (January 1–December 31), fail on Hinglish queries (*"pichle saal ki bikri"*, *"2 lakh"*), and format amounts in Western millions instead of Indian `2-2-3` lakh/crore grouping.
4. **SQL Injection and Prompt Injection Exposure:** Executing raw LLM-generated SQL without AST validation, table allow-lists, read-only database isolation, row caps, timeouts, and untrusted-input tags risks data modification or unauthorized schema leakage.

### 2.2 Project Objectives
1. Implement **Feature A** (`app/engine/candidates.py`, `comparator.py`): generate 3 candidate SQLs, execute them safely, and compare SHA-256 canonical result signatures.
2. Implement **Feature B** (`app/engine/ambiguity.py`, `rewriter.py`, `orchestrator.py`): attach live bounded `PreviewData` to each distinct option, rewrite the chosen interpretation, execute final SQL, and explain results in plain English.
3. Implement **Feature C** (`app/indian/`, `app/storage/sqlite_store.py`): April–March `fiscal_year` detection, guarded Hinglish + lakh/crore normalization, isolated SQLite business glossary + feedback store, and INR formatting.
4. Enforce defense-in-depth SQL security (`app/safety/validator.py`, `executor.py`).
5. Deliver a FastAPI backend, Streamlit UI with automatic Plotly charts (`app/viz/charts.py`), an offline automated test suite (`tests/`), and a 40-question evaluation harness (`eval/`).

---

## 3. Existing System and Proposed System

| Dimension | Existing / Single-Shot Baseline (`app/baseline/text_to_sql.py`) | Proposed System (`ClarifyEngine` in `app/engine/orchestrator.py`) |
|---|---|---|
| **LLM Strategy** | 1 structured LLM call (`temperature=0.0`) | 3 candidate calls (`t=0.0, 0.3, 0.5`) + ambiguity judge + (if ambiguous) rewrite + final SQL + explanation |
| **Ambiguity Handling** | None; guesses one SQL silently | Execution signature comparison + LLM judgment |
| **User Feedback Before Execution** | None | Live outcome previews (`summary_text` + up to 3 sample rows) |
| **Indian Context** | None | Hinglish normalizer, glossary hints, April–March FY detector, INR `₹`/`L`/`Cr` formatting |
| **SQL Safety** | `sqlglot` + `SafeExecutor` (shared) | `sqlglot` + `SafeExecutor` + `<untrusted_*>` delimiters |
| **Visualization & Feedback** | Raw rows/reasoning only in API | Auto Plotly charts + INR DataFrame + 👍/👎 SQLite feedback |

---

## 4. Literature Review and Comparative Analysis

From `docs/REFERENCES.md`, ClarifySQL takes conceptual inspiration from five research directions (no external repository code was copied):
1. **AmbiSQL** *[UNVERIFIED CITATION]* — Interactive ambiguity detection and clarification for natural-language-to-SQL parsing.
2. **Disambiguate-then-Parse** *[UNVERIFIED CITATION]* — Two-stage paradigm resolving user intent before generating final executable SQL.
3. **PleaSQLarify** *[UNVERIFIED CITATION]* — User-facing clarification dialogue and option presentation for underspecified database queries.
4. **AmbiQT** *[UNVERIFIED CITATION]* — Benchmark and study of ambiguous Text-to-SQL queries having multiple valid SQL interpretations.
5. **CoSQL** *[UNVERIFIED CITATION]* — Conversational Text-to-SQL with interactive system clarification for ambiguous or unanswerable queries.

> **Audit Note:** Neither `docs/REFERENCES.md` nor the codebase contains verified authors, publication years, venues, DOIs, or URLs for these five papers. Any bibliographic citation details must be verified before final thesis submission.

---

## 5. Feasibility Study

- **Technical Feasibility:** Built on Python `3.12.10` with mature open-source packages (`FastAPI`, `Pydantic v2`, `SQLAlchemy`, `sqlglot`, `SQLite`, `Streamlit`, `Plotly`, `tenacity`, `pytest`). `FakeLLMClient` shares `BaseStructuredLLM` so the entire pipeline is testable offline.
- **Economic Feasibility:** Zero software licensing cost (all open-source dependencies). Runs on a student laptop (`Windows 11, 16 GB RAM, NVIDIA MX450 2 GB VRAM`). Supports free-tier cloud APIs (e.g., Gemini free tier) or local Ollama; free-tier rate limits/quotas are subject to provider changes.
- **Operational Feasibility:** Designed for non-technical users via plain-English option labels, grounded numeric previews, automatic charts, Baseline comparison toggle, and an Offline Demo Mode for reliable presentations without internet/API dependence.

---

## 6. Complete Technology Stack

Verified directly from `requirements.txt`, `requirements-lock.txt`, `requirements-optional.txt`, `Dockerfile`, and `app/` imports:

| Technology / Library | Version (`requirements-lock.txt`) | Status | Purpose & Actual Implementation |
|---|---|---|---|
| **Python** | `3.12.10` (observed via `pytest`) | Implemented | Core runtime, dataclasses, type hints, `sqlite3` URI connections, regexes. |
| **FastAPI** | `0.165.0` | Implemented | REST API (`app/api/main.py`) with 7 endpoints, Pydantic request/response schemas, OpenAPI `/docs`. |
| **Uvicorn** | `0.54.0` | Implemented | ASGI server (`uvicorn app.api.main:app --reload`). |
| **Pydantic** | `2.14.4` | Implemented | Structured LLM output schemas, DB schema models, API payloads, `SecretStr` key masking. |
| **pydantic-settings** | `2.16.3` | Implemented | Loads `.env` into cached `Settings` (`app/config.py`). |
| **SQLAlchemy** | `2.1.9` | Implemented | `inspect(engine)` & dialect identifier quoting in `app/db/schema_reader.py`; PostgreSQL execution path in `app/safety/executor.py` (untested live). |
| **sqlglot** | `30.33.0` | Implemented | Tokenization + AST safety validation (`app/safety/validator.py`) and `ORDER BY` detection (`app/engine/comparator.py`). |
| **SQLite (`sqlite3`)** | Built-in Python stdlib | Implemented | Read-only analytics DB (`data/shop.db` via `file:...?mode=ro`) + writable metadata DB (`data/clarifysql_meta.db`). |
| **Streamlit** | `1.67.0` | Implemented | Chat web UI (`app/ui/streamlit_app.py`) with sidebar controls, preview cards, tables, charts, feedback. |
| **Plotly** | `7.1.0` | Implemented | `plotly.express` line, bar, and scatter charts (`app/viz/charts.py`). |
| **Pandas** | `3.1.1` | Implemented | DataFrame rendering, numeric dtype checks (`charts.py`), INR table formatting (`streamlit_app.py`). |
| **requests** | `2.34.2` | Implemented | Direct HTTP `POST` calls to Gemini, OpenAI, and Ollama (`app/llm/client.py`). |
| **tenacity** | `9.1.4` | Implemented | Exponential backoff retries (`max_attempts=3`) on `TransientLLMError`. |
| **python-dotenv** | `1.2.4` | Implemented | `.env` environment file support. |
| **pytest** | `9.2.0` | Implemented | Offline automated test runner (72 tests across 10 files). |
| **Docker** | `python:3.12-slim` (`Dockerfile`) | Implemented | Non-root container (`appuser`), seeds `data/shop.db`, runs Streamlit on port `8501`. |
| **google-genai** | `3.6.1` | **Installed, Unused in code** | Listed in `requirements.txt` & `requirements-lock.txt`, but `app/llm/client.py` calls Gemini REST API via `requests.post`, not `google.genai`. |
| **chromadb** | *Not in lockfile* | **Optional / Unimplemented** | Listed in `requirements-optional.txt` only; zero imports or usages anywhere in `app/`, `eval/`, or `tests/`. |
| **sentence-transformers** | *Not in lockfile* | **Optional / Unimplemented** | Listed in `requirements-optional.txt` only; zero imports or usages anywhere in `app/`, `eval/`, or `tests/`. |
| **python-docx** | `1.2.0` | Report tooling only | Installed in `.venv` for generating `report/*.docx`; not part of the ClarifySQL application runtime. |

---

## 7. System Requirements

- **Verified Development Hardware (from project context):** Windows 11, 16 GB RAM, NVIDIA MX450 (2 GB VRAM).
- **Software Requirements:**
  - Python `3.12+` (`3.12.10` verified)
  - Virtual environment (`.venv`) with dependencies from `requirements.txt` / `requirements-lock.txt`
  - Optional: Docker Desktop (for containerized execution) and an API key (`GEMINI_API_KEY` or `OPENAI_API_KEY`) or local Ollama server for live LLM mode (Offline Demo Mode requires no external API).

---

## 8. Project Directory Structure

```text
clarifysql/
├── .dockerignore                  # Excludes .venv, .env, *.db, tests, docs, report from Docker build
├── .env.example                   # Template for LLM_PROVIDER, GEMINI_API_KEY, GEMINI_MODEL, OPENAI_API_KEY, OLLAMA_MODEL
├── .gitignore                     # Ignores .venv/, .env, *.db, *.sqlite, __pycache__/, .pytest_cache/, chroma_db/
├── Dockerfile                     # Non-root python:3.12-slim image; seeds shop.db; runs Streamlit on 8501
├── pytest.ini                     # Sets pythonpath = . and testpaths = tests
├── README.md                      # Architecture overview, quickstart, eval & Docker commands
├── requirements.txt               # Direct dependencies (13 packages)
├── requirements-lock.txt          # Pinned pip freeze (64 packages)
├── requirements-optional.txt      # Optional planned packages (chromadb, sentence-transformers) - unused
├── app/
│   ├── __init__.py
│   ├── config.py                  # Pydantic BaseSettings + SecretStr + get_settings()
│   ├── api/
│   │   ├── __init__.py
│   │   └── main.py                # FastAPI create_app(), _PendingClarificationStore, 7 endpoints
│   ├── baseline/
│   │   ├── __init__.py
│   │   └── text_to_sql.py         # Single-shot run_baseline() comparison pipeline
│   ├── db/
│   │   ├── __init__.py
│   │   ├── schema_reader.py       # SQLAlchemy inspect() reader + <untrusted_db_samples> formatting
│   │   └── seed.py                # Deterministic synthetic Indian e-commerce DB seeder (data/shop.db)
│   ├── engine/
│   │   ├── __init__.py
│   │   ├── ambiguity.py           # judge_ambiguity(), build_preview(), build_clarification_prompt()
│   │   ├── candidates.py          # 3 CandidateVariants + generate_and_execute_candidates()
│   │   ├── comparator.py          # compute_result_signature() (SHA-256) & group_distinct_results()
│   │   ├── models.py              # Pydantic v2 contracts (PipelineResponse, ClarificationPrompt, etc.)
│   │   ├── orchestrator.py        # ClarifyEngine (ask, resolve_clarification, resolve_by_option_id)
│   │   └── rewriter.py            # rewrite_question(), generate_final_sql(), explain_result()
│   ├── indian/
│   │   ├── __init__.py
│   │   ├── fiscal_year.py         # April–March Indian FY vs Calendar Year ambiguity detector
│   │   ├── formatting.py          # 2-2-3 Indian number grouping, ₹, L/Cr compact formatting
│   │   └── hinglish.py            # Marker-guarded Hinglish & lakh/crore normalizer
│   ├── llm/
│   │   ├── __init__.py
│   │   ├── client.py              # LLMClient protocol, BaseStructuredLLM, ProviderLLMClient, CountingLLMClient
│   │   └── fake.py                # FakeLLMClient (queue & handler modes) inheriting BaseStructuredLLM
│   ├── safety/
│   │   ├── __init__.py
│   │   ├── executor.py            # SafeExecutor (SQLite mode=ro + progress handler timeout; Postgres RO)
│   │   └── validator.py           # validate_sql() using sqlglot tokenization & AST traversal
│   ├── storage/
│   │   ├── __init__.py
│   │   └── sqlite_store.py        # MetadataStore managing glossary & feedback in data/clarifysql_meta.db
│   ├── ui/
│   │   ├── __init__.py
│   │   └── streamlit_app.py       # Streamlit chat UI, Offline Demo Mode (create_demo_llm), INR table display
│   └── viz/
│       ├── __init__.py
│       └── charts.py              # Deterministic Plotly build_chart() selector
├── data/
│   ├── .gitkeep
│   ├── shop.db                    # Seeded synthetic SQLite analytics DB (gitignored)
│   └── clarifysql_meta.db         # Isolated SQLite glossary & feedback DB (gitignored)
├── docs/
│   ├── ClarifySQL_Project_Summary_and_Viva_Guide.pdf  # Local study guide PDF (untracked)
│   ├── REFERENCES.md              # Conceptual research inspirations (marked for citation verification)
│   └── VIVA_NOTES.md              # Milestone-by-milestone design rationale, viva Q&A, limitations
├── eval/
│   ├── __init__.py
│   ├── clarifybench_in.json       # 40-question draft benchmark (all marked review_status: "unreviewed")
│   └── run_eval.py                # Baseline vs ClarifyEngine evaluator (--mode offline/live, --per-category)
├── report/                        # Incomplete JECRC report files & helper scripts (do not modify in audit)
└── tests/                         # 10 pytest test files (72 offline tests total)
```

---

## 9. System Architecture

ClarifySQL uses a modular layered architecture:
1. **Presentation / Interface Layer:** `app/ui/streamlit_app.py` (direct in-process `ClarifyEngine` + `run_baseline`) and `app/api/main.py` (FastAPI REST endpoints with `_PendingClarificationStore`).
2. **Indian Context Layer (Feature C):** `app/indian/` (`hinglish.py`, `fiscal_year.py`, `formatting.py`) + `app/storage/sqlite_store.py` (`MetadataStore` glossary lookup).
3. **Clarification Engine (Features A & B):** `app/engine/` (`candidates.py` -> `comparator.py` -> `ambiguity.py` -> `rewriter.py`, coordinated by `ClarifyEngine` in `orchestrator.py`).
4. **LLM Abstraction Layer:** `app/llm/client.py` (`ProviderLLMClient`, `CountingLLMClient`) and `app/llm/fake.py` (`FakeLLMClient`) sharing `BaseStructuredLLM`.
5. **SQL Safety & Execution Layer:** `app/safety/validator.py` (`sqlglot` AST) + `app/safety/executor.py` (`SafeExecutor` with `mode=ro` + timeout).
6. **Data & Visualization Layer:** `app/db/schema_reader.py`, `app/db/seed.py`, `data/shop.db`, `data/clarifysql_meta.db`, `app/viz/charts.py`.

```mermaid
flowchart TB
    UI["Streamlit UI / FastAPI Client"] --> ENG["ClarifyEngine (orchestrator.py)"]
    ENG --> HING["Hinglish Normalizer (hinglish.py)"]
    ENG --> META["MetadataStore (clarifysql_meta.db)"]
    ENG --> FY["Fiscal Year Detector (fiscal_year.py)"]
    SCH["Schema Reader (schema_reader.py)"] --> CAND["Candidate Generator - 3 Variants (candidates.py)"]
    HING --> CAND
    META --> CAND
    FY --> CAND
    CAND --> LLM["LLMClient: Provider / Fake / Counting"]
    CAND --> VAL["sqlglot Validator (validator.py)"]
    VAL --> EXEC["SafeExecutor mode=ro + Timeout (executor.py)"]
    EXEC --> DB[("data/shop.db (Read-Only)")]
    EXEC --> CMP["Result Signature Comparator (comparator.py)"]
    CMP --> AMB["Ambiguity Judge & Preview Builder (ambiguity.py)"]
    AMB --> RW["Query Rewriter & Explainer (rewriter.py)"]
    RW --> VIZ["Plotly Chart Builder (charts.py) & INR Formatter"]
    VIZ --> UI
    UI --> META
```

---

## 10. Detailed Module Descriptions

- **`app/config.py`:** Defines `Settings(BaseSettings)` reading `.env` (case-insensitive, `extra="ignore"`). Blank strings for keys/models are coerced to `None` via `@field_validator(..., mode="before")`. `require_llm_config()` validates provider credentials lazily on first LLM call. `get_settings()` is `@lru_cache`-memoized.
- **`app/db/seed.py`:** Seeds `data/shop.db` deterministically (`random.Random(42)`). Intentionally inserts ~20% orders where `orders.shipping_city != customers.city`, 5 order statuses, both `gross_amount` and `net_amount`, and late-March boundary orders (`2025-03-29`..`31`) delivered in April (`>= 2025-04-01`) to create real April–March FY vs. Calendar Year differences.
- **`app/db/schema_reader.py`:** `read_schema(db_url, sample_limit=3, include_tables=None)` inspects tables/columns/PKs/FKs via SQLAlchemy `inspect()` and fetches `DISTINCT` non-null samples using dialect-quoted identifiers (`engine.dialect.identifier_preparer`). `DatabaseSchema.to_prompt_text()` wraps sample values in `<untrusted_db_samples>...</untrusted_db_samples>`.
- **`app/llm/client.py` & `fake.py`:** `BaseStructuredLLM` implements `generate_text()` and `generate_structured()` with `tenacity` retries (`stop_after_attempt(3)`, `wait_exponential(multiplier=retry_wait_s, min=0, max=8)` on `TransientLLMError`), markdown ```` ```json ```` fence stripping, and Pydantic `model_validate_json()`. `ProviderLLMClient` routes to Gemini (`x-goog-api-key` header, strips `models/` prefix), OpenAI (`Authorization: Bearer`), or Ollama (`/api/chat`), scrubbing secrets in `_safe_error_detail()`. `CountingLLMClient` increments `call_count` inside `_complete_raw()` so every attempt including retries is counted.
- **`app/safety/validator.py` & `executor.py`:** `validate_sql()` runs `_check_tokens()`, `sqlglot.parse()`, `_check_ast_safety()`, and `_enforce_limit()`, returning normalized SQL. `SafeExecutor.execute()` validates first, then runs `_execute_sqlite_ro()` (`file:...?mode=ro` URI + `conn.set_progress_handler(_check_deadline, 10_000)` + `fetchmany(max_rows + 1)`) or `_execute_postgresql_ro()` (`SET TRANSACTION READ ONLY` + `SET LOCAL statement_timeout`).
- **`app/baseline/text_to_sql.py`:** `run_baseline()` performs 1 `generate_structured()` call (`BaselineSQLOutput`, `t=0.0`), wraps the question in `<untrusted_user_question>`, executes via `SafeExecutor`, and returns `BaselineResult`.
- **`app/engine/`:**
  - `candidates.py`: Runs `DEFAULT_VARIANTS` (`standard_business` t=0.0, `broad_inclusive` t=0.3, `alternative_scope` t=0.5). Each valid SQL is executed and fingerprinted.
  - `comparator.py`: `compute_result_signature()` normalizes cell values (rounds floats to 2 decimals, converts `.0` floats to `int`, strips strings), drops column alias names, sorts rows if `_has_order_by()` is False, and returns a SHA-256 hex digest.
  - `ambiguity.py`: `judge_ambiguity()` calls the LLM (`AmbiguityJudgment`) and promotes `none`/`other`/`time_window` to `fiscal_year` when `fiscal_year_ambiguity` is present and `len(distinct_groups) >= 2`. `build_preview()` formats scalar INR values using `format_inr_compact()` or builds `"Showing X of Y rows"`. `build_clarification_prompt()` creates up to `max_options=4` `ClarificationOption` cards.
  - `rewriter.py`: `rewrite_question()` merges original question + chosen option; `generate_final_sql()` generates `FinalSQLOutput` (falling back to `chosen_option.sql` on `LLMError` or empty SQL); `explain_result()` generates a plain-English summary grounded in `<untrusted_db_rows>` and `<untrusted_inr_formatted>`, with deterministic fallback on `LLMError`.
  - `orchestrator.py`: `ClarifyEngine` orchestrates `ask()`, `resolve_clarification()`, and `resolve_by_option_id()`.
- **`app/indian/`:**
  - `hinglish.py`: `_expand_lakh_crore_numbers()` converts `2 lakh` -> `200000`, `1.5 crore` -> `15000000`. `detect_hinglish()` checks `_STRONG_HINGLISH_MARKERS` before applying `_PHRASE_REPLACEMENTS` and `_WORD_REPLACEMENTS` (protecting English sentences like `"Show top products to me"`). Optional `llm` refinement (`use_llm_hinglish=False` by default in `ClarifyEngine`).
  - `fiscal_year.py`: `detect_fiscal_year_ambiguity()` ignores explicit spans (`FY 2024-25`, `April ... March`, `calendar year`) and flags short FY (`FY25`), quarters (`Q1 2025`), relative phrases (`last year`, `this year`), and bare 4-digit years (`2025` -> 3 windows: FY 2024–25, Calendar 2025, FY 2025–26).
  - `formatting.py`: `is_currency_column()`, `format_indian_number()` (2-2-3 grouping), `format_inr()` (`₹12,34,567.50`), `format_inr_compact()` (`₹2.50 L`, `₹1.50 Cr`).
- **`app/storage/sqlite_store.py`:** `MetadataStore` initializes `data/clarifysql_meta.db` (`glossary` and `feedback` tables), seeds 7 default terms (`gmv`, `net revenue`, `aov`, `fy`, `rto`, `munafa`, `bikri`), performs regex word-boundary glossary lookup, and stores `+1`/`-1` feedback.
- **`app/viz/charts.py`:** `build_chart(execution)` returns `None` for `< 2` rows or no numeric columns; `px.line` when first non-numeric column matches date/month/fy/ISO pattern; `px.bar` (top 15 rows) for categorical + numeric; `px.scatter` when `>= 2` numeric columns exist and no non-numeric columns exist.

---

## 11. Complete Application Workflow

1. **Input & Context Extraction:** User submits a question via Streamlit or `POST /api/ask`.
2. **Feature C Pre-processing:** `ClarifyEngine.ask()` runs `normalize_hinglish()`, `MetadataStore.lookup_terms()`, and `detect_fiscal_year_ambiguity()`.
3. **Feature A Candidate Generation & Execution:** `generate_and_execute_candidates()` runs 3 variants (`t=0.0, 0.3, 0.5`), validates each via `validate_sql()`, executes read-only via `SafeExecutor`, and computes SHA-256 signatures.
4. **Branching:**
   - **No succeeded candidates:** Returns `rejected` (if `rejected_errors` & no unanswerable), `error` (if `execution_errors`), or `unanswerable`.
   - **1 distinct result group:** Skips clarification, calls `explain_result()`, returns `status="answered"`, INR table, Plotly chart, and SQL.
   - **2+ distinct result groups:** Calls `judge_ambiguity()` and `build_clarification_prompt()`, returning `status="needs_clarification"` with `ambiguity_detected_by` (`"both"` or `"result_disagreement"`).
5. **Feature B Resolution:** User selects an option (`ClarifyEngine.resolve_clarification()` or `POST /api/clarify`). System rewrites the question, generates final SQL (or falls back to `chosen_option.sql`), executes safely, explains results, and optionally saves 👍/👎 feedback to `clarifysql_meta.db`.

---

## 12. Database Design

### 12.1 Analytics Database (`data/shop.db` — Read-Only at Runtime)

| Table | Seeded Rows | Primary Key | Foreign Keys | Key Columns & Types | Constraints / Notes |
|---|---|---|---|---|---|
| `customers` | `24` | `customer_id` (`INTEGER`) | None | `name` (`TEXT`), `email` (`TEXT`), `city` (`TEXT`), `state` (`TEXT`), `segment` (`TEXT`), `signup_date` (`TEXT`) | `email` UNIQUE; `segment IN ('Retail', 'Wholesale', 'VIP')` |
| `products` | `18` | `product_id` (`INTEGER`) | None | `product_name` (`TEXT`), `category` (`TEXT`), `sub_category` (`TEXT`), `list_price` (`REAL`), `cost_price` (`REAL`), `stock_qty` (`INTEGER`) | All columns `NOT NULL` |
| `orders` | `90` | `order_id` (`INTEGER`) | `customer_id -> customers(customer_id)` | `order_date` (`TEXT`), `delivery_date` (`TEXT` nullable), `status` (`TEXT`), `gross_amount` (`REAL`), `discount_amount` (`REAL`), `net_amount` (`REAL`), `payment_method` (`TEXT`), `shipping_city` (`TEXT`) | `status IN ('completed','delivered','returned','cancelled','pending')`; `payment_method IN ('UPI','Card','COD','NetBanking')` |
| `order_items` | `184` | `item_id` (`INTEGER`) | `order_id -> orders(order_id)`, `product_id -> products(product_id)` | `quantity` (`INTEGER`), `unit_price` (`REAL`), `line_total` (`REAL`) | 1–3 items per order |
| `returns` | `6` | `return_id` (`INTEGER`) | `order_id -> orders(order_id)` | `return_date` (`TEXT`), `reason` (`TEXT`), `refund_amount` (`REAL`) | Seeded for `status='returned'` orders |

### 12.2 Metadata Database (`data/clarifysql_meta.db` — Writable, Isolated)

| Table | Seeded Rows | Primary Key | Key Columns & Constraints |
|---|---|---|---|
| `glossary` | `7` defaults | `term` (`TEXT`) | `meaning` (`TEXT NOT NULL`), `sql_hint` (`TEXT DEFAULT ''`), `updated_at` (`TEXT NOT NULL`) |
| `feedback` | Dynamic | `feedback_id` (`INTEGER AUTOINCREMENT`) | `question`, `rewritten_question`, `chosen_option`, `sql_executed`, `rating` (`CHECK rating IN (-1, 1)`), `comment`, `created_at` |

### 12.3 Example Queries from `shop.db`
- **Ambiguity (Metric):** `SELECT ROUND(SUM(net_amount), 2) AS total_sales FROM orders WHERE status IN ('completed', 'delivered')` vs. `SELECT ROUND(SUM(gross_amount), 2) AS total_sales FROM orders`
- **Ambiguity (Entity Scope):** `SELECT COUNT(*) FROM orders o JOIN customers c ON o.customer_id = c.customer_id WHERE c.city = 'Mumbai'` vs. `SELECT COUNT(*) FROM orders WHERE shipping_city = 'Mumbai'`
- **Ambiguity (Indian FY 2024–25 vs Calendar 2025):** `WHERE order_date BETWEEN '2024-04-01' AND '2025-03-31'` vs. `WHERE order_date BETWEEN '2025-01-01' AND '2025-12-31'`

---

## 13. UML Diagrams (Mermaid Specifications)

### 13.1 Use Case Diagram
```mermaid
flowchart LR
    User(["Business User / Analyst"])
    Admin(["Evaluator / Developer"])
    subgraph ClarifySQL["ClarifySQL System"]
        UC1["Ask Question (English / Hinglish)"]
        UC2["Inspect Clarification Previews & Select Option"]
        UC3["View INR Table, Plotly Chart & SQL"]
        UC4["Submit Helpful / Not Helpful Feedback"]
        UC5["Toggle Baseline Mode / Offline Demo Mode"]
        UC6["Run ClarifyBench-IN Evaluation"]
    end
    User --> UC1
    User --> UC2
    User --> UC3
    User --> UC4
    User --> UC5
    Admin --> UC6
```

### 13.2 Activity Diagram
```mermaid
flowchart TD
    A([Start]) --> B["Receive User Question"]
    B --> C["Normalize Hinglish & Lookup Glossary"]
    C --> D["Detect Indian FY Ambiguity"]
    D --> E["Generate 3 Candidate SQLs"]
    E --> F["Validate via sqlglot & Execute Read-Only"]
    F --> G{"Any Valid Candidates?"}
    G -- No --> H["Return Unanswerable / Rejected / Error"]
    G -- Yes --> I["Group by SHA-256 Result Signature"]
    I --> J{"Distinct Groups >= 2?"}
    J -- No --> K["Explain Result & Render Table/Chart"]
    J -- Yes --> L["Show Live Preview Cards"]
    L --> M["User Selects Option"]
    M --> N["Rewrite Question & Generate Final SQL"]
    N --> O["Validate & Execute Final SQL"]
    O --> K
    K --> P([End])
```

### 13.3 Sequence Diagram
```mermaid
sequenceDiagram
    actor U as User
    participant UI as Streamlit / FastAPI
    participant E as ClarifyEngine
    participant LLM as LLMClient
    participant S as sqlglot + SafeExecutor
    participant DB as shop.db (mode=ro)

    U->>UI: Submit "What are total sales?"
    UI->>E: ask(question)
    loop 3 Candidate Variants (t=0.0, 0.3, 0.5)
        E->>LLM: generate_structured(CandidateSQLOutput)
        LLM-->>E: SQL + interpretation
        E->>S: execute(sql)
        S->>DB: SELECT ... LIMIT 200 (mode=ro)
        DB-->>S: ExecutionResult
        S-->>E: Validated result + SHA-256 signature
    end
    E->>LLM: judge_ambiguity(distinct_groups)
    LLM-->>E: AmbiguityJudgment
    E-->>UI: needs_clarification + PreviewData options
    UI-->>U: Display preview cards
    U->>UI: Select option
    UI->>E: resolve_clarification(question, chosen_option)
    E->>LLM: rewrite_question + generate_final_sql + explain_result
    E->>S: execute(final_sql)
    S-->>E: Final ExecutionResult
    E-->>UI: answered (table, chart, explanation)
```

---

## 14. DFD Diagrams (Mermaid Specifications)

### 14.1 Level 0 DFD (Context Diagram)
```mermaid
flowchart LR
    U["User / Analyst"] -->|"NL Question, Option Choice, Feedback"| SYS(("ClarifySQL System"))
    SYS -->|"Clarification Previews, INR Tables, Charts, SQL"| U
    SYS <-->|"Structured JSON Prompts & Responses"| LLM["External / Local / Fake LLM"]
    DB[("shop.db (Read-Only)")] -->|"Schema & Query Rows"| SYS
    SYS <-->|"Glossary & Feedback"| META[("clarifysql_meta.db")]
```

### 14.2 Level 1 DFD
```mermaid
flowchart TD
    U["User"] -->|"1. Question"| P1["1.0 Indian Context Pre-processor"]
    META[("clarifysql_meta.db")] -->|"Glossary Hints"| P1
    P1 -->|"Normalized Q + Hints"| P2["2.0 Candidate SQL Generator"]
    SCH["Schema Reader"] -->|"Table Metadata + <untrusted_db_samples>"| P2
    P2 -->|"Candidate SQLs"| P3["3.0 sqlglot Validator & RO Executor"]
    DB[("shop.db")] -->|"Read-Only Rows"| P3
    P3 -->|"ExecutionResult"| P4["4.0 Result Comparator & Preview Builder"]
    P4 -->|"2+ Distinct Groups"| U
    U -->|"Selected Option"| P5["5.0 Query Rewriter & Final Executor"]
    P5 -->|"Verified Result"| P6["6.0 INR Formatter, Chart Builder & Explainer"]
    P6 -->|"Answer + Visuals"| U
    U -->|"Rating (+1/-1)"| META
```

---

## 15. ER Diagram (Mermaid Specification)

```mermaid
erDiagram
    CUSTOMERS ||--o{ ORDERS : places
    ORDERS ||--|{ ORDER_ITEMS : contains
    PRODUCTS ||--o{ ORDER_ITEMS : included_in
    ORDERS ||--o{ RETURNS : generates

    CUSTOMERS {
        int customer_id PK
        text name
        text email UK
        text city
        text state
        text segment
        text signup_date
    }
    PRODUCTS {
        int product_id PK
        text product_name
        text category
        text sub_category
        real list_price
        real cost_price
        int stock_qty
    }
    ORDERS {
        int order_id PK
        int customer_id FK
        text order_date
        text delivery_date
        text status
        real gross_amount
        real discount_amount
        real net_amount
        text payment_method
        text shipping_city
    }
    ORDER_ITEMS {
        int item_id PK
        int order_id FK
        int product_id FK
        int quantity
        real unit_price
        real line_total
    }
    RETURNS {
        int return_id PK
        int order_id FK
        text return_date
        text reason
        real refund_amount
    }
```
*(Isolated metadata DB `clarifysql_meta.db` contains two standalone tables: `glossary` [PK `term`] and `feedback` [PK `feedback_id`].)*

---

## 16. Algorithms and Pseudocode

*(Note: LLM inference calls are external network/model operations; complexity is only stated for deterministic local algorithms.)*

1. **Candidate SQL Generation (`generate_and_execute_candidates`):** Iterates over `DEFAULT_VARIANTS` (`standard_business` t=0.0, `broad_inclusive` t=0.3, `alternative_scope` t=0.5), builds prompts with `<untrusted_user_question>`, `<untrusted_db_samples>`, glossary hints, and FY hints, validates/executes each via `SafeExecutor`, and collects `CandidateExecution` items.
2. **SQL AST Validation (`validate_sql`):**
   ```text
   INPUT: sql, allowed_tables, max_rows, dialect
   1. tokens <- sqlglot.tokenize(sql, dialect)
   2. IF empty OR any tok.comments OR >1 semicolon OR non-trailing semicolon -> RAISE SQLValidationError
   3. stmts <- sqlglot.parse(sql, dialect); REQUIRE len(stmts) == 1
   4. REQUIRE root in (Select, Union, Intersect, Except) AND no SELECT INTO
   5. WALK AST: reject Insert/Update/Delete/Drop/Alter/Create/Attach/Pragma/Command/Merge/Into and forbidden funcs (load_extension, pragma_*, etc.)
   6. Collect CTE names; for every Table node: reject db/catalog qualifiers; require table.name in (allowed_tables UNION cte_names)
   7. Enforce positive LIMIT <= max_rows; return normalized SQL
   ```
   *Complexity:* Linear $O(T + N)$ in token count $T$ and AST node count $N$.
3. **Result Normalization & SHA-256 Hashing (`compute_result_signature`):**
   - Rounds numeric cells to 2 decimal places (converting integer-valued floats to `int`), strips strings.
   - Drops column alias keys (hashes row value lists).
   - If SQL AST lacks `exp.Order` (`ORDER BY`), sorts rows lexicographically by `json.dumps(row)`.
   - Returns `sha256(json.dumps({"row_count", "truncated", "rows"}))`.
   *Complexity:* $O(R \cdot C)$ without sort, or $O(R \log R \cdot C)$ when sorting $R$ rows with $C$ columns (bounded by `max_rows=200`).
4. **Semantic Disagreement Detection (`group_distinct_results` + `judge_ambiguity`):** Groups candidates by `result_signature` preserving variant order. If `len(distinct_groups) >= 2`, triggers clarification (`"both"` if LLM agrees, `"result_disagreement"` even if LLM outputs `is_ambiguous=False`).
5. **Clarification Generation (`build_clarification_prompt`):** Takes up to 4 distinct groups, formats scalar INR previews (`format_inr_compact`) or row counts (`build_preview`), and constructs `ClarificationOption(option_id="opt_i", ...)`.
6. **Query Rewriting (`rewrite_question` & `generate_final_sql`):** Combines original question + `chosen_option.label/description` into a standalone English question, then generates and executes final SQL (with fallback to `chosen_option.sql` on `LLMError`).
7. **Indian Financial-Year Detection (`detect_fiscal_year_ambiguity`):** Skips explicit ranges (`FY 2024-25`, `April ... March`), then matches short FY (`FY25`), quarters (`Q1`–`Q4`), relative phrases (`last year`/`this year`), or bare 4-digit years (`2025` -> 3 windows: FY 2024–25, Calendar 2025, FY 2025–26).
8. **Hinglish Normalization (`normalize_hinglish`):** Expands `lakh`/`crore` multipliers first (`2 lakh` -> `200000`), checks `_STRONG_HINGLISH_MARKERS` via `detect_hinglish()`, applies multi-word `_PHRASE_REPLACEMENTS` then token `_WORD_REPLACEMENTS` (skipping ordinary English sentences).
9. **INR 2-2-3 Formatting (`format_indian_number`, `format_inr_compact`):** Separates last 3 integer digits, groups remaining prefix in pairs of 2, prepends `₹`, or divides by `1e5` (`L`) / `1e7` (`Cr`).
10. **Chart Selection (`build_chart`):** Returns `None` if `row_count < 2` or no numeric column; `px.line` for temporal first non-numeric column; `px.bar` (top 15) for categorical; `px.scatter` for 2+ numeric columns.

---

## 17. Backend and API Implementation (`app/api/main.py`)

Run command: `uvicorn app.api.main:app --reload` (OpenAPI docs at `http://127.0.0.1:8000/docs`).

| Method | Path | Request Model | Response Model | Errors | Responsibility |
|---|---|---|---|---|---|
| `GET` | `/health` | None | `HealthResponse` (`status`, `dialect`, `tables`) | — | Liveness & DB table check |
| `GET` | `/api/schema` | None | `DatabaseSchema` | — | Returns inspected tables, columns, FKs, samples |
| `POST` | `/api/ask` | `AskRequest` (`question`, `mode="clarify"|"baseline"`) | `AskResponse` (`PipelineResponse` + `session_id`, `mode`) | `422` empty/long, `400` config `ValueError` | Runs `ClarifyEngine.ask()` or `run_baseline()`; stores pending clarification in `_PendingClarificationStore` (FIFO max 500 in-memory) |
| `POST` | `/api/clarify` | `ClarifyRequest` (`session_id`, `option_id`) | `AskResponse` | `404` unknown/reused session, `400` bad `option_id` | Pops session and runs `ClarifyEngine.resolve_by_option_id()` |
| `GET` | `/api/glossary` | None | `list[GlossaryEntry]` | — | Lists all terms from `MetadataStore` |
| `POST` | `/api/feedback` | `FeedbackRequest` (`question`, `rating` in `{-1,1}`, etc.) | `FeedbackResponse` (`feedback_id`, `status="saved"`) | `422` validation | Saves user rating to `clarifysql_meta.db` |
| `GET` | `/api/feedback/stats` | None | `dict[str, int]` (`total`, `positive`, `negative`) | — | Aggregated feedback counts |

**Example `/api/ask` -> `/api/clarify` JSON:**
```json
// POST /api/ask
{"question": "What are total sales?", "mode": "clarify"}

// Response (truncated)
{"status": "needs_clarification", "session_id": "a1b2...", "ambiguity_detected_by": "both",
 "clarification": {"question": "Which definition of sales should I calculate?", "ambiguity_type": "metric",
 "options": [{"option_id": "opt_1", "label": "Net sales...", "preview": {"summary_text": "total_sales: ₹X.XX L"}}]}}

// POST /api/clarify
{"session_id": "a1b2...", "option_id": "opt_1"}
```

---

## 18. Frontend Implementation (`app/ui/streamlit_app.py`)

Run command: `streamlit run app/ui/streamlit_app.py` (sets `_PROJECT_ROOT` into `sys.path` automatically).
- **Sidebar:** `Pipeline Mode` radio (`ClarifySQL` vs. `Baseline`), `Offline Demo Mode (FakeLLM)` checkbox (uses `create_demo_llm()` against real `data/shop.db`), `Clear Chat` button, 5 one-click `SAMPLE_QUESTIONS` buttons, collapsible `Database Schema` expander.
- **Main Chat (`st.session_state.messages`):**
  - `needs_clarification` -> `_render_clarification()`: displays clarifying question, `ambiguity_type` + `ambiguity_detected_by` + `reason`, bordered option cards with preview summary, sample rows dataframe, and `Select` button.
  - `answered` -> `_render_answer()`: displays explanation, conditional captions (`Hinglish normalized`, `Glossary matched`, `Rewritten question`), `_format_inr_dataframe(df)` (`₹X.XX L (₹X,XX,XXX.XX)` for amounts `>= ₹1,00,000`), `build_chart()` Plotly figure, `Executed SQL (read-only & sqlglot-validated)` expander, and `👍 Helpful` / `👎 Not helpful` buttons persisting to `clarifysql_meta.db`.
  - `unanswerable` -> `st.warning`; `rejected` / `error` -> `st.error`.
- **Screenshots Audit:** **Zero** UI screenshots exist in the repository (`report/assets/jecrc_logo.png` is the only image file).

---

## 19. LLM Integration (`app/llm/`)

- **Protocol (`LLMClient`):** `generate_text()` and `generate_structured(prompt, response_model, ...)`.
- **Shared Base (`BaseStructuredLLM`):** Injects `response_model.model_json_schema()` into system prompt, enables provider JSON mode (`responseMimeType` / `response_format` / `format`), strips markdown fences, validates via Pydantic, and retries `TransientLLMError` up to 3 times with `tenacity`. `LLMAuthError` (HTTP 401/403) fails immediately without retry.
- **`ProviderLLMClient`:** Supports Gemini, OpenAI, and Ollama via `requests.post(timeout=30.0)`.
- **`CountingLLMClient`:** Wraps any `LLMClient` and increments `call_count` inside `_complete_raw()` so retries and all pipeline calls are counted accurately.
- **`FakeLLMClient`:** Inherits `BaseStructuredLLM`; supports scripted `responses` queues (including simulated exceptions) or dynamic `handler` callbacks, recording `RecordedCall`s. Used in `pytest`, `create_demo_llm()`, and `build_offline_benchmark_llm()`.

---

## 20. SQL Security and Validation

Step-by-step defense-in-depth workflow:
1. **Prompt Delimiters:** User queries wrapped in `<untrusted_user_question>` and DB samples wrapped in `<untrusted_db_samples>` with highest-priority system rules to treat tagged content strictly as data.
2. **Token Check (`_check_tokens`):** Rejects empty SQL, SQL comments (`--`, `/* */` via `tok.comments`, while allowing `'A--B'` inside string literals), multiple semicolons, and non-trailing semicolons.
3. **AST Check (`_check_ast_safety`):** Requires single statement rooted in `Select`/`Union`/`Intersect`/`Except`; rejects `SELECT INTO`, DML/DDL/system nodes (`Insert`, `Update`, `Delete`, `Drop`, `Alter`, `Create`, `Attach`, `Pragma`, `Command`, `Merge`, `Into`), dangerous functions (`load_extension`, `pragma_*`), schema/catalog qualifiers (`main.orders`), and unlisted tables (while allowing local `WITH` CTE aliases).
4. **LIMIT Clamping (`_enforce_limit`):** Injects `LIMIT max_rows` (`200`) if missing, clamps higher limits down to `max_rows`, rejects `LIMIT <= 0`.
5. **Read-Only Connection & Timeout (`SafeExecutor`):** Opens SQLite using `file:...?mode=ro` URI (OS/VFS write block) and registers `set_progress_handler` checking a monotonic `query_timeout_s` (`10s`) deadline.

---

## 21. Testing Methodology

- **Framework:** `pytest==9.2.0` (`pytest.ini`: `pythonpath = .`, `testpaths = tests`).
- **Command:** `.\.venv\Scripts\python.exe -m pytest -v`
- **Observed Result:** **72 passed, 0 failed, 0 skipped** in `6.51s` (all offline using `FakeLLMClient` and temp SQLite DBs; API tests use synchronous `_RouterTestClient` dispatching FastAPI routes directly without network sockets):
  - `test_config.py` (4): defaults, blank->None, invalid provider rejection, `SecretStr` masking.
  - `test_schema_reader.py` (3): seeding counts & deliberate ambiguities, PK/FK/samples extraction, `include_tables` & `sample_limit=0`.
  - `test_llm_client.py` (8): fence stripping, retries, auth stop, mocked Gemini/OpenAI/Ollama HTTP dispatch, 429 retry, key redaction on 401/404, `models/` prefix strip.
  - `test_safety.py` (32): 5 valid parametrized queries, `LIMIT` clamping, 22 destructive/injection SQL rejections, 4 executor tests (row cap, physical `mode=ro` DELETE block, 1s recursive CTE timeout, missing DB).
  - `test_baseline.py` (3): happy path (90 orders), prompt-injection resistance, unanswerable & `LLMAuthError`.
  - `test_engine.py` (5): alias/order invariance, ambiguity detection + Feature B previews + resolution, clear direct answer, result-disagreement override when LLM says clear, malicious candidate rejection & invalid `option_id`.
  - `test_charts.py` (3): bar, line (sorted temporal), `None` for scalar/text-only.
  - `test_api.py` (5): `/health` & `/api/schema`, `/api/ask` -> `/api/clarify` -> 404 replay, baseline & 422/404 validation, `create_demo_llm()` clear/Mumbai/FY-Hinglish, `/api/glossary` & `/api/feedback`.
  - `test_indian_and_storage.py` (5): INR formatting, Hinglish + `"to me"` English guard + lakh/crore, FY detector, `MetadataStore` CRUD, end-to-end Hinglish+FY+INR engine test.
  - `test_eval.py` (4): 40-item ClarifyBench-IN schema/SQL/distinctness verification, 40-item offline eval, `CountingLLMClient` retry + call count check, `sample_across_categories(per_category=3)`.

---

## 22. Results and Performance Analysis (`eval/run_eval.py`)

### 22.1 Verification of Existing Report Claims
- **"72 offline automated tests"**: **VERIFIED** (`72 passed in 6.51s`).
- **"100% pipeline accuracy on the 40-item ClarifyBench-IN offline harness versus 55% for the baseline"**: **VERIFIED in `--mode offline`** (`python -m eval.run_eval --mode offline`):
  - **ClarifyBench-IN (`eval/clarifybench_in.json`):** 40 items (`14` clear, `18` ambiguous, `8` unanswerable; `9` Hinglish, `6` FY), all marked `review_status: "unreviewed"`.
  - **Baseline (`--mode offline`, 40 items):** `correct=22/40`, `accuracy=0.55`, `clear=1.0`, `ambiguous=0.0`, `unanswerable=1.0`, `fiscal_year_accuracy=0.0`, `hinglish_accuracy=0.444`, `ambiguity_f1=0.0`, `avg_llm_calls=1.0`, `avg_latency_ms=1.58`.
  - **ClarifySQL (`--mode offline`, 40 items):** `correct=40/40`, `accuracy=1.0`, `clear=1.0`, `ambiguous=1.0`, `unanswerable=1.0`, `fiscal_year_accuracy=1.0`, `hinglish_accuracy=1.0`, `ambiguity_precision/recall/f1=1.0`, `avg_llm_calls=5.5` (3 unanswerable, 5 clear, 7 ambiguous), `avg_latency_ms=12.5`.
  - **Stratified Sample (`--mode offline --per-category 3`, 9 items):** Baseline `0.667` (`6/9`, `1.0` avg calls) vs. ClarifySQL `1.0` (`9/9`, `5.0` avg calls).
- **Important Caveat:** `build_offline_benchmark_llm()` is a deterministic harness that simulates baseline mistakes (`alt_sql` on ambiguous items) and feeds `gold_sql`/`alt_sql` to `ClarifyEngine`. Thus, offline `1.0` proves **pipeline wiring and grading logic**, NOT live LLM accuracy.
- **Live Evaluation (`--mode live`):** **NOT VERIFIED / PENDING.** No `docs/eval_results_live.json` exists in the repository.

---

## 23. Setup and User Manual

1. **Prerequisites:** Python `3.12+` (Windows PowerShell: `.\.venv\Scripts\Activate.ps1`).
2. **Install Dependencies:** `pip install -r requirements.txt` (or `requirements-lock.txt`).
3. **Configure `.env`:** Copy `.env.example` to `.env` and set `LLM_PROVIDER` (`gemini` | `openai` | `ollama`), `GEMINI_API_KEY` / `OPENAI_API_KEY`, and `GEMINI_MODEL` / `OPENAI_MODEL` / `OLLAMA_MODEL`. *(Required only for Live Mode; Offline Demo Mode needs no key.)*
4. **Seed Database:** `python -m app.db.seed` (creates `data/shop.db`).
5. **Run Tests:** `python -m pytest -v`
6. **Launch UI:** `streamlit run app/ui/streamlit_app.py` (enable **Offline Demo Mode (FakeLLM)** in sidebar for offline showcase).
7. **Launch API:** `uvicorn app.api.main:app --reload` (Swagger UI at `http://127.0.0.1:8000/docs`).
8. **Run Evaluation:** `python -m eval.run_eval --mode offline` or `--mode live --per-category 3`.
9. **Docker:** `docker build -t clarifysql .` then `docker run --rm -p 8501:8501 --env-file .env clarifysql`.
10. **Troubleshooting:** Activate `.venv` if `streamlit` is not found on PATH; if Gemini returns 404, verify model ID in `.env` (`models/` prefix is stripped automatically); if free-tier API hits `429`/`503`, `tenacity` retries 3 times or switch to Offline Demo Mode.

---

## 24. Limitations

1. **No Authentication Middleware:** FastAPI endpoints have no auth/RBAC (intended for local/viva use).
2. **In-Memory Session Store:** `_PendingClarificationStore` holds max 500 entries in single-process RAM; restarts lose pending clarifications and multi-worker scaling requires Redis/SQLite.
3. **Single-Turn Clarification:** Supports 1 clarification round per question, not nested multi-turn follow-ups.
4. **Small Single-DB Scope:** Tested on 5 SQLite tables; 50+ table enterprise schemas would require table pruning/schema linking.
5. **PostgreSQL Untested Live:** `_execute_postgresql_ro()` is implemented via SQLAlchemy, but only SQLite was tested.
6. **LLM Latency & Quotas:** Ambiguous queries make 7 LLM calls (vs. 1 for baseline), increasing latency and free-tier quota usage.
7. **Rule-Based Hinglish Coverage:** Default `use_llm_hinglish=False` relies on curated phrases/tokens; `GlossaryStore.lookup_terms()` uses exact word-boundary matching.
8. **Signature Collisions & Comment Rejection:** `compute_result_signature()` rounds floats to 2dp (coincidentally equal totals collapse); `validate_sql()` rejects SQL comments rather than stripping them.
9. **Draft Benchmark & Unverified Citations:** All 40 ClarifyBench-IN items are `"unreviewed"`; live eval results and external paper citations are pending verification.

---

## 25. Future Scope

- Persist `_PendingClarificationStore` in SQLite/Redis and add API authentication.
- Run and record full `--mode live` evaluation across `ClarifyBench-IN` after human review of the 40 items.
- Implement semantic table-pruning / schema-linking (e.g., via `chromadb` + `sentence-transformers` listed in `requirements-optional.txt`) for large multi-table databases.
- Support multi-turn nested clarifications and live PostgreSQL integration tests.
- Add UI admin controls for glossary CRUD and automated browser UI tests.

---

## 26. Conclusion

ClarifySQL demonstrates a practical, verifiable architecture for trustworthy Text-to-SQL in Indian e-commerce analytics. By grounding ambiguity detection in read-only candidate execution rather than LLM self-reflection alone, presenting real preview rows before final query execution, integrating Indian FY/Hinglish/INR localization, and enforcing `sqlglot` AST + `mode=ro` isolation, it addresses both semantic reliability and database security.

---

## 27. Verified References

- **Verified Software & Official Documentation:** Python 3.12, FastAPI (`0.165.0`), Pydantic (`2.14.4`), SQLAlchemy (`2.1.9`), sqlglot (`30.33.0`), SQLite (`mode=ro`, `set_progress_handler`), Streamlit (`1.67.0`), Plotly (`7.1.0`), Pandas (`3.1.1`), Tenacity (`9.1.4`), pytest (`9.2.0`), Docker.
- **Conceptual Research References (from `docs/REFERENCES.md` — BIBLIOGRAPHIC DETAILS UNVERIFIED):**
  1. AmbiSQL `[UNVERIFIED CITATION]`
  2. Disambiguate-then-Parse `[UNVERIFIED CITATION]`
  3. PleaSQLarify `[UNVERIFIED CITATION]`
  4. AmbiQT `[UNVERIFIED CITATION]`
  5. CoSQL `[UNVERIFIED CITATION]`

---

## 28. Appendices and Supporting Technical Details

- **University Sample Format (`JU_Sample_Major_Project_Report.docx`):** A4; Margins Top/Bottom/Right `1"`, Left `1.5"`; Times New Roman `12 pt` justified, `1.5` line spacing; Chapter titles `18 pt` Bold; Headings `16 / 14 / 12 pt` Bold; Abstract `150–200` words, 1 paragraph, `12 pt` Italic justified, 2 blank lines after `ABSTRACT`, separate `Keywords:`; Captions `Garamond 10 pt Bold Centered` (below figures, above tables); Centered footer page numbers (Roman `i, ii...` front matter, Arabic `1, 2...` Chapter 1+); JECRC logo preserved at `report/assets/jecrc_logo.png`.
- **Current Incomplete Draft (`ClarifySQL_Major_Project_Report.docx`):** Contains Cover Page, Front Matter, Chapter 1, and Chapter 2 (`0` formatting issues in `check_format.py`); Chapters 3–6, References, and Appendices are not yet written.

---

## A. Complete Verified Technology Checklist

- [x] Python `3.12.10`
- [x] FastAPI `0.165.0` & Uvicorn `0.54.0`
- [x] Pydantic `2.14.4` & pydantic-settings `2.16.3`
- [x] SQLAlchemy `2.1.9`
- [x] sqlglot `30.33.0`
- [x] SQLite (`mode=ro` + `clarifysql_meta.db`)
- [x] Streamlit `1.67.0`, Plotly `7.1.0`, Pandas `3.1.1`
- [x] requests `2.34.2` & tenacity `9.1.4` (Gemini / OpenAI / Ollama HTTP + `FakeLLMClient`)
- [x] pytest `9.2.0` (72/72 offline tests passing)
- [x] Docker (`python:3.12-slim`)
- [ ] `google-genai==3.6.1` (installed in lockfile, **unused** in code)
- [ ] `chromadb`, `sentence-transformers` (`requirements-optional.txt`, **not installed / not implemented**)

## B. List of All Diagrams Required for the Final Report

1. Overall System Architecture Diagram (Chapter 3, Sec 3.1) — *Mermaid provided in Sec 9*
2. End-to-End Application Flowchart (Chapter 3 / 4) — *Mermaid provided in Sec 13.2*
3. Use Case Diagram (Chapter 3, Sec 3.2.1) — *Mermaid provided in Sec 13.1*
4. Activity Diagram (Chapter 3, Sec 3.2.2) — *Mermaid provided in Sec 13.2*
5. Sequence Diagram (Chapter 3, Sec 3.2.3) — *Mermaid provided in Sec 13.3*
6. Level 0 DFD (Chapter 3, Sec 3.3) — *Mermaid provided in Sec 14.1*
7. Level 1 DFD (Chapter 3, Sec 3.3) — *Mermaid provided in Sec 14.2*
8. ER Diagram (Chapter 3, Sec 3.4) — *Mermaid provided in Sec 15*
9. SQL Safety Validation Workflow (Chapter 3 / 4) — *Steps & pseudocode in Sec 16 & 20*
10. Ambiguity Detection & Clarification Workflow (Chapter 3 / 4) — *Steps in Sec 11 & 16*

## C. List of Screenshots Available and Missing

- **Available:** `report/assets/jecrc_logo.png` (JECRC University cover logo only).
- **Missing (0 UI screenshots exist in repo):** Clear query result + Plotly chart, Ambiguous query with live preview cards (`What are total sales?`), Hinglish + Fiscal Year query (`FY 2025 ki total bikri kitna hai?`), Baseline vs. ClarifySQL comparison, FastAPI `/docs` Swagger UI, `pytest -v` terminal output.

## D. List of All Unverified Claims in the Existing Report

1. **Citations in Chapter 2 (`AmbiSQL`, `Disambiguate-then-Parse`, `PleaSQLarify`, `AmbiQT`, `CoSQL`):** Currently marked `[VERIFY CITATION]` / `[VERIFY]` — no verified authors, years, venues, or DOIs exist in the repo.
2. **Live LLM Evaluation Outcome:** Marked `[PENDING: run full evaluation]` in Abstract; `docs/eval_results_live.json` does not exist.
3. **ClarifyBench-IN Ground Truth Review:** All 40 items carry `review_status: "unreviewed"`.
4. **Offline Accuracy Context:** `100%` vs `55%` is verified **only** for the deterministic offline `FakeLLMClient` harness, not live LLM inference.

## E. List of Missing Information Requiring Confirmation from the Project Team

1. Student Name(s) & Registration Number(s) (solo or team; university vs. personal copy rule).
2. Project Guide Name & Designation; HOD & Dean names (if printed on Certificate).
3. Academic Session (e.g., `2025–26` or `2026–27`) & Submission Date.
4. Personal Acknowledgement text (must be written in student's own words).
5. Exact LLM model name configured in `.env` (for citation in Chapter 4/5).
6. Verified IEEE citations for the 5 related-work papers.
7. Actual Streamlit/FastAPI UI screenshots and live `--mode live` evaluation JSON (if desired for Chapter 5).

---

## F. Master Prompt for ChatGPT (Ready to Copy-Paste)

```text
You are an expert academic technical writer. Using the attached master technical documentation ("CLARIFYSQL — COMPLETE PROJECT TECHNICAL DOCUMENTATION AND REPORT WRITING CONTEXT") and the attached JECRC University sample report ("JU_Sample_Major_Project_Report.docx"), generate a complete, original, 30–40 page B.Tech Major Project Report as an editable Microsoft Word (.docx) file.

PROJECT TITLE:
"ClarifySQL: Execution-Based Ambiguity Detection and Preview Clarification for Safe Text-to-SQL"

STRICT FORMAT RULES (FROM JECRC SAMPLE):
1. Paper: A4. Margins: Top 1", Bottom 1", Left 1.5", Right 1".
2. Body text: Times New Roman, 12 pt, Justified, 1.5 line spacing.
3. Chapter Titles (e.g., "CHAPTER 1: INTRODUCTION"): Times New Roman, Bold, 18 pt, centered, start on a new page.
4. First-order / Front-matter headings: Times New Roman, Bold, 16 pt, centered.
5. Second-order headings (1.1, 2.1, ...): Times New Roman, Bold, 14 pt, 12 pt space before.
6. Third-order headings (2.3.1, ...): Times New Roman, Bold, 12 pt, 12 pt space before.
7. Abstract: Heading "ABSTRACT" in Times New Roman Bold & Italic 16 pt, 2 blank lines after heading; body in ONE paragraph of 150–200 words, Times New Roman Italic 12 pt, Justified, covering problem, solution, tech stack, and verified outcome, followed by "Keywords:".
8. Figures & Tables: Centered. Captions in Garamond, Bold, 10 pt, Centered. Figure captions BELOW figures; Table captions ABOVE tables. Chapter-wise numbering (Figure 3.1, Table 4.1). Table cells in Times New Roman 11 pt, single spacing.
9. Page Numbers (centered in footer): Cover page unnumbered; Declaration through List of Abbreviations in lowercase Roman (i, ii, ...); Chapter 1 through Bibliography & Appendices in Arabic (1, 2, ...).
10. Cover Page, Declaration, and Certificate must preserve the JECRC University logo and exact sample wording, using yellow-highlighted placeholders ([STUDENT NAME], [REG. NO.], [GUIDE NAME], [DESIGNATION], [SESSION], [DATE], [MODEL NAME]) for unconfirmed personal details. Leave Acknowledgement as a highlighted student-written placeholder.

REQUIRED CHAPTER & SECTION ORDER:
Front Matter (Cover, Declaration, Certificate, Acknowledgement, Abstract, TOC, List of Figures, List of Tables, List of Abbreviations) -> Chapter 1 (1.1–1.4) -> Chapter 2 (2.1–2.3.3) -> Chapter 3 (3.1–3.5 with all UML, DFD L0/L1, ER, and Architecture diagrams rendered cleanly) -> Chapter 4 (4.1–4.4 with tools table, hardware/software specs, module descriptions, and all 10 algorithms/pseudocode) -> Chapter 5 (5.1–5.4 with test plan, 72-test breakdown table, [INSERT SCREENSHOT] placeholders, and offline vs pending live evaluation analysis) -> Chapter 6 (6.1–6.4) -> Bibliography / References (IEEE numbered) -> Appendices (A: User Manual, B: Screenshots, C: Key Code Excerpts).

NON-NEGOTIABLE ACCURACY RULES:
- Base every technical claim strictly on the attached master documentation.
- Do NOT claim chromadb, sentence-transformers, or google-genai SDK are implemented in runtime code.
- Clearly distinguish offline FakeLLMClient harness accuracy (100% vs 55% baseline on 40 unreviewed items) from live LLM evaluation ([PENDING: run full evaluation]).
- Mark unverified external paper citations with [VERIFY CITATION] and never invent authors, years, venues, DOIs, or fake screenshots.
```
