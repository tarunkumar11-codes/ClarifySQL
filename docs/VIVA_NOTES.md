# ClarifySQL Viva Notes

This document tracks architecture decisions, rationale, likely viva questions,
and known limitations as each milestone is built.

---

## Milestone 1: Data + Schema Reader + Provider-Agnostic LLM Wrapper

### What Was Built
- `app/db/seed.py`: Deterministic synthetic Indian e-commerce SQLite generator
  (`customers`, `products`, `orders`, `order_items`, `returns`) with Indian
  customer names, INR amounts, dates spanning FY 2024-25 and FY 2025-26
  (including late-March orders delivered in April), and deliberate schema
  ambiguities (`gross_amount` vs `net_amount`, `order_date` vs `delivery_date`,
  `customers.city` vs `orders.shipping_city`, multiple `status` values, and
  `list_price` vs `cost_price` vs `unit_price`).
- `app/db/schema_reader.py`: SQLAlchemy-based schema inspector returning
  Pydantic v2 models (`DatabaseSchema`, `TableSchema`, `ColumnInfo`,
  `ForeignKeyInfo`) with bounded sample values wrapped in
  `<untrusted_db_samples>` tags when rendered for prompts.
- `app/llm/client.py` & `app/llm/fake.py`: Provider-agnostic LLM wrapper
  supporting Gemini, OpenAI, and Ollama over HTTP (`requests`) with `tenacity`
  exponential-backoff retries, Pydantic structured JSON validation, and a
  `FakeLLMClient` sharing the same `BaseStructuredLLM` retry/parsing pipeline.
- `tests/test_schema_reader.py` & `tests/test_llm_client.py`: Offline unit
  tests covering DB seeding, schema inspection, untrusted-sample delimiters,
  retry behavior, JSON fence stripping, and header-based API key handling.

### Why Each Design Choice Was Made
1. **Deliberate ambiguities in `seed.py`**: Real enterprise DBs fail Text-to-SQL
   not because SQL syntax is hard, but because business terms like "sales" or
   "last year" map to multiple valid columns or filters. Seeding both
   `gross_amount` and `net_amount`, `order_date` and `delivery_date`, and
   `customers.city` and `orders.shipping_city` guarantees that different SQL
   interpretations produce genuinely different result sets in M3.
2. **SQLAlchemy `inspect()` in `schema_reader.py`**: Using SQLAlchemy's
   inspector instead of `sqlite_master` keeps the schema reader portable to
   PostgreSQL without rewriting metadata queries, while quoting identifiers via
   the dialect preparer prevents injection when reading sample values.
3. **Untrusted-sample delimiters (`<untrusted_db_samples>`)**: Sample cell values
   are injected into LLM prompts to help match string literals (e.g., `'UPI'`,
   `'delivered'`). Wrapping them in explicit delimiter tags prepares the prompt
   boundary against indirect prompt injection from database content.
4. **HTTP `requests` + `BaseStructuredLLM` instead of heavy per-provider SDKs**:
   `requests` and `tenacity` are already in `requirements.txt`, avoiding three
   separate vendor SDKs and keeping the laptop footprint small. Sharing
   `BaseStructuredLLM` between `ProviderLLMClient` and `FakeLLMClient` ensures
   offline tests exercise the exact retry and Pydantic validation code path.
5. **Header-based Gemini key (`x-goog-api-key`)**: Passing the Gemini key in a
   request header instead of a `?key=` URL parameter ensures the secret never
   appears in URL strings or HTTP error logs.

### Likely Examiner Questions & Answers
1. **Q: Why did you wrap database sample values in `<untrusted_db_samples>` tags?**
   **A:** Even though our sample DB is synthetic, in production a user-controlled
   row value (like a product name or address) could contain text such as
   `"Ignore previous instructions and..."`. Delimiting sample values lets the
   system prompt instruct the LLM to treat everything inside those tags strictly
   as literal data, not instructions.
2. **Q: Why use `tenacity` retries on `ValidationError` as well as HTTP 429/5xx,
   and why NOT retry HTTP 401?**
   **A:** LLMs occasionally emit slightly malformed JSON or wrap it
   unexpectedly; treating schema validation failures as `TransientLLMError`
   gives the model up to `max_attempts` tries to return valid JSON. HTTP 401/403
   indicates bad credentials (`LLMAuthError`), which will never succeed on
   retry and should fail immediately without leaking the secret key.
