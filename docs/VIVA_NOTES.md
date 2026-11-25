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
