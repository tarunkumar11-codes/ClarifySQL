# ClarifySQL

**ClarifySQL** is an Indian e-commerce Text-to-SQL system with an **execution-based Clarification Engine**. Users can ask database questions in **English or Hinglish**; when a question is ambiguous, ClarifySQL detects the ambiguity by running safe candidate SQL variants, shows **live outcome previews** for each interpretation, rewrites the question once the user picks, executes safe read-only SQL, and renders a table, a Plotly chart, and a plain-English explanation.

## Three Original Features

1. **Execution-Based Ambiguity Detection (Feature A)** — Generates multiple candidate SQL queries across prompt framings and temperatures, validates and executes each safely, and compares canonical result signatures. If execution outcomes meaningfully differ, the question is flagged as ambiguous even when an LLM thinks it is clear.
2. **Preview-Based Clarification (Feature B)** — Each clarification choice displays a live bounded preview (`summary_text` + sample rows) from the actual executed result so non-technical users pick by seeing outcomes.
3. **Indian Context Layer (Feature C)** —
   - **Indian Fiscal Year (April–March)** treated as a first-class `fiscal_year` ambiguity type (`FY25`, `2025`, `last year`, `Q1`).
   - **Hinglish-to-English normalization** before the pipeline (e.g. `pichle saal ki bikri`, `2 lakh`).
   - **INR lakh/crore (`L` / `Cr`) & Indian 2-2-3 digit formatting** in previews, tables, and explanations.

## Architecture

```mermaid
flowchart LR
    U["User Question (English / Hinglish)"] --> H["Hinglish Normalizer"]
    H --> G["Glossary Lookup (SQLite)"]
    S["Schema Reader (SQLAlchemy + Samples)"] --> C["Candidate SQL Generator (3 Variants)"]
    G --> C
    FY["Fiscal Year Ambiguity Detector"] --> C
    C --> V1["sqlglot AST Validator"]
    V1 --> RO1["Read-Only Executor (mode=ro + Timeout)"]
    RO1 --> CMP["Result Signature Comparator"]
    CMP -->|"1 distinct result"| EXP["Result Explainer + INR Formatter"]
    CMP -->|"2+ distinct results"| CLR["Preview-Backed Clarification UI/API"]
    CLR -->|"User picks option"| RW["Query Rewriter"]
    RW --> GEN["Final SQL Generator"]
    GEN --> V2["sqlglot Validator + Read-Only Executor"]
    V2 --> EXP
    EXP --> OUT["Table + Plotly Chart + Explanation"]
    OUT --> FB["Feedback Store (SQLite)"]
```

## Quickstart (Windows PowerShell)

```powershell
# 1. Activate the Python 3.12 virtual environment
.\.venv\Scripts\Activate.ps1

# 2. Configure .env from .env.example (set LLM_PROVIDER, model ID, and API key)
Copy-Item .env.example .env

# 3. Seed the synthetic Indian e-commerce SQLite database
python -m app.db.seed

# 4. Run the offline unit & integration test suite
python -m pytest -v
```

### Run the Streamlit Chat UI
```powershell
streamlit run app/ui/streamlit_app.py
```
*(Enable **Offline Demo Mode (FakeLLM)** in the sidebar to test end-to-end against `data/shop.db` without external API calls.)*

### Run the FastAPI Backend
```powershell
uvicorn app.api.main:app --reload
```
Open `http://127.0.0.1:8000/docs` for `/health`, `/api/schema`, `/api/ask`, `/api/clarify`, `/api/glossary`, `/api/feedback`, and `/api/feedback/stats`.

### Run ClarifyBench-IN Evaluation
```powershell
# Offline pipeline harness (FakeLLM, zero API cost)
python -m eval.run_eval --mode offline

# Live evaluation using your configured .env provider
python -m eval.run_eval --mode live --limit 10
```

### Docker (Minimal)
```powershell
docker build -t clarifysql .
docker run --rm -p 8501:8501 --env-file .env clarifysql
```

## Project Layout

- `app/config.py` — Validated Pydantic `Settings` (`SecretStr` API keys, `max_rows`, `query_timeout_s`)
- `app/db/` — Synthetic Indian e-commerce DB seeder (`seed.py`) & SQLAlchemy schema reader (`schema_reader.py`)
- `app/llm/` — Provider-agnostic HTTP LLM wrapper (`Gemini`, `OpenAI`, `Ollama`) with `tenacity` retries + `FakeLLMClient`
- `app/safety/` — `sqlglot` AST/token validator (`validator.py`) & read-only executor (`executor.py`)
- `app/baseline/` — Single-shot baseline Text-to-SQL (no clarification)
- `app/engine/` — Core clarification engine (`candidates.py`, `comparator.py`, `ambiguity.py`, `rewriter.py`, `orchestrator.py`)
- `app/indian/` — Hinglish normalizer, April–March fiscal-year detector, INR lakh/crore formatter
- `app/storage/` — Isolated SQLite glossary & feedback store (`data/clarifysql_meta.db`)
- `app/viz/` — Automatic Plotly chart selector (`charts.py`)
- `app/api/` & `app/ui/` — FastAPI server and Streamlit chat interface
- `eval/` — 40-question `ClarifyBench-IN` draft dataset and evaluation runner
- `docs/` — [VIVA_NOTES.md](docs/VIVA_NOTES.md) and [REFERENCES.md](docs/REFERENCES.md)