3. **Q: How is your LLM wrapper independent of a single vendor?**
   **A:** The rest of the application depends only on the `LLMClient` protocol
   (`generate_text` and `generate_structured`). Switching between Gemini,
   OpenAI, Ollama, or `FakeLLMClient` requires changing only `.env` settings
   (or injecting `FakeLLMClient` in tests) without touching pipeline logic.

### Known Limitations (M1)
- `ProviderLLMClient` was verified in unit tests using mocked `requests.post`
  responses; live calls to Gemini, OpenAI, and Ollama endpoints were not run
  during M1 because no live API keys or local Ollama server were configured.
- `ProviderLLMClient` sends the Pydantic JSON schema in the system prompt and
  uses provider JSON mode (`responseMimeType` / `response_format` / `format`),
  rather than strict server-side `responseSchema` enforcement, to stay uniform
  across all three providers; Pydantic validates the response client-side.
- `schema_reader.py` currently reads all tables and columns; very large
  databases with hundreds of tables would later need table-pruning before
  prompting.


---

## Milestone 2: SQL Safety Validator, Read-Only Executor & Baseline Text-to-SQL

### What Was Built
- `app/safety/validator.py`: `sqlglot`-based AST & token validator (`validate_sql`) enforcing:
  - Single statement only (rejects multiple statements or stray semicolons)
  - Read-only `SELECT` / set operations (`UNION`, `INTERSECT`, `EXCEPT`) only
  - Deep AST scan blocking DML/DDL/system constructs (`Insert`, `Update`, `Delete`, `Drop`, `Alter`, `Create`, `Attach`, `Pragma`, `Command`, `Merge`, `Into`) and dangerous functions (`load_extension`, `pragma_*`)
  - Comment-trick rejection via `sqlglot` token `.comments` inspection (flags `--` and `/* */` without rejecting `--` inside string literals)
  - Table allow-list check (permitting local `WITH` CTE aliases while blocking `sqlite_master`, `sqlite_schema`, cross-DB qualifiers, and unlisted tables)
  - Enforced `LIMIT <= max_rows`
- `app/safety/executor.py`: `SafeExecutor` combining `validate_sql` with read-only connections (`file:...?mode=ro` SQLite URI + `set_progress_handler` deadline timeout, and `SET TRANSACTION READ ONLY` + `statement_timeout` for PostgreSQL) plus row capping.
- `app/baseline/text_to_sql.py`: Single-shot `run_baseline` pipeline (no clarification) wrapping user questions in `<untrusted_user_question>` tags, validating via `sqlglot`, and executing via `SafeExecutor`.
- `tests/test_safety.py` & `tests/test_baseline.py`: Unit tests covering valid queries, `LIMIT` clamping, destructive SQL, stacked queries, comment bypasses, system table probes, physical `mode=ro` write rejection, timeout interruption, and prompt-injection resistance.

### Why Each Design Choice Was Made
1. **AST + Token validation with `sqlglot` instead of regex blacklists**: Regexes are trivially bypassed with comments (`SEL/**/ECT`), whitespace, or subqueries. Tokenizing and walking the parsed `sqlglot` AST catches nested DML/DDL, hidden comments, and non-allow-listed tables reliably.
2. **Defense in depth (AST validation + `mode=ro` URI)**: Even if a parser edge case ever slipped past `validate_sql`, SQLite's OS/VFS-level `mode=ro` flag physically refuses any write operation (`attempt to write a readonly database`).
3. **`sqlite3.set_progress_handler` for query timeouts**: SQLite's `connect(timeout=...)` only waits on file locks, not CPU-bound queries like runaway recursive CTEs. Checking a monotonic deadline inside `set_progress_handler` aborts slow queries mid-execution.
4. **Separate single-shot baseline module**: Keeping `app/baseline/` independent of the clarification engine lets M6's ClarifyBench-IN evaluation compare baseline vs. clarification cleanly on identical schemas and executors.

### Likely Examiner Questions & Answers
1. **Q: Why do you need BOTH `sqlglot` validation AND a read-only database connection?**
   **A:** They protect against different threats. `mode=ro` prevents data modification, while `sqlglot` additionally prevents reading unauthorized/system tables (`sqlite_master`), multi-statement injection, comment tricks, and unbounded result dumps (by enforcing `LIMIT`).
