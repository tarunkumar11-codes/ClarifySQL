# ClarifySQL — Phase 1 Technical Context (`PROJECT_CONTEXT.md`)

Concise, code-verified reference for generating the JECRC University B.Tech Major Project Report (`JU_Sample_Major_Project_Report.docx` format).

---

## 1. Project Identity & Purpose
- **Title:** ClarifySQL
- **Domain:** Natural-Language-to-SQL (Text-to-SQL) for Indian e-commerce analytics.
- **Core Problem:** Single-shot Text-to-SQL systems silently guess one SQL query when a question is ambiguous (e.g., *gross* vs. *net* revenue, *customer city* vs. *shipping city*, *Indian Fiscal Year* vs. *Calendar Year*), returning a confident-looking wrong answer.
- **Original Feature Combination:**
  - **Feature A (Execution-Based Ambiguity Detection):** Generates 3 candidate SQL variants, executes them safely read-only, and compares canonical SHA-256 result signatures.
  - **Feature B (Preview-Based Clarification):** Attaches live bounded outcome previews (`PreviewData`) from executed SQLite results to each distinct interpretation option before rewriting and executing final SQL.
  - **Feature C (Indian Context Layer):** First-class April–March `fiscal_year` ambiguity detection, guarded Hinglish + lakh/crore normalization, and Indian 2-2-3 INR (`₹`, `L`, `Cr`) formatting.

---

## 2. Technology Stack (from `requirements-lock.txt`)
- **Language & Runtime:** Python `3.12.10`
- **Backend API:** FastAPI `0.165.0`, Uvicorn `0.54.0`
- **Validation & Config:** Pydantic `2.14.4`, `pydantic-settings` `2.16.3`, `python-dotenv` `1.2.4`
- **Database & SQL Safety:** SQLite (built-in `sqlite3`), SQLAlchemy `2.1.9`, `sqlglot` `30.33.0`
- **LLM HTTP Client & Retries:** `requests` `2.34.2`, `tenacity` `9.1.4` (`google-genai==3.6.1` also listed in requirements; runtime calls Gemini/OpenAI/Ollama over HTTP)
- **Frontend & Visualization:** Streamlit `1.67.0`, Plotly `7.1.0`, Pandas `3.1.1`
- **Testing & Packaging:** `pytest` `9.2.0`, Docker (`python:3.12-slim`)
- **Report Generation (separate):** `python-docx` `1.2.0`

---

## 3. Architecture & Modules
- `app/config.py`: `Settings` (`BaseSettings`) with `SecretStr` API keys, `llm_provider` (`gemini` | `openai` | `ollama`), `db_url`, `max_rows=200`, `query_timeout_s=10`.
- `app/db/seed.py`: Deterministic synthetic Indian e-commerce SQLite seeder (`data/shop.db`, `seed=42`).
- `app/db/schema_reader.py`: SQLAlchemy `inspect()` reader (`read_schema`) returning `DatabaseSchema` with PKs, FKs, and quoted sample values wrapped in `<untrusted_db_samples>` tags.
- `app/llm/client.py` & `app/llm/fake.py`: `BaseStructuredLLM` (shared `tenacity` retry + JSON fence stripping + Pydantic validation), `ProviderLLMClient`, `CountingLLMClient`, and `FakeLLMClient`.
- `app/safety/validator.py` & `app/safety/executor.py`: `validate_sql` (`sqlglot` AST + token check: single `SELECT`/set-op only, no comments, no DML/DDL/PRAGMA/system tables, table allow-list, clamped `LIMIT`); `SafeExecutor` (`file:...?mode=ro` + `set_progress_handler` timeout for SQLite; `SET TRANSACTION READ ONLY` + `statement_timeout` for PostgreSQL—untested live).
- `app/baseline/text_to_sql.py`: Single-shot `run_baseline` (no clarification) for benchmark comparison.
- `app/engine/`:
  - `models.py`: Pydantic contracts (`CandidateSQLOutput`, `AmbiguityJudgment`, `PreviewData`, `ClarificationOption`, `ClarificationPrompt`, `PipelineResponse`).
  - `candidates.py`: 3 prompt/temperature variants (`standard_business` t=0.0, `broad_inclusive` t=0.3, `alternative_scope` t=0.5).
  - `comparator.py`: `compute_result_signature` (rounds floats 2dp, ignores aliases, sorts unordered rows, SHA-256) & `group_distinct_results`.
  - `ambiguity.py`: `judge_ambiguity` (with `fiscal_year` promotion), `build_preview`, `build_clarification_prompt`.
  - `rewriter.py`: `rewrite_question`, `generate_final_sql`, `explain_result` (with `<untrusted_inr_formatted>` hints).
  - `orchestrator.py`: `ClarifyEngine` (`ask`, `resolve_clarification`, `resolve_by_option_id`).