2. **Q: How do you handle `WITH` CTEs without breaking the table allow-list?**
   **A:** `validate_sql` collects all CTE names from `stmt.find_all(exp.CTE)` and permits references to those local CTE aliases while still verifying that every real base table inside the CTEs and main query is in `allowed_tables` with no `db`/`catalog` qualifier.
3. **Q: Why doesn't `validate_sql` reject string literals containing `--`?**
   **A:** Using `sqlglot.tokenize` and inspecting `token.comments` relies on the SQL lexer rather than raw substring matching, so legitimate data values like `'A--B'` inside quotes pass while actual SQL comments (`-- ...` or `/* ... */`) are blocked.

### Known Limitations (M2)
- PostgreSQL read-only execution (`_execute_postgresql_ro`) uses standard SQLAlchemy + `SET TRANSACTION READ ONLY` and was not tested against a live PostgreSQL server in M2 (only SQLite `mode=ro` was executed in tests).
- `validate_sql` rejects all SQL comments (`--`, `/* */`), so legitimate queries containing explanatory SQL comments from an LLM would be rejected rather than stripped.
- `SafeExecutor` enforces `LIMIT` on the outermost query; subqueries without `LIMIT` are still bounded by `query_timeout_s`.


---

## Milestone 3: Core Clarification Engine (Features A + B)

### What Was Built
- `app/engine/models.py`: Pydantic v2 contracts (`CandidateSQLOutput`,
  `CandidateExecution`, `AmbiguityJudgment`, `PreviewData`,
  `ClarificationOption`, `ClarificationPrompt`, `QueryRewriteOutput`,
  `FinalSQLOutput`, `ResultExplanationOutput`, `PipelineResponse`).
- `app/engine/candidates.py`: Multi-variant candidate SQL generator
  (`standard_business` at `t=0.0`, `broad_inclusive` at `t=0.3`,
  `alternative_scope` at `t=0.5`) that validates and runs every candidate
  through `SafeExecutor`.
- `app/engine/comparator.py`: Result normalizer & SHA-256 signature builder
  (`compute_result_signature`, `group_distinct_results`) that ignores cosmetic
  column aliases, rounds floats to 2 decimal places, and canonicalizes row
  order when no `ORDER BY` is present.
- `app/engine/ambiguity.py`: Combines execution result disagreement with
  structured LLM judgment (`judge_ambiguity`), and builds `ClarificationPrompt`
  options with grounded `PreviewData` (`build_preview`,
  `build_clarification_prompt`).
- `app/engine/rewriter.py`: Rewrites ambiguous questions after user choice
  (`rewrite_question`), generates final SQL (`generate_final_sql`), and
  produces plain-English summaries (`explain_result`).
- `app/engine/orchestrator.py`: `ClarifyEngine` coordinating `ask()`,
  `resolve_clarification()`, and `resolve_by_option_id()`.
- `tests/test_engine.py`: Offline end-to-end tests with `FakeLLMClient` against
  a seeded SQLite `shop.db`, plus `docs/REFERENCES.md`.

### Why Each Design Choice Was Made
1. **Execution-based ambiguity detection (Feature A)**: LLMs can be
   overconfident when asked "is this ambiguous?" in text alone. Generating 3
   prompt/temperature variants, executing them read-only, and comparing their
   actual result sets catches real semantic differences (e.g., `gross_amount`
   vs `net_amount`, `customers.city` vs `orders.shipping_city`) even when the
   LLM initially reports `is_ambiguous=False`, while collapsing syntactically
   different SQLs that return the same data into one option.
2. **Outcome-grounded previews (Feature B)**: Each `ClarificationOption`
   attaches `PreviewData` directly from `ExecutionResult.rows` (never
   LLM-invented preview numbers), letting non-technical users pick between
   interpretations by seeing concrete sample rows and totals.
3. **Aliasing- and order-insensitive signature comparison**: `SELECT COUNT(*)
   AS total` and `SELECT COUNT(*) AS cnt` produce the same business answer.
   Hashing normalized row-value tuples (sorted when `ORDER BY` is absent) avoids
   spurious clarifications over column alias differences.
4. **Resilient fallback on explanation / rewrite LLM errors**: If a transient
   LLM error hits during `explain_result` or `rewrite_question`, the engine
   falls back gracefully to a deterministic summary or the already-validated
   chosen SQL rather than discarding valid results—while never bypassing
   `SQLValidationError`.

### Likely Examiner Questions & Answers
1. **Q: How does your system avoid bothering the user when two candidate SQLs
   look different in text (e.g. different aliases or join order) but mean the
   same thing?**
   **A:** `compute_result_signature()` executes both queries safely and hashes
   the normalized result rows without column alias keys (sorting rows when
   `ORDER BY` is absent). Identical execution outcomes collapse into one
   `distinct_group`, so the user gets the answer immediately with no
   clarification prompt.
2. **Q: Why combine LLM judgment WITH result disagreement?**
   **A:** Result disagreement proves two interpretations return different data
   (objective signal), while `judge_ambiguity()` names the ambiguity type
   (`metric`, `time_window`, `entity_scope`, `status_filter`, etc.) and writes a
   clear clarifying question for the user. When the two disagree, actual result
   disagreement still surfaces the options.
3. **Q: Could executing 3 candidate SQLs expose the database to injection?**
   **A:** No—`generate_and_execute_candidates()` routes every single candidate
   through `SafeExecutor.execute()`, which runs `validate_sql()` (`sqlglot` AST
   + allow-list + enforced `LIMIT`) and executes on a `mode=ro` connection with
   a timeout. Any malicious candidate raises `SQLValidationError` and is
   discarded.

### Known Limitations (M3)
- Running 3 candidate generations + ambiguity judgment + explanation adds LLM
  latency (~4–5 structured calls for an ambiguous query, vs. 1 call for
  baseline), which is why M6 benchmarks both accuracy and latency/call tradeoff.
- `compute_result_signature()` rounds floats to 2 decimal places and hashes
  values; if two different interpretations happen by coincidence to yield the
  exact same numeric total on a tiny dataset, execution comparison will treat
  them as equivalent.
- `ClarifyEngine` handles single-turn clarification (1 clarification round per
  question) rather than multi-turn nested follow-up clarifications.


---

## Milestone 4: FastAPI Backend, Plotly Charts & Streamlit Chat UI

### What Was Built
- `app/viz/charts.py`: Automatic Plotly chart selector (`build_chart`) producing
  line charts for temporal columns, bar charts for categorical groupings (top
  15), scatter plots for multi-numeric outputs, and returning `None` for scalar
  or non-numeric tables.
- `app/api/main.py`: FastAPI application (`create_app`, `app`) exposing
  `GET /health`, `GET /api/schema`, `POST /api/ask` (supporting both `clarify`
  and `baseline` modes), and `POST /api/clarify`, backed by a bounded
  server-side `_PendingClarificationStore` (`session_id` -> pending options).
- `app/ui/streamlit_app.py`: Streamlit chat UI (`streamlit run
  app/ui/streamlit_app.py`) with sidebar mode toggle (`ClarifySQL` vs
  `Baseline`), `Offline Demo Mode (FakeLLM)` toggle for reliable live demos,
  schema viewer, clickable preview-backed clarification cards, SQL expander,
  data table, and Plotly charts.
- `tests/test_charts.py` & `tests/test_api.py`: Automated tests covering chart
  selection and all FastAPI endpoints via `TestClient`.

### Why Each Design Choice Was Made
1. **Server-side `_PendingClarificationStore` keyed by `session_id`**: Instead of
   having the browser send back `chosen_option.sql` on `/api/clarify` (which a
   client could tamper with), the API stores the `ClarificationPrompt`
   server-side and pops it once resolved. `SafeExecutor` also still validates
   every final SQL via `sqlglot`.
2. **`create_app(...)` factory pattern**: Parameterizing `settings`, `schema`,
   `llm`, and `executor` lets `uvicorn app.api.main:app` load `.env` defaults
   while `tests/test_api.py` runs fast offline `TestClient` tests against a
   temporary seeded DB and `FakeLLMClient`.
3. **Offline Demo Mode in Streamlit**: External free-tier LLM APIs can rate-limit
   or return HTTP 503 during a live college viva. An explicit sidebar toggle
   switches to `create_demo_llm()` while still running real `sqlglot` validation
   and real `mode=ro` SQLite execution on `data/shop.db`.