- `app/indian/`: `fiscal_year.py` (Apr–Mar FY vs Jan–Dec), `hinglish.py` (marker-guarded Hinglish + lakh/crore normalizer), `formatting.py` (2-2-3 `₹` / `L` / `Cr` formatting).
- `app/storage/sqlite_store.py`: Isolated `data/clarifysql_meta.db` (`glossary` + `feedback` tables).
- `app/viz/charts.py`: Deterministic Plotly selector (`build_chart`: line for temporal, bar top-15 for categorical, scatter for 2 numeric cols, `None` for scalar/non-numeric).
- `app/api/main.py`: FastAPI REST endpoints (`/health`, `/api/schema`, `/api/ask`, `/api/clarify`, `/api/glossary`, `/api/feedback`, `/api/feedback/stats`) + in-memory `_PendingClarificationStore` (max 500 entries).
- `app/ui/streamlit_app.py`: Interactive Streamlit chat UI with Pipeline Mode toggle, Offline Demo Mode (`create_demo_llm()`), sample buttons, schema viewer, bordered preview cards, INR tables, Plotly charts, SQL expander, and 👍/👎 feedback buttons.

---

## 4. Database Design
1. **Analytics DB (`data/shop.db`, read-only at runtime):**
   - `customers` (24 rows): `customer_id` (PK), `name`, `email`, `city`, `state`, `segment`, `signup_date`
   - `products` (18 rows): `product_id` (PK), `product_name`, `category`, `sub_category`, `list_price`, `cost_price`, `stock_qty`
   - `orders` (90 rows): `order_id` (PK), `customer_id` (FK), `order_date`, `delivery_date`, `status`, `gross_amount`, `discount_amount`, `net_amount`, `payment_method`, `shipping_city`
   - `order_items` (184 rows): `item_id` (PK), `order_id` (FK), `product_id` (FK), `quantity`, `unit_price`, `line_total`
   - `returns` (6 rows): `return_id` (PK), `order_id` (FK), `return_date`, `reason`, `refund_amount`
2. **Metadata DB (`data/clarifysql_meta.db`, writable):**
   - `glossary` (7 default terms: `gmv`, `net revenue`, `aov`, `fy`, `rto`, `munafa`, `bikri`)
   - `feedback` (`feedback_id`, `question`, `rewritten_question`, `chosen_option`, `sql_executed`, `rating`, `comment`, `created_at`)

---

## 5. End-to-End Execution Workflow
1. User submits English/Hinglish question.
2. Feature C normalizes Hinglish/lakh-crore, looks up glossary hints, and checks for Indian FY ambiguity.
3. Feature A generates 3 candidate SQLs, validates each with `sqlglot`, executes via `SafeExecutor`, and groups results by SHA-256 signature.
4. If 0 valid candidates -> returns `unanswerable`, `rejected`, or `error`. If 1 distinct signature -> skips clarification and returns INR-formatted table, Plotly chart, SQL, and explanation. If 2+ distinct signatures -> Feature B displays preview cards; user selection triggers `rewrite_question` -> `generate_final_sql` -> `SafeExecutor` -> `explain_result` -> optional 👍/👎 feedback.

---

## 6. Testing & Evaluation Status
- **Automated Test Suite (`python -m pytest -v`):** **72 / 72 passed** in `6.51s` offline across 10 files (`test_config` 4, `test_schema_reader` 3, `test_llm_client` 8, `test_safety` 32, `test_baseline` 3, `test_engine` 5, `test_charts` 3, `test_api` 5, `test_indian_and_storage` 5, `test_eval` 4).
- **Benchmark (`eval/clarifybench_in.json`):** 40 draft items (`review_status: "unreviewed"`): 14 `clear`, 18 `ambiguous`, 8 `unanswerable` (9 Hinglish, 6 FY). Offline harness (`--mode offline`): Baseline `0.55` accuracy (`1.0` avg LLM calls) vs. ClarifySQL `1.00` (`5.5` avg LLM calls). Live evaluation (`docs/eval_results_live.json`) is not yet saved (`[PENDING: run full evaluation]`).

---

## 7. Sample Report Rules & Missing Confirmations
- **Sample Reference:** `JU_Sample_Major_Project_Report.docx` (logo extracted to `report/assets/jecrc_logo.png`).
- **Layout:** A4; margins Top `1"`, Bottom `1"`, Left `1.5"`, Right `1"`; Times New Roman 12 pt justified, 1.5 line spacing; Chapter titles 18 pt Bold; Headings 16 / 14 / 12 pt Bold; Abstract 150–200 words, 1 paragraph, 12 pt Italic, justified + Keywords; Garamond 10 pt Bold centered captions (below figures, above tables); centered footer page numbers (Roman `i, ii, ...` front matter; Arabic `1, 2, ...` Chapter 1 onward).
- **Placeholders Pending User Confirmation:** `[STUDENT NAME(S)]`, `[REG. NO.(S)]`, `[GUIDE NAME]`, `[DESIGNATION]`, `[HOD NAME]`, `[DEAN NAME]`, `[SESSION]`, `[DATE]`, `[MODEL NAME]`, live eval results (5.4), and UI screenshots (5.3 / Appendix B).