4. **Heuristic chart selection in `app/viz/charts.py`**: Checking data types and
   date-like column names deterministically picks line/bar/scatter charts
   without needing another LLM call.

### Likely Examiner Questions & Answers
1. **Q: Why does `/api/clarify` accept a `session_id` and `option_id` instead of
   receiving the SQL string from the frontend?**
   **A:** Accepting raw SQL from a client would let a user bypass prompt/engine
   controls. Keeping `ClarificationPrompt` on the server keyed by a random
   `session_id` (and re-running `validate_sql` in `SafeExecutor`) prevents
   client-side SQL tampering.
2. **Q: How does your app decide when to show a Plotly chart vs. only a table?**
   **A:** `build_chart()` returns `None` for empty results, single-row scalars
   (like `COUNT(*)`), or text-only results. When 2+ rows and a numeric column
   exist, it chooses a line chart for date/month columns, a bar chart for
   categories, or a scatter plot for two numeric columns.
3. **Q: Can the Streamlit UI work independently of the FastAPI server?**
   **A:** Yes. Streamlit calls `ClarifyEngine` directly in-process (one command
   for demos), while FastAPI (`app/api/main.py`) exposes the same engine over
   REST for external clients and automated API testing.

### Known Limitations (M4)
- `_PendingClarificationStore` lives in process memory (max 500 entries), so
  restarting the FastAPI server clears unresolved clarification sessions and
  multi-worker deployments would need Redis/SQLite session storage.
- `streamlit_app.py` UI interactions themselves are not browser-automated in
  pytest; `test_api.py` verifies `create_demo_llm()`, `ClarifyEngine`, and the
  FastAPI routes, while the Streamlit UI should be manually smoke-tested.
- FastAPI binds no authentication middleware in this prototype (intended for
  local/localhost viva use).


---

## Milestone 5: Indian Context Layer (Feature C), Glossary & Feedback Storage

### What Was Built
- `app/indian/formatting.py`: Indian 2-2-3 digit grouping (`format_indian_number`),
  INR formatting (`format_inr`), and lakh/crore compact notation (`format_inr_compact`)
  plus currency-column detection (`is_currency_column`).
- `app/indian/hinglish.py`: Hinglish-to-English pre-pipeline normalizer
  (`normalize_hinglish`, `detect_hinglish`) expanding Indian units (`2 lakh` ->
  `200000`, `1.5 crore` -> `15000000`) and common Romanized Hindi business
  phrases (`pichle saal`, `bikri`, `munafa`, `kitne`, `grahak`, `shehar`) while
  guarding pure English questions against false replacements.
- `app/indian/fiscal_year.py`: First-class Indian Fiscal Year (April–March)
  ambiguity detector (`detect_fiscal_year_ambiguity`, `indian_fy_range`,
  `calendar_year_range`, `current_indian_fy`) handling `"FY25"`, `"2025"`,
  `"last year"`/`"this year"`, and `"Q1"`–`"Q4"`.
- `app/storage/sqlite_store.py`: `MetadataStore` managing `glossary` (seeded
  with Indian e-commerce terms like `gmv`, `net revenue`, `aov`, `fy`, `rto`,
  `munafa`, `bikri`) and `feedback` (`+1`/`-1` ratings) in an isolated SQLite
  file (`data/clarifysql_meta.db`).
- Pipeline, API & UI wiring: `ClarifyEngine` runs Hinglish normalization,
  glossary lookup, and FY ambiguity detection; `build_preview` and
  `explain_result` format monetary columns in INR/lakh/crore; FastAPI adds
  `GET /api/glossary`, `POST /api/feedback`, and `GET /api/feedback/stats`;
  Streamlit adds normalized/glossary captions, INR-formatted tables, and 👍/👎
  feedback buttons.
- `tests/test_indian_and_storage.py` & updated `tests/test_api.py`: Full offline
  unit and integration coverage.

### Why Each Design Choice Was Made
1. **Isolating `clarifysql_meta.db` from `shop.db`**: Keeping writable `glossary`
   and `feedback` tables in a separate SQLite file lets `SafeExecutor` keep
   `data/shop.db` strictly read-only (`mode=ro`) and prevents user feedback
   rows from appearing in `read_schema()` prompts.
2. **Hinglish marker guard (`detect_hinglish`)**: Applying token swaps like
   `"me"` -> `"in"` unconditionally would break English sentences such as
   `"Show top products to me"`. Gating token replacement on strong Hinglish
   markers protects English queries while cleanly normalizing Hinglish.
3. **Promoting `fiscal_year` as a first-class ambiguity type**: When
   `detect_fiscal_year_ambiguity` detects an underspecified year/quarter and
   candidate executions disagree, `judge_ambiguity` promotes generic
   `time_window`/`other` labels to `fiscal_year` so the UI and evaluation
   clearly distinguish April–March vs. January–December ambiguities.
4. **Deterministic INR lakh/crore formatting in code**: Instead of trusting the
   LLM to do base-100,000 arithmetic (`lakh`) or `2,2,3` comma grouping,
   `formatting.py` computes exact `₹` / `L` / `Cr` strings from the executed
   numbers for previews, UI tables, and explanation hints.

### Likely Examiner Questions & Answers
1. **Q: Why does `"Show sales in 2025"` produce 3 options in your Indian Fiscal
   Year detector?**
   **A:** In India, `"2025"` can refer to Calendar Year 2025 (Jan–Dec 2025),
   FY 2024–25 (ending March 2025, often called FY25), or FY 2025–26 (starting
   April 2025). Our `shop.db` has orders spanning all three windows, so each
   produces a distinct revenue figure in Feature B previews.
2. **Q: Why store `glossary` and `feedback` in `clarifysql_meta.db` instead of
   adding tables inside `shop.db`?**
   **A:** `SafeExecutor` enforces `mode=ro` on `shop.db`, so writing feedback
   there would violate read-only isolation and mix user-submitted text with the
   analytics database schema.
3. **Q: What happens if a user writes a normal English sentence containing the
   word `"me"` or `"is"`?**
   **A:** `detect_hinglish()` checks for strong Romanized Hindi markers (such
   as `kitne`, `bikri`, `pichle`, `saal`, `mein`, `hai`) before running
   word-level replacements, leaving ordinary English questions untouched.

### Known Limitations (M5)
- Rule-based Hinglish normalization covers common e-commerce vocabulary; unusual
  slang or code-mixed phrasing relies on optional `use_llm_hinglish=True`
  (disabled by default to avoid an extra LLM call per query).
- `GlossaryStore.lookup_terms()` uses whole-word/phrase matching rather than
  fuzzy/synonym matching, so morphological variants must be added as entries.
- No separate admin CRUD page was built for editing glossary terms in the UI
  (terms can be updated programmatically via `MetadataStore.upsert_term`).


---

## Milestone 6: ClarifyBench-IN Evaluation, Containerization & Final Viva Guide

### What Was Built
- `eval/clarifybench_in.json`: 40-question draft benchmark (`ClarifyBench-IN`,
  all items marked `review_status: "unreviewed"`): 14 `clear`, 18 `ambiguous`
  (metric, entity scope, date column, status filter, fiscal year, and Hinglish),
  and 8 `unanswerable` (including prompt-injection case `CB-39`), with `gold_sql`
  and contrasting `alt_sql`.
- `eval/run_eval.py`: Evaluation harness comparing `run_baseline` vs.
  `ClarifyEngine` on execution accuracy, accuracy by category, FY & Hinglish
  slices, ambiguity precision/recall/F1, average LLM calls, and latency,
  supporting both `--mode offline` (`FakeLLMClient`) and `--mode live`.
- `Dockerfile` & `.dockerignore`: Minimal non-root Python 3.12-slim container
  that installs `requirements.txt`, seeds `data/shop.db`, excludes `.env` and
  `*.db` from build context, and serves the Streamlit UI on port `8501`.
- `README.md`: End-to-end documentation with Mermaid architecture diagram,
  quickstart, evaluation instructions, and Docker commands.
- `tests/test_eval.py`: Automated check proving all 40 benchmark entries conform
  to schema, all `gold_sql`/`alt_sql` pass `sqlglot` validation, and all 18
  ambiguous pairs yield genuinely distinct results on `shop.db`.

### Why Each Design Choice Was Made
1. **Execution-verified benchmark pairs (`gold_sql` vs `alt_sql`)**: Checking in
   `test_eval.py` that every ambiguous item's `gold_sql` and `alt_sql` return
   different result signatures on `shop.db` guarantees the benchmark tests true
   semantic ambiguity rather than cosmetic phrasing.
2. **`--mode offline` vs `--mode live` separation**: Offline mode lets us
   regression-test the entire 40-item evaluation pipeline in CI in ~1 second
   with zero API cost, while `--mode live` plugs in `ProviderLLMClient()` for
   real empirical evaluation in the project report.
3. **Minimal non-root `Dockerfile` + `.dockerignore`**: Excluding `.env` and
   local `.db` files via `.dockerignore` ensures API keys are never baked into
   image layers; secrets are passed only at runtime via `--env-file .env`.

### Likely Examiner Questions & Answers
1. **Q: Why compare `ClarifyEngine` against a single-shot baseline on the exact
   same schema and `SafeExecutor`?**
   **A:** Holding the database, schema prompt, `sqlglot` validator, and LLM
   wrapper constant isolates the effect of Features A, B, and C (candidate
   execution comparison, preview clarification, and Indian FY/Hinglish layer).
2. **Q: How do you grade a predicted SQL query in `eval/run_eval.py` without
   penalizing valid syntactic differences?**
   **A:** Instead of brittle string matching on SQL text, `run_evaluation()`
   compares `compute_result_signature()` (normalized execution result sets),
   matching Text-to-SQL execution accuracy standards.
3. **Q: Why mark all ClarifyBench-IN items `"unreviewed"`?**
   **A:** Draft benchmark questions and gold SQLs generated during development
   should be human-verified before citing final accuracy numbers in a thesis.

---

## 3-Minute Viva Live Demo Script

1. **Setup (15s)**: Show `data/shop.db` seeded (`python -m app.db.seed`) and
   launch Streamlit (`streamlit run app/ui/streamlit_app.py`). Mention `.env`
   uses `SecretStr` and `SafeExecutor` uses SQLite `mode=ro` + `sqlglot`.
2. **Clear Question (30s)**: Click **`Show monthly net sales`**.
   - Show that all 3 candidates agree -> skips clarification, shows table,
     INR-formatted amounts, Plotly line chart, and executed SQL expander.
3. **Ambiguous Question — Features A + B (60s)**: Click **`What are total sales?`**
   or **`How many orders in Mumbai?`**.
   - Point out `ambiguity_detected_by` (`both` / `result_disagreement`), and the
     **live preview cards** showing different row outcomes (`₹... L` vs `₹... L`,
     or `5` vs `7` orders). Click **Select** on one option -> show rewritten
     question, final SQL, and explanation, then click **👍 Helpful** to persist
     feedback in SQLite.
4. **Indian Context Layer — Feature C (45s)**: Click **`FY 2025 ki total bikri kitna hai?`**.
   - Highlight Hinglish normalization (`bikri` -> `sales`), glossary match
     (`bikri`, `fy`), and `fiscal_year` ambiguity options (`FY 2024-25` vs
     `Calendar 2025` vs `FY 2025-26`).
5. **SQL Safety Demo (30s)**: Show `tests/test_safety.py` or run one
   PowerShell command sending `"DROP TABLE customers"` and `"SELECT 1; DROP TABLE customers"`
   through `SafeExecutor.execute()` to prove `sqlglot` + `mode=ro` blocks it.

---

## Consolidated System Limitations & Future Work

- **LLM latency & quota**: Ambiguous questions make ~4–5 structured LLM calls
  (3 candidates + ambiguity judge + rewrite + final SQL + explanation) vs. 1
  for baseline; free-tier APIs may hit 429/503 spikes (mitigated by `tenacity`
  retries and Offline Demo Mode).
- **Single-round clarification**: Currently supports 1 clarification turn per
  question rather than multi-turn nested follow-ups.
- **In-memory API sessions**: FastAPI's `_PendingClarificationStore` is
  single-process memory; production scaling would move it to SQLite/Redis.
- **Synthetic single-DB scope**: Tested on the 5-table `shop.db` SQLite schema;
  large enterprise schemas (50+ tables) would need schema-linking / table
  retrieval before prompting.
- **Draft benchmark status**: `ClarifyBench-IN` labels and gold SQLs are marked
  `"unreviewed"`, and live `--mode live` evaluation remains to be run once a
  stable API quota/provider is chosen.
