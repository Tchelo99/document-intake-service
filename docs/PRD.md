# PRD — Document Intake Service (supplier invoices)

| | |
|---|---|
| Status | v1.0, approved by the author on 2026-11-26 |
| Date | 2026-11-26 |
| Context | Cognivra AIX practical test, AI-native software engineer (brief v0.1, November 2026) |
| Timebox | 180 minutes of build work (about 20 already spent on setup) |
| Related | `CLAUDE.md` (locked decisions), `docs/QUESTIONS.md` (open questions for Cognivra), `docs/SPEC.md` (build contract, Phase 1), `docs/DECISIONS.md` (decision records, Phase 1) |

How to read this document: section 1 says what we build and how we know it worked. Section 2 says who uses it and what "done" means for each story. Section 3 draws the line between the LLM and the code and defines how quality is measured. Section 4 is the technical contract (API, data, rules, integrations). Section 5 is the delivery plan, the roadmap after the test, and the risks. Appendix A traces every brief requirement to this document; Appendix B lists decisions made while drafting, confirmed by the author.

---

## 1. Executive Summary

### Problem Statement

Supplier invoices arrive as free text in many layouts, languages, number formats, date formats and currency symbols, so turning them into structured records is manual, slow and error-prone. Copying them blindly is risky: an invoice whose figures do not add up, or whose date is impossible, must be caught before it reaches accounts payable, not after it has been paid.

### Proposed Solution

A containerised HTTP service that takes one invoice as plain text, uses an LLM (DeepSeek, model `deepseek-flash`, version DeepSeek-V4.1-Flash-1017) only to **transcribe** the fields as written, then uses deterministic Python code to normalise them (dates, ISO 4217 currency, 2-decimal money) and to **decide** acceptance against the brief's validation rule. Every result, accepted, rejected or failed, is stored in PostgreSQL with its reasons and its audit trail; every document is traced in a self-hosted Langfuse, and one command measures accuracy and cost on the 10 sample invoices.

### Success Criteria

Measured by `make eval` on the 10 samples in `data/samples/` (live DeepSeek run, prompt `v1` or later):

| # | KPI | Target | How measured |
|---|---|---|---|
| SC-1 | Status accuracy | **10/10** (`accepted` / `rejected` matches `expected.json`) | `status` field accuracy in the eval report |
| SC-2 | False accepts (expected `rejected`, returned `accepted`) | **0** | false-accept count in the eval report |
| SC-3 | Per-field accuracy | **≥ 9/10 for every scored field**: `supplier_name`, `invoice_number`, `invoice_date`, `currency`, `total`, `tax_amount`, `line_items`, `status` | per-field table in the eval report and Langfuse run scores |
| SC-4 | Cost and latency visibility | Cost per document (mean and total, USD) and latency (p50, max) **printed on every eval run** and stored for every processed invoice | eval report; `invoices.cost_usd`, `invoices.latency_ms` |
| SC-5 | One-command operation | `make up` brings `api` and `db` to `healthy` and `GET /health` returns 200; `make eval` prints the full report, even with Langfuse unreachable | Phase 0 and Phase 5 "done when" checks |

The 10 samples are a smoke test, not a benchmark: 10 items cannot separate a 90% system from a 99% one. SC-1 to SC-3 prove the pipeline handles every known trap; they do not prove production accuracy. Every miss is reviewed one by one (section 3.4).

---

## 2. User Experience & Functionality

### 2.1 User Personas

| Persona | Who | Goals | What they touch |
|---|---|---|---|
| **AP clerk** | Accounts-payable operator who today retypes invoices into the finance system | Get the fields without retyping; see at a glance whether an invoice can be booked; understand exactly why one was refused | UI: Process and History pages |
| **Integrating system** | Downstream ERP / AP workflow, built by an integration developer | A stable JSON contract; a clear distinction between "business rejection" and "technical failure"; machine-readable reasons | `POST /api/invoices`, `GET /api/invoices`, `GET /api/invoices/{id}` |
| **AI engineer (service owner)** | The person who builds and maintains the extraction | Measure accuracy and cost per field; compare a prompt or model change against a baseline; find the step that caused a miss | `make eval`, Evaluation page, Langfuse traces and dataset runs |
| **Cognivra reviewer** | Assessor in the 45-minute review call | Start the service with one command; verify every brief requirement; watch a small change made live with the agent | `make up`, `make eval`, README, PRD/SPEC, the code |

### 2.2 User Stories and Acceptance Criteria

**US-1 — Submit an invoice through the API**
As an integrating system, I want to send an invoice's text to one endpoint and receive its structured fields and a decision, so that I can book accepted invoices and route rejected ones without parsing text myself.

1. `POST /api/invoices` with JSON body `{"text": "<invoice text>", "source_name": "<optional label>"}` returns HTTP **200** with `status` = `accepted` or `rejected` and the response body defined in section 4.2.
2. The body always contains `supplier_name`, `invoice_number`, `invoice_date`, `currency`, `total`, `tax_amount` and `line_items` (each with `description`, `quantity`, `unit_price`, `amount`); fields that are not on the invoice are `null`, never invented.
3. A rejected invoice has a non-empty `rejection_reasons` list; each reason has a `code`, a `field` (or `null`) and a human-readable `message`.
4. Empty or whitespace-only `text`, text over `MAX_INVOICE_CHARS` (default 20,000) characters, or a malformed body returns HTTP **422** with the uniform error shape (section 4.2.5); nothing is stored.
5. If the LLM output cannot be turned into a valid extraction after one repair retry, or the LLM API is unreachable, the response is HTTP **502** with code `extraction_failed` or `llm_unavailable`, and a record with status `failed` is stored; its `id` is returned in the error body.
6. Every 200 and 502 response carries the stored record's `id`; `GET /api/invoices/{id}` returns the same body.
7. Submitting the same text twice creates two records (each submission is an audit event); both carry the same `text_sha256`.

**US-2 — Submit an invoice through the UI (paste or pick a sample)**
As an AP clerk, I want to paste an invoice or pick one of the samples and process it without leaving the page, so that I can check an invoice in seconds.

1. The Process page (`/`) has a labelled textarea, a sample picker listing `invoice_01.txt` to `invoice_10.txt`, and a "Process" button.
2. Choosing a sample fills the textarea with that file's exact content (HTMX request, no full page reload).
3. "Process" sends the text through the same pipeline as the API (source recorded as `ui`) and swaps the result panel in place (HTMX, no full reload); a loading indicator is shown while the request runs.
4. Empty text shows an inline validation message next to the textarea; no request reaches the LLM.
5. Every control is reachable and operable with the keyboard alone (Tab / Shift+Tab / Enter / Space), with a visible focus ring.
6. A `failed` result shows the error code and message in the result panel, not a blank page or a stack trace.

**US-3 — See the extracted fields beside the original text**
As an AP clerk, I want to see what the service extracted next to the invoice it read, so that I can verify a value without hunting for it.

1. On screens ≥ 1024 px wide, the result panel shows the original text (monospace, whitespace preserved) on the left and the extracted fields on the right; below 1024 px they stack vertically.
2. Header fields show the normalised value and, for date and currency, the value as written (for example `2026-11-03` with "written: 03/11/2026"; `USD` with "written: US$").
3. Line items are shown in a table with columns description, quantity, unit price, amount, in invoice order; negative amounts (discounts) are shown with a minus sign.
4. Money is shown with exactly 2 decimals and the ISO currency code.
5. Cost (USD, 6 decimals), latency (ms), model, prompt version and a link to the Langfuse trace are shown under the result.

**US-4 — See why an invoice was rejected (per-rule checklist)**
As an AP clerk, I want a checklist of every validation rule with a pass or fail mark, so that I know exactly what to fix or chase with the supplier.

1. The result panel shows a status badge: green "Accepted", red "Rejected" or grey "Failed"; the badge also carries the word, so colour is not the only signal.
2. Below it, a checklist lists every rule in section 4.4.2 with a pass or fail mark and, for failures, the reason message (for example "Line items plus tax do not add up to the stated total: 3,860.00 + 579.00 = 4,439.00, stated 4,539.00, difference -100.00").
3. All failing rules are listed, not only the first.
4. Warnings (section 4.4.3) are listed separately under "Warnings", clearly marked as not affecting acceptance.

**US-5 — Browse and filter history**
As an AP clerk, I want to browse processed invoices and filter them by status, so that I can find the rejected ones to follow up.

1. The History page (`/history`) lists records newest first with columns: status, supplier, invoice number, total, currency, invoice date, processed at (UTC).
2. A status filter offers All / Accepted / Rejected / Failed; changing it refreshes the table through HTMX and updates the URL query (`?status=rejected`) so the view can be bookmarked.
3. Records created by eval runs are hidden by default; a "Show eval records" checkbox includes them.
4. The list shows 50 records per page, with next / previous links.
5. Clicking a row opens `/history/{id}`, which shows the same result panel as the Process page (US-3, US-4) for that stored record.

**US-6 — Run the evaluation and read the report**
As the AI engineer, I want one command that runs the 10 samples and prints accuracy per field and cost per document, so that I know whether a change made things better or worse.

1. `make eval` runs `python -m app.eval` in the `api` container against the live LLM; `make eval-replay` runs the same evaluation from the recorded LLM responses in `tests/fixtures/llm_responses/` (no API cost, deterministic).
2. The printed report (rendered with `rich`, no colour when `NO_COLOR` is set) contains every metric in section 3.4.4, and lists every miss with file, field, expected value and actual value.
3. The command exits with code 0 when the run completes, whatever the accuracy; it exits non-zero only when the run itself cannot complete (no samples, database unreachable).
4. The run is stored in PostgreSQL (`eval_runs`, `eval_results`) and, when Langfuse is reachable, as a Langfuse dataset run named `<model>-<prompt_version>-<git_sha>` (suffix `-replay` in replay mode) with one score per field per item.
5. If Langfuse is unreachable, the report is still printed and stored in PostgreSQL, with a one-line warning "Langfuse unreachable: run not recorded in Langfuse".
6. The Evaluation page (`/evaluation`) shows the latest run: accuracy per field as horizontal bars with the value written as text, false accepts / false rejects, cost per document, latency, the per-invoice misses table (expected vs actual), and a link to the Langfuse dataset run.

**US-7 — Follow a document's trace in Langfuse**
As the AI engineer, I want each processed document to have one Langfuse trace, so that I can see the exact prompt, LLM output, tokens, cost and the step where it went wrong.

1. Each processed document (API, UI or eval) produces exactly one trace with spans `intake`, `extract`, `normalise`, `validate`, `persist` (section 4.7).
2. The `extract` span is an LLM generation carrying model, prompt version, input, raw output, token usage (cache hit, cache miss, output) and cost in USD; a repair retry appears as a second generation inside `extract`.
3. The trace id is stored on the invoice record and returned in `meta.trace_id`; the UI shows it as a link to `{LANGFUSE_UI_URL}/project/{LANGFUSE_PROJECT_ID}/traces/{trace_id}`.
4. If Langfuse is unreachable, processing still succeeds; `trace_id` is `null` and a warning is logged once per request.

**US-8 — Start the whole service with one command**
As a Cognivra reviewer, I want to start everything with one command, so that I can review the service without setup work.

1. After `cp .env.example .env` and filling in the LLM and Langfuse keys, `make up` (`docker compose up -d --build`) builds and starts `api` and `db`.
2. Within 90 seconds, `docker compose -p document-intake ps` shows both services `healthy`.
3. `curl -fsS http://localhost:8090/health` returns HTTP 200 with `{"status": "ok", "database": "ok", "langfuse": "ok" | "unreachable"}`; Langfuse unreachable does not make the service unhealthy.
4. The database schema is created automatically from `db/init.sql` on first start; no manual step.
5. `make down` stops everything; the data volume survives a restart.

**US-9 — Compare two runs**
As the AI engineer, I want to compare a new prompt or model with the baseline, so that I accept a change only when it does not make things worse.

1. Each eval run is identified by model, prompt version and git sha, all stored in `eval_runs` and in the Langfuse run name and metadata.
2. Two runs can be compared side by side in Langfuse (dataset runs view) per field and per item.
3. The acceptance rule for a change is defined in section 3.3.

**US-10 — Make a small change live (review call)**
As a Cognivra reviewer, I want a small change to touch few, obvious places, so that it can be made and verified with the agent inside the call.

1. Adding a currency symbol is one entry in the currency map plus one unit test.
2. Adding or changing a validation rule is one function in `app/validation/` plus its registration in the rule list and its unit tests; the UI checklist picks it up without template changes.
3. Adding an extracted field touches, in this order: the raw extraction schema, a new prompt file (`extract_v2.md`, `PROMPT_VERSION=v2`), normalisation, the output model, `db/init.sql`, the API response, the UI template, tests. `docs/SPEC.md` lists these change points.
4. After any of these, `make check` passes and `make eval-replay` (or `make eval` for prompt changes) shows no regression.

### 2.3 User Flows

**Process page (`/`)**

1. User opens `/`. The page shows the input form on the left and an empty result panel with the hint "Paste an invoice or pick a sample".
2. User either pastes text into the textarea, or picks a sample from the select list; the textarea is filled with the sample's text (HTMX `GET /ui/samples/{file}`).
3. User presses "Process". HTMX posts the form to `POST /ui/process`; the button is disabled and a "Processing..." indicator is shown.
4. The server runs the pipeline (intake → extract → normalise → validate → persist) and returns the result panel fragment.
5. The result panel shows: status badge; validation checklist and warnings; header fields (normalised and as written); line-items table; original text side by side; cost, latency, model, prompt version, Langfuse trace link; link to the stored record (`/history/{id}`).
6. On `failed` (502 path) the panel shows the error code, the message and the record id; on empty text an inline message is shown without calling the server's pipeline.

**History page (`/history`)**

1. User opens `/history`. The table shows the 50 newest non-eval records, all statuses.
2. User picks a status in the filter (and optionally ticks "Show eval records"); HTMX reloads the table fragment and pushes the new query string to the URL.
3. User pages with next / previous links (offset-based).
4. User clicks a row (or presses Enter on its focused link) and lands on `/history/{id}`, the stored result panel for that record, with a "Back to history" link that keeps the filter.

**Evaluation page (`/evaluation`)**

1. User opens `/evaluation`. The page reads the latest row in `eval_runs` (and its `eval_results`).
2. If no run exists, the page says "No evaluation run yet. Run `make eval`."
3. Otherwise it shows: run name, mode (live / replay), date, model, prompt version, git sha; one horizontal bar per scored field with "9/10 (90%)" written next to it; document exact-match rate; false accepts and false rejects (false accepts highlighted when > 0); cost per document (mean, total); latency p50 / max; schema-failure and retry counts.
4. Below, a per-invoice table: file, expected status, actual status, number of misses; expanding a row shows each miss as field / expected / actual.
5. A link opens the run in Langfuse (or the dataset page if the run was not recorded there).

### 2.4 Non-Goals

| Non-goal | Why not now |
|---|---|
| PDF / image intake and OCR | The brief asks for plain text; the input adapter (`app/intake/`) keeps the door open so a PDF adapter changes nothing downstream. |
| Authentication and multi-tenancy | Single-user test service; access is limited to `127.0.0.1` and an SSH tunnel instead. |
| Async queue and batch ingestion | One synchronous request per invoice meets the stated volume (≤ 1,000/day); a queue adds infrastructure without changing what is evaluated. |
| Human review workflow (approve / correct a rejected invoice) | The brief stops at "stored as rejected, with the reason"; correction is done by resubmitting. |
| Currency conversion | The brief asks for the currency code, not amounts in a base currency; conversion needs a rates source and a policy. |
| Supplier master-data matching (and duplicate-invoice detection by supplier + number) | Needs a supplier registry that does not exist in this test. |
| Migration tooling (Alembic) | One schema version within the timebox; `db/init.sql` is enough, and it is a single file to walk through in the review. |
| Production hardening (rate limits, HA, backups, secrets manager, retention jobs) | Out of the 3-hour timebox; listed in the roadmap. |
| Extracting fields the brief does not ask for (subtotal, due date, buyer, VAT rate) | Keeps the schema equal to the brief; a subtotal cross-check is a v1.1 item. |

---

## 3. AI System Requirements

### 3.1 Division of labour: the LLM reads, the code decides

| Job | Owner | Why there |
|---|---|---|
| Find each field in free text of any layout (tables, numbered lists, one-line pipes, French labels) | **LLM** | Layout understanding is what LLMs are reliable at and what regexes are brittle at. |
| Convert written numbers to plain decimals (`14 500,00` → `14500.00`, `1,068.00` → `1068.00`, `EUR -50.00` → `-50.00`) | **LLM** (format change only) | Locale-dependent separators are a reading task; the value must not change, only its notation. |
| Return the date exactly as written (`date_raw`: `03/11/2026`, `Oct 28, 2026`, `31/02/2026`) | **LLM** | An LLM asked for ISO dates silently "fixes" `31/02/2026` into a real date, hiding a rejection cause. |
| Return the currency exactly as written (`currency_raw`: `DA`, `SR`, `€`, `US$`) | **LLM** | Mapping symbols is a lookup table; a model may guess `$` as CAD or AUD. |
| Parse the date (day-first for numeric dates), mark impossible dates invalid | **Code** | Deterministic, testable, and the day-first rule is a business assumption that must be visible and changeable. |
| Map currency to ISO 4217 | **Code** | A table that can be reviewed and extended in one line. |
| Quantise money to 2 decimals with `Decimal` | **Code** | Floating point and LLM arithmetic both produce silent rounding errors. |
| Validate (sum rule, valid date, required fields) and decide `accepted` / `rejected` | **Code** | Acceptance is a financial control; it must be exact, explainable and identical on every run. |

Rules the LLM must follow (enforced by the prompt and checked by the eval):

1. Transcribe only. Never compute, correct, complete or guess a value. A total that does not add up stays as written.
2. A field that is not on the invoice is `null` (for example invoice_09 has no invoice number). Never derive one from another field.
3. Return the date and currency exactly as written, without reformatting.
4. Keep line items in invoice order; a discount is a line item with a negative amount, kept as written.
5. Descriptions are copied verbatim, including commas inside them (`Brochure printing, 1,000 copies`).

Why the line is drawn here: the brief's acceptance rule is arithmetic and calendar logic, which code does exactly and LLMs do approximately. If the LLM is allowed to compute, the three trap invoices (04, 07, 09) are exactly the ones it is most likely to "repair", producing false accepts, the most expensive error (section 3.4.3).

### 3.2 Extraction contract

**Tool requirements**

| Tool | Use |
|---|---|
| DeepSeek API (OpenAI-compatible, `LLM_BASE_URL=https://api.deepseek.com`) | Extraction; model `deepseek-flash` (served by DeepSeek-V4.1-Flash-1017) |
| `openai` Python SDK | Client for the DeepSeek API (`base_url` override) |
| Pydantic v2 | Schema of the raw extraction and of the API output |
| Langfuse Python SDK **v4** (`langfuse>=4,<5`) | Tracing, datasets, experiment runs, scores (server is Langfuse 4.56.0; SDK v5 needs server ≥ 4.59.0, see D-006 in section 4.9) |

**Call settings**

| Setting | Value | Source |
|---|---|---|
| `model` | `LLM_MODEL=deepseek-flash` | DeepSeek pricing page: "Use `deepseek-flash` as the model name" |
| Mode | **Non-thinking** (thinking is the default and must be disabled explicitly; exact request parameter verified in the DeepSeek thinking-mode guide in Phase 3) | Author decision: transcription needs no reasoning; fewer output tokens, lower latency and cost |
| `response_format` | `{"type": "json_object"}`; the prompt contains the word "json" and an example of the output | DeepSeek JSON mode guide |
| `temperature` | `0` if the model accepts it in non-thinking mode; if the docs or API say it is ignored, this is recorded in `docs/DECISIONS.md` | Determinism principle; to verify in Phase 3 |
| `max_tokens` | `LLM_MAX_TOKENS` (default 2,000) so the JSON is never truncated | DeepSeek JSON guide recommends setting it |
| Timeout | `LLM_TIMEOUT_SECONDS` (default 30) per call | Latency target (section 4.6) |
| Transport retries | SDK default (2) for network errors, 429 and 5xx | Separate from the repair retry below |

**Raw extraction schema** (what the LLM must return; Pydantic model with `extra="forbid"`):

```json
{
  "supplier_name": "string or null",
  "invoice_number": "string or null",
  "date_raw": "string or null — the date exactly as written",
  "currency_raw": "string or null — the currency code or symbol exactly as written",
  "total": "decimal string or null, e.g. \"1842.30\"",
  "tax_amount": "decimal string or null",
  "line_items": [
    {
      "description": "string",
      "quantity": "decimal string or null",
      "unit_price": "decimal string or null",
      "amount": "decimal string or null"
    }
  ]
}
```

Numbers are requested as decimal strings so they reach `Decimal` without passing through `float`; the schema also accepts JSON numbers and converts them via `str()`.

**Flow and failure path**

1. Build messages: system prompt from `app/extraction/prompts/extract_{PROMPT_VERSION}.md`, user message = invoice text.
2. Call 1. If the content is blank (the DeepSeek JSON guide warns content may be only whitespace), not JSON, or fails the Pydantic schema, go to step 3; otherwise return the extraction.
3. **Repair retry (exactly one)**: call 2 with the original messages, the invalid output as an assistant message, and a user message containing the validation error and the instruction to return corrected JSON following the same transcription rules (no computing, no filling).
4. If call 2 is valid, return it (record `attempts=2`). If not, raise `ExtractionFailed` with the last error: the pipeline stores a `failed` record (raw text, both raw outputs, error, tokens and cost of both calls) and the API returns **502 `extraction_failed`**.
5. Timeouts and connection errors that survive the SDK's transport retries raise `LLMUnavailable`: stored as `failed`, API returns **502 `llm_unavailable`**.
6. Tokens and cost are always the sum over all calls made for the document.

### 3.3 Prompt versioning and change evaluation

1. Prompts live in `app/extraction/prompts/extract_v1.md`, `extract_v2.md`, ... and are never edited after they have been used in an eval run; a change creates a new file.
2. `PROMPT_VERSION` (env, default `v1`) selects the file; the version is stored on every invoice record, every eval run, every Langfuse trace and in the dataset-run name.
3. The prompt contains no content from the sample invoices (no supplier names, numbers or amounts from `data/samples/`); its rules are stated in general terms, to limit overfitting to 10 samples.
4. A prompt or model change is evaluated as follows:
   1. Run `make eval` on the baseline (if not already stored) and on the candidate.
   2. Compare per field in the printed reports and in Langfuse (dataset runs side by side).
   3. **Accept the change only if**: false accepts stay 0; no scored field loses a point; status stays 10/10; and every newly fixed or newly broken item has been opened and explained. Cost or latency increases above 50% are written down in `docs/DECISIONS.md` with the reason they are worth it.
   4. Record the outcome (both run names, the per-field deltas, decision) in `docs/DECISIONS.md`.
5. With 10 samples, a one-point difference is one invoice; the decision is made on the individual misses, not on percentages.

### 3.4 Evaluation strategy

#### 3.4.1 Ground truth and matching strategy

The goal is to be sure that a reported score reflects the system, not a quirk of the comparison. Four layers:

1. **One source of truth.** `data/samples/expected.json` on disk is the ground truth; it is never edited. The Langfuse dataset `invoice-samples-v0.1` is synced from it at the start of each run (items upserted by id = file name), and scores are always computed against the disk file, so a stale Langfuse copy cannot change a result.
2. **One comparator.** `app/eval/compare.py` implements the comparison rules (3.4.2) as pure functions. The printed report, the PostgreSQL rows and the Langfuse scores all come from its output, so the three can never disagree. It is unit-tested on crafted cases (float `1842.3` vs `Decimal("1842.30")`, `null` vs `null`, `null` vs `""`, whitespace collapsing, line-count mismatch).
3. **Prove the code side without the LLM (Phase 2).** For each of the 10 invoices, a hand-written "as-written" raw extraction (`tests/fixtures/as_written/invoice_XX.json`: what a perfect transcription returns, for example `date_raw: "31/02/2026"`, `currency_raw: "US$"`, `total: "4539.00"`) is passed through normalise + validate, and the comparator must report **10/10 on every field, status and rejection cause**. This proves normalisation and validation are right before any LLM call is made.
4. **Attribute every live miss to a stage.** Because the raw LLM output is stored, each miss in a live run is classified: if the raw output differs from the as-written fixture, it is an **extraction** miss (prompt / model); if the raw output matches but the final value is wrong, it is a **normalisation or validation** miss (code). The report shows the stage next to each miss.

Expected values are loaded with `Decimal(str(value))` so JSON floats (`545.1`) compare exactly at 2 decimals.

#### 3.4.2 Scored fields and comparison rules

Scored per invoice, as `data/samples/README.txt` defines: `supplier_name`, `invoice_number`, `invoice_date`, `currency`, `total`, `tax_amount`, `line_items`, `status`.

| Type | Rule |
|---|---|
| Numbers (`total`, `tax_amount`, line `quantity`, `unit_price`, `amount`) | Equal after quantising both to 2 decimal places |
| Dates | Exact ISO string match, or both `null` |
| Strings | Exact after trimming and collapsing internal whitespace to one space; case is kept |
| `null` | Matches only `null` |
| `line_items` | Correct only if the count is the same, the order is the same, and every sub-field of every line matches |
| `status` | Exact |

**Document exact match**: all 8 scored fields correct for that invoice.

**Rejection-cause match** (only for invoices expected `rejected`): each `expected.json` reason is mapped to a code set by a fixed table in the eval (`invoice_04` "Line items plus tax do not add up..." → `{totals_mismatch}`; `invoice_07` "Invoice date is not a valid date." → `{invoice_date_invalid}`; `invoice_09` "Required field missing: invoice number." → `{missing_field:invoice_number}`). The cause matches when the set of actual codes **equals** the expected set. Wording is not compared.

**Extraction failure** (502 / `failed`): every scored field counts as a miss for that invoice, and it is counted separately as an extraction failure.

#### 3.4.3 False accept vs false reject

- **False accept**: expected `rejected`, returned `accepted`. An invoice whose figures do not add up, whose date is impossible or which lacks a number would flow into payment. The cost is a wrong or duplicate payment and an audit finding, and it is found late, if ever. **Target 0; any false accept blocks a change.**
- **False reject**: expected `accepted`, returned `rejected`. A clerk looks at a valid invoice and resubmits it. The cost is a few minutes of work, visible immediately.

The system is therefore biased toward rejection: when the code is unsure (unparseable date, unknown currency symbol, missing amount), it rejects with a reason.

#### 3.4.4 Metrics printed by `make eval`

| Metric | Definition |
|---|---|
| Accuracy per field | correct / 10 for each of the 8 scored fields, as count and percent |
| Document exact-match rate | invoices with all 8 fields correct / 10 |
| False accepts | count of expected `rejected` returned `accepted` (target 0) |
| False rejects | count of expected `accepted` returned `rejected` |
| Rejection-cause match | matches / invoices expected `rejected` (3 in this set) |
| Cost per document | mean and total USD; per document = Σ over calls of (`prompt_cache_hit_tokens` × `LLM_PRICE_INPUT_CACHE_HIT_PER_MTOK` + `prompt_cache_miss_tokens` × `LLM_PRICE_INPUT_CACHE_MISS_PER_MTOK` + `completion_tokens` × `LLM_PRICE_OUTPUT_PER_MTOK`) / 1,000,000 |
| Latency | end-to-end pipeline time per document: p50 and max (ms) |
| JSON-schema failures | number of LLM calls whose output failed JSON parsing or the schema |
| Repair retries | number of documents that needed the repair retry; and extraction failures (no valid output after the retry) |
| Misses | every miss: file, field, expected, actual, stage (extraction / code) |

Pricing: the configured prices are DeepSeek's **peak** prices, so the reported cost is an upper bound (off-peak is half price; author decision D-008). Reference values read from the DeepSeek pricing page on 2026-11-26 for `deepseek-flash`, peak, per 1M tokens: input cache hit $0.006, input cache miss $0.30, output $1.20 (the page's table was read in flattened form; the column mapping is confirmed in Phase 3 before the values go into `.env`). Rough estimate: ~1,500 input and ~500 output tokens per invoice ≈ **$0.001 per document**, ≈ $0.01 per eval run.

#### 3.4.5 Langfuse dataset runs and scores (primary eval store)

Langfuse is the primary store for evaluation; PostgreSQL holds the same results so the Evaluation page and the printed report work without Langfuse.

1. **Dataset** `invoice-samples-v0.1`: 10 items, id = file name; `input = {"text": <invoice text>, "file": "invoice_04.txt"}`; `expected_output` = the invoice's entry in `expected.json` plus its expected cause codes; `metadata = {"traps": [...]}` (for example `["totals_off_by_100"]`, `["invalid_date"]`, `["missing_invoice_number"]`, `["french_number_format", "currency_symbol_DA"]`).
2. **Run**: the eval runner executes the pipeline as the experiment task over the dataset (SDK v4 `dataset.run_experiment`, exact parameters verified in Phase 5). Run name `<model>-<prompt_version>-<git_sha>` (`-replay` suffix in replay mode); run metadata: model, prompt version, git sha, mode, prices.
3. **Item scores** (one per field per item, from the shared comparator): `supplier_name`, `invoice_number`, `invoice_date`, `currency`, `total`, `tax_amount`, `line_items`, `status`, `exact_match` (BOOLEAN); `cause_match` (BOOLEAN, only for items expected `rejected`); `false_accept`, `false_reject` (BOOLEAN); `cost_usd`, `latency_ms` (NUMERIC). Each score's comment carries "expected X, actual Y" when it is a miss.
4. **Run-level scores** (run evaluators): `accuracy_<field>` for each scored field, `exact_match_rate`, `false_accepts`, `false_rejects`, `cause_match_rate`, `cost_mean_usd`, `latency_p50_ms`.
5. Each item's trace is the normal pipeline trace (section 4.7), linked to the dataset item, so a miss opens directly on the prompt and raw output that caused it.
6. **Fallback**: if Langfuse is unreachable at the start of the run, the runner executes the same task and the same comparator in a plain loop, prints the report, stores it in PostgreSQL with `langfuse_status = "unreachable"`, and logs a warning. The printed numbers are identical either way.

#### 3.4.6 Comparing two runs

- **Model A vs model B** (for example `deepseek-flash` non-thinking vs a thinking-mode or self-hosted model): same prompt version, `LLM_MODEL` (and mode) changed, two runs.
- **Prompt v1 vs v2**: same model, `PROMPT_VERSION` changed, two runs.
- Compare in Langfuse (dataset runs, side by side, per item and per score) and in the two printed reports; apply the acceptance rule in section 3.3.
- **10 samples are not statistically meaningful.** A 90% vs 100% difference is one invoice and is within noise. Every miss is reviewed one by one, its stage identified, and the conclusion written down; no claim of production accuracy is made from these runs. More and harder test invoices are the first roadmap item (section 5.2).

---

## 4. Technical Specifications

### 4.1 Architecture Overview

```
            POST /api/invoices (JSON)            UI (HTMX) POST /ui/process
                     │                                      │
                     └──────────────┬───────────────────────┘
                                    ▼
  ┌─────────────┐  ┌─────────────┐  ┌──────────────┐  ┌────────────┐  ┌───────────┐
  │ intake      │→ │ extract     │→ │ normalise    │→ │ validate   │→ │ persist   │→ response
  │ (adapter)   │  │ (LLM)       │  │ (code)       │  │ (code)     │  │ (Postgres)│
  └─────────────┘  └─────────────┘  └──────────────┘  └────────────┘  └───────────┘
   text → text      values AS        dates, currency    3 rules →       raw text, raw LLM output,
   (PDF later)      WRITTEN          ISO, Decimal 2dp   reasons +       result, reasons, warnings,
                                                        warnings        tokens, cost, latency, trace id
   └─────────────────── one Langfuse trace per document, one span per step ───────────────────┘
```

One function, `process_invoice(text, source, source_name) -> ProcessedInvoice` in `app/pipeline.py`, runs the five steps. The API route, the UI route and the eval runner all call it, so there is one code path to test and evaluate.

| Module | Responsibility | Kind | Inputs → outputs |
|---|---|---|---|
| `app/intake/` | Input adapter: check and clean the text (strip BOM, normalise line endings to `\n`, enforce length) | Pure | `str` → `str` (raises `InvalidInput`) |
| `app/extraction/` | Prompt files, DeepSeek client, `RawExtraction` schema, repair retry | Adapter | `str` → `ExtractionResult` (raw extraction, raw outputs, usage per call, attempts, LLM latency) |
| `app/normalise/` | Strings, dates, currency, money and quantity | Pure | `RawExtraction` → `NormalisedInvoice` + warnings |
| `app/validation/` | Rule functions, each returning a list of reasons | Pure | `NormalisedInvoice` (+ raw date) → `ValidationOutcome` (status, reasons, warnings, checklist) |
| `app/storage/` | SQLAlchemy 2 models, repository (`save_invoice`, `get_invoice`, `list_invoices`, `save_eval_run`, `latest_eval_run`) | Adapter | domain objects ↔ rows |
| `app/api/` | JSON routes, request/response models, error handlers | Adapter | HTTP ↔ pipeline |
| `app/web/` | HTML routes, Jinja2 templates, partials for HTMX, static files | Adapter | HTTP ↔ pipeline / repository |
| `app/eval/` | `python -m app.eval [--replay]`: dataset sync, runner, comparator, report | CLI | samples + expected → report, rows, Langfuse run |
| `app/observability/` | Langfuse client setup (safe when unreachable), span helpers, cost calculation | Adapter + pure | usage + prices → `Decimal` cost |
| `app/domain/` | Shared Pydantic models and enums (`InvoiceStatus`, `ReasonCode`, `LineItem`, ...) | Pure | — |
| `app/config.py` | `pydantic-settings` settings from env | — | env → `Settings` |

### 4.2 API

All routes are served by the `api` container on port 8000 (host `127.0.0.1:${API_HOST_PORT:-8090}`). Content type `application/json; charset=utf-8`. Money is serialised as **decimal strings with 2 places** (`"1842.30"`) so no client parses it as a float; quantity is a decimal string as written (`"12"`, `"18450"`).

| Method | Path | Purpose | Success |
|---|---|---|---|
| GET | `/health` | Liveness + dependency check | 200 |
| POST | `/api/invoices` | Process one invoice | 200 (accepted or rejected) |
| GET | `/api/invoices` | List records; query `status`, `source`, `limit` (default 50, max 200), `offset` | 200 |
| GET | `/api/invoices/{id}` | One record, same body as POST | 200 / 404 |

#### 4.2.1 Request

```http
POST /api/invoices
Content-Type: application/json

{
  "text": "Example Stationery Co.\nTAX INVOICE\n\nInvoice No: INV-2026-0142\n...",
  "source_name": "invoice_01.txt"
}
```

`text` is required (1 to `MAX_INVOICE_CHARS` characters after trimming); `source_name` is optional (≤ 255 characters), stored for display only.

#### 4.2.2 Accepted invoice (invoice_01) — HTTP 200

Token, cost and latency values below are illustrative.

```json
{
  "id": "6f1c2a0e-3b7d-4c41-9a55-1d2f0b7e8c90",
  "status": "accepted",
  "rejection_reasons": [],
  "warnings": [],
  "invoice": {
    "supplier_name": "Example Stationery Co.",
    "invoice_number": "INV-2026-0142",
    "invoice_date": "2026-10-05",
    "invoice_date_raw": "2026-10-05",
    "currency": "SAR",
    "currency_raw": "SAR",
    "total": "1842.30",
    "tax_amount": "240.30",
    "line_items": [
      {"description": "A4 copy paper, box of 5 reams", "quantity": "12", "unit_price": "89.00", "amount": "1068.00"},
      {"description": "Blue ballpoint pens, pack of 50", "quantity": "4", "unit_price": "37.50", "amount": "150.00"},
      {"description": "Desk organiser", "quantity": "6", "unit_price": "64.00", "amount": "384.00"}
    ]
  },
  "checks": [
    {"rule": "required_fields", "passed": true},
    {"rule": "invoice_date_valid", "passed": true},
    {"rule": "totals_match", "passed": true}
  ],
  "meta": {
    "source": "api",
    "created_at": "2026-11-26T10:15:02Z",
    "model": "deepseek-flash",
    "prompt_version": "v1",
    "attempts": 1,
    "tokens": {"input_cache_hit": 0, "input_cache_miss": 1400, "output": 420},
    "cost_usd": "0.000924",
    "latency_ms": 4210,
    "trace_id": "a3f9c1d2e4b5f60718293a4b5c6d7e8f",
    "trace_url": "http://localhost:3001/project/<project-id>/traces/a3f9c1d2e4b5f60718293a4b5c6d7e8f"
  }
}
```

#### 4.2.3 Rejected invoice (invoice_04) — HTTP 200

Fields hold the values as written; the decision and reasons come from code.

```json
{
  "id": "0b8e7d6c-5a4f-4e3d-8c2b-1a0f9e8d7c6b",
  "status": "rejected",
  "rejection_reasons": [
    {
      "code": "totals_mismatch",
      "field": "total",
      "message": "Line items plus tax do not add up to the stated total: 3860.00 + 579.00 = 4439.00, stated 4539.00, difference -100.00."
    }
  ],
  "warnings": [],
  "invoice": {
    "supplier_name": "Sample Print Works",
    "invoice_number": "PW-00731",
    "invoice_date": "2026-10-21",
    "invoice_date_raw": "2026-10-21",
    "currency": "SAR",
    "currency_raw": "SAR",
    "total": "4539.00",
    "tax_amount": "579.00",
    "line_items": [
      {"description": "Brochure printing, 1,000 copies", "quantity": "2", "unit_price": "1450.00", "amount": "2900.00"},
      {"description": "Roll-up banner", "quantity": "3", "unit_price": "320.00", "amount": "960.00"}
    ]
  },
  "checks": [
    {"rule": "required_fields", "passed": true},
    {"rule": "invoice_date_valid", "passed": true},
    {"rule": "totals_match", "passed": false}
  ],
  "meta": { "source": "api", "model": "deepseek-flash", "prompt_version": "v1", "attempts": 1, "...": "as in 4.2.2" }
}
```

The other two rejections in the samples produce:

- invoice_07: `{"code": "invoice_date_invalid", "field": "invoice_date", "message": "Invoice date is not a valid date (written: 31/02/2026)."}`, with `invoice_date: null`, `invoice_date_raw: "31/02/2026"`.
- invoice_09: `{"code": "missing_field", "field": "invoice_number", "message": "Required field missing: invoice number."}`, with `invoice_number: null`.

#### 4.2.4 Failed extraction — HTTP 502

```json
{
  "error": {
    "code": "extraction_failed",
    "message": "The LLM output did not match the extraction schema after 1 repair retry.",
    "details": {
      "attempts": 2,
      "last_error": "line_items.0.amount: Input should be a valid decimal"
    },
    "invoice_id": "9a7b6c5d-4e3f-4a2b-9c1d-0e9f8a7b6c5d"
  }
}
```

The record `9a7b...` is stored with `status = "failed"`, the raw text, both raw outputs, the error, and the tokens and cost of both calls. `llm_unavailable` has the same shape with `details = {"reason": "timeout after 30 s"}` (or the HTTP status of the LLM API).

#### 4.2.5 Errors (uniform shape)

Every non-2xx response uses `{"error": {"code", "message", "details", "invoice_id"}}` (`invoice_id` is `null` when nothing was stored). FastAPI's default 422 body is replaced by this shape.

| HTTP | `code` | When | Stored? |
|---|---|---|---|
| 422 | `invalid_input` | Body not JSON, `text` missing / empty / whitespace / too long, wrong types | No |
| 404 | `not_found` | Unknown invoice id | — |
| 502 | `extraction_failed` | No schema-valid LLM output after the repair retry (including blank content) | Yes, `failed` |
| 502 | `llm_unavailable` | Timeout, connection error, or LLM API 4xx/5xx after transport retries | Yes, `failed` |
| 500 | `internal_error` | Unexpected error (database down, bug); message generic, details logged | Not guaranteed |

#### 4.2.6 Health

`GET /health` → 200 `{"status": "ok", "database": "ok", "langfuse": "ok"}`. Database unreachable → 503 with `"database": "unreachable"`. Langfuse unreachable → still 200 with `"langfuse": "unreachable"` (warning only; the deploy skill relies on this).

#### 4.2.7 UI routes (HTML)

| Method | Path | Returns |
|---|---|---|
| GET | `/` | Process page |
| GET | `/ui/samples/{file}` | Sample text (fragment) for the picker; only names from `data/samples/invoices/` |
| POST | `/ui/process` | Result panel fragment |
| GET | `/history` | History page (full page, or table fragment when called by HTMX) |
| GET | `/history/{id}` | Stored result panel |
| GET | `/evaluation` | Latest eval run |

### 4.3 Data Model

Schema created by `db/init.sql` (mounted into the Postgres container's init directory). All money `NUMERIC(18,2)`, quantities `NUMERIC(18,4)`, timestamps `TIMESTAMPTZ` in UTC, ids `UUID`.

**`invoices`** — one row per submission (API, UI or eval), whatever the outcome.

| Column | Type | Why |
|---|---|---|
| `id` | UUID PK | Returned to clients |
| `created_at` | TIMESTAMPTZ | History order |
| `source` | TEXT (`api`, `ui`, `eval`) | Separate eval records from real ones |
| `source_name` | TEXT NULL | Display label (file name) |
| `eval_run_id` | UUID NULL FK → `eval_runs` | Link eval records to their run |
| `raw_text` | TEXT | Audit: what was actually received |
| `text_sha256` | CHAR(64) | Later duplicate detection |
| `status` | TEXT (`accepted`, `rejected`, `failed`) | Business result |
| `supplier_name`, `invoice_number` | TEXT NULL | Normalised fields |
| `invoice_date` | DATE NULL | Parsed date |
| `invoice_date_raw` | TEXT NULL | As written; explains a `null` date |
| `currency` | CHAR(3) NULL | ISO 4217 |
| `currency_raw` | TEXT NULL | As written |
| `total`, `tax_amount` | NUMERIC(18,2) NULL | Normalised money |
| `rejection_reasons` | JSONB | List of `{code, field, message}` |
| `warnings` | JSONB | List of `{code, field, message}` |
| `checks` | JSONB | Per-rule pass/fail, for the checklist |
| `raw_llm_outputs` | JSONB | Content of every LLM call (1 or 2), verbatim |
| `extraction_error` | TEXT NULL | Last error for `failed` |
| `prompt_version`, `model` | TEXT | Reproducibility |
| `model_returned` | TEXT NULL | Model string reported by the API response |
| `attempts` | SMALLINT | 1 or 2 |
| `input_cache_hit_tokens`, `input_cache_miss_tokens`, `output_tokens` | INTEGER | Cost audit (sum over calls) |
| `cost_usd` | NUMERIC(12,6) | Cost per document |
| `latency_ms`, `llm_latency_ms` | INTEGER | End-to-end and LLM-only time |
| `langfuse_trace_id` | TEXT NULL | Link to the trace |

Indexes: `(created_at DESC)`, `(status, created_at DESC)`, `(source)`, `(text_sha256)`.

**`line_items`** — normalised lines, typed and queryable (author decision: separate table rather than JSONB).

| Column | Type |
|---|---|
| `id` | UUID PK |
| `invoice_id` | UUID FK → `invoices` ON DELETE CASCADE |
| `position` | SMALLINT (0-based, invoice order); UNIQUE (`invoice_id`, `position`) |
| `description` | TEXT |
| `quantity` | NUMERIC(18,4) NULL |
| `unit_price`, `amount` | NUMERIC(18,2) NULL |

**`eval_runs`** — one row per `make eval` / `make eval-replay`.

| Column | Type |
|---|---|
| `id` | UUID PK |
| `run_name` | TEXT (`<model>-<prompt_version>-<git_sha>[-replay]`) |
| `started_at`, `finished_at` | TIMESTAMPTZ |
| `mode` | TEXT (`live`, `replay`) |
| `model`, `prompt_version`, `git_sha` | TEXT |
| `dataset_name` | TEXT (`invoice-samples-v0.1`) |
| `field_accuracy` | JSONB (`{"supplier_name": {"correct": 10, "total": 10}, ...}`) |
| `exact_match_rate` | NUMERIC(5,4) |
| `false_accepts`, `false_rejects` | INTEGER |
| `cause_matches`, `cause_total` | INTEGER |
| `cost_total_usd`, `cost_mean_usd` | NUMERIC(12,6) |
| `latency_p50_ms`, `latency_max_ms` | INTEGER |
| `schema_failures`, `repair_retries`, `extraction_failures` | INTEGER |
| `langfuse_status` | TEXT (`recorded`, `unreachable`) |
| `langfuse_run_url` | TEXT NULL |

**`eval_results`** — one row per invoice per run.

| Column | Type |
|---|---|
| `id` | UUID PK |
| `eval_run_id` | UUID FK → `eval_runs` ON DELETE CASCADE |
| `file` | TEXT |
| `invoice_id` | UUID NULL FK → `invoices` |
| `expected`, `actual` | JSONB |
| `field_scores` | JSONB (`{"total": true, ...}`) |
| `exact_match`, `cause_match` | BOOLEAN (`cause_match` NULL when expected `accepted`) |
| `misses` | JSONB (list of `{field, expected, actual, stage}`) |
| `cost_usd` | NUMERIC(12,6) |
| `latency_ms` | INTEGER |

### 4.4 Normalisation and Validation Rules

#### 4.4.1 Normalisation (code, `app/normalise/`)

| # | Input | Rule | Result on failure |
|---|---|---|---|
| N-1 | Strings (`supplier_name`, `invoice_number`, `description`) | Trim; collapse internal whitespace to one space; empty string → `null`; case kept | — |
| N-2 | `date_raw`, ISO `YYYY-MM-DD` | Parse as is | invalid calendar date → `invoice_date = null` + reason `invoice_date_invalid` |
| N-3 | `date_raw`, numeric with `/`, `.` or `-` (`03/11/2026`, `12.11.2026`) | **Day first**: `DD/MM/YYYY`; 4-digit year required | `31/02/2026` → `null` + `invoice_date_invalid` |
| N-4 | `date_raw`, month names (`14 October 2026`, `Oct 28, 2026`, `18 November 2026`) | English full and 3-letter month names, and French month names (`3 novembre 2026`); unambiguous | unknown month word → `null` + `invoice_date_invalid` |
| N-5 | `date_raw` any other format (2-digit year, missing year, free text) | Not guessed | `null` + `invoice_date_invalid` |
| N-6 | `date_raw` is `null` | No date written | `invoice_date = null` + reason `missing_field` (`invoice_date`) |
| N-7 | `currency_raw` | Trim; letters upper-cased; look up in the map: `SAR`, `SR`, `ر.س` → `SAR` · `USD`, `$`, `US$` → `USD` · `EUR`, `€` → `EUR` · `DZD`, `DA`, `دج` → `DZD` | unknown symbol → `currency = null` → reason `missing_field` (`currency`), message includes the symbol as written |
| N-8 | Money (`total`, `tax_amount`, `unit_price`, `amount`) | Parse as `Decimal` from a string (never `float`); quantise to 2 places with `ROUND_HALF_UP`; negatives allowed | not a number → schema failure in extraction (repair retry); value changed by quantising → warning `precision_lost` with the written value |
| N-9 | `quantity` | Parse as `Decimal`, kept as written (not quantised) | not a number → schema failure |
| N-10 | `line_items` order | Kept as returned (invoice order) | — |

#### 4.4.2 Validation rules (code, `app/validation/`; all rules run, all failures reported)

| # | Rule (check name) | Passes when | Reason on failure |
|---|---|---|---|
| V-1 | `required_fields` | `supplier_name`, `invoice_number`, `currency`, `total` are non-null; `invoice_date` is non-null **or** a date was written (then V-2 reports it) ; every line item has a non-null `amount` | `missing_field` with `field` = the missing field (`line_items[2].amount` for a line) and message "Required field missing: invoice number." |
| V-2 | `invoice_date_valid` | No date was written (V-1 handles it) or the written date parsed to a real calendar date | `invoice_date_invalid`, message "Invoice date is not a valid date (written: 31/02/2026)." |
| V-3 | `totals_match` | `sum(line_items.amount) + (tax_amount or 0) == total`, exactly, after quantising to 2 places | `totals_mismatch`, message with lines sum, tax, computed total, stated total and difference. Skipped (not passed, not failed) when `total` or any line `amount` is missing, since V-1 already rejects |

Decision: **accepted** if V-1, V-2 and V-3 all pass; otherwise **rejected**. No LLM is involved.

#### 4.4.3 Warnings (recorded, never affect acceptance)

| # | Code | When |
|---|---|---|
| W-1 | `line_arithmetic` | A line where `quantity × unit_price`, quantised to 2 places, ≠ `amount` (reasoning in `docs/DECISIONS.md`: the brief's rule is about the total; a per-line rounding or a pack price is common and not a rejection cause) |
| W-2 | `tax_missing` | No tax amount on the invoice; `tax_amount` stays `null` and counts as 0 in V-3 |
| W-3 | `precision_lost` | Quantising a money value changed it (for example a unit price of `0.085`) |

Expected outcome on the samples (verified in Phase 2): invoices 01, 02, 03, 05, 06, 08, 10 accepted with no warnings; 04 rejected (`totals_mismatch`, difference -100.00); 07 rejected (`invoice_date_invalid`); 09 rejected (`missing_field: invoice_number`).

### 4.5 Integration Points

**DeepSeek API**
- `LLM_BASE_URL=https://api.deepseek.com`, `LLM_MODEL=deepseek-flash`, non-thinking mode, JSON mode.
- Usage fields read from each response: `prompt_cache_hit_tokens`, `prompt_cache_miss_tokens`, `completion_tokens`. Context caching is on by default and best-effort, so cache hits vary between runs; cost uses the actual counts.
- Prices from env (peak values), never hardcoded.

**PostgreSQL 16**
- Service `db` (`postgres:16-alpine`) in the same compose project; reachable only on the compose network; **no published port**.
- Access: SQLAlchemy 2 typed ORM, psycopg 3 driver, `DATABASE_URL=postgresql+psycopg://...@db:5432/...`.
- Schema: `db/init.sql`, applied on first start of an empty volume. A schema change during the test means recreating the local volume (`docker compose down -v` locally only, never on the VM).

**Langfuse v4 (self-hosted on our VM)**
- Server 4.56.0 runs in another compose project on the VM; we never join or modify its networks.
- From the `api` container: `LANGFUSE_HOST=http://host.docker.internal:3001` (`extra_hosts: host.docker.internal:host-gateway`, already in `docker-compose.yml`). Locally, the same host port is reached through the SSH tunnel to the VM.
- From the browser (UI links): `LANGFUSE_UI_URL` (default `http://localhost:3001`, through the tunnel).
- SDK: Langfuse Python SDK v4 (`langfuse>=4,<5`). `pyproject.toml` currently says `langfuse>=3`; Phase 0 pins it.
- Every Langfuse call is wrapped so a failure logs a warning and never fails a request or an eval run.

**Configuration** (`pydantic-settings`, from env; `.env.example` lists every variable with a placeholder)

| Variable | Status | Purpose |
|---|---|---|
| `POSTGRES_USER`, `POSTGRES_PASSWORD`, `POSTGRES_DB` | existing | Database container |
| `DATABASE_URL` | existing (built in compose) | API → database |
| `API_HOST_PORT` | existing (8090) | Host port, bound to 127.0.0.1 |
| `LLM_BASE_URL`, `LLM_API_KEY`, `LLM_MODEL` | existing | DeepSeek client |
| `LLM_PRICE_INPUT_CACHE_HIT_PER_MTOK`, `LLM_PRICE_INPUT_CACHE_MISS_PER_MTOK`, `LLM_PRICE_OUTPUT_PER_MTOK` | existing | Cost, USD per 1M tokens (peak) |
| `PROMPT_VERSION` | existing (`v1`) | Prompt file selection |
| `LANGFUSE_HOST`, `LANGFUSE_PUBLIC_KEY`, `LANGFUSE_SECRET_KEY` | existing | Langfuse SDK |
| `LANGFUSE_UI_URL` | **new** | Browser-facing Langfuse base URL for links |
| `LANGFUSE_PROJECT_ID` | **new** | Needed to build trace and run links |
| `LLM_TIMEOUT_SECONDS` | **new** (default 30) | Per-call timeout |
| `LLM_MAX_TOKENS` | **new** (default 2000) | Avoid truncated JSON |
| `MAX_INVOICE_CHARS` | **new** (default 20000) | Input limit (422 above it) |
| `GIT_SHA` | **new** (set by the Makefile from `git rev-parse --short HEAD`, default `nogit`) | Eval run name; the container has no `.git` |

**Authentication**: none (non-goal). The service binds to `127.0.0.1` only and is reached through an SSH tunnel.

### 4.6 Performance and Capacity

| Item | Target |
|---|---|
| Volume | ≤ 1,000 invoices/day, one synchronous request per invoice |
| End-to-end latency (`POST /api/invoices`) | p50 ≤ 10 s, p95 ≤ 25 s (measured by the eval and stored per record) |
| LLM call timeout | 30 s per call; at most 2 calls per document (repair retry) |
| Non-LLM steps (intake + normalise + validate + persist) | ≤ 200 ms per document |
| Input size | ≤ 20,000 characters |
| Concurrency | Uvicorn default workers; no queue (non-goal) |

### 4.7 Observability

**Trace structure** (one trace per document, name `invoice-intake`):

| Span | Type | Carries |
|---|---|---|
| `intake` | span | input length, `text_sha256`, source |
| `extract` | span containing 1 or 2 **generations** (`extract.call_1`, `extract.call_2`) | model, prompt version, messages, raw output, usage (cache hit, cache miss, output), cost USD, LLM latency, schema error if any |
| `normalise` | span | raw extraction in, normalised invoice out, warnings |
| `validate` | span | checklist, status, reasons |
| `persist` | span | invoice id |

Trace-level attributes: tags `status:<accepted|rejected|failed>` and `source:<api|ui|eval>`; metadata `invoice_id`, `prompt_version`, `model`, `git_sha` (string values ≤ 200 characters, as SDK v4 requires for propagated metadata). Eval traces are linked to their dataset item.

**Application logs** (stdout, one JSON line per event, visible with `make logs`): request id, invoice id, status, attempts, tokens, cost, latency, error code. Raw invoice text and API keys are **never** logged; the text is only in the database and in Langfuse.

### 4.8 Security & Privacy

1. **Secrets**: only in `.env` (git-ignored; `.env.example` holds placeholders). The VM keeps its own `.env` under `/opt/document-intake-service/shared/`, never copied from local.
2. **Confidential material**: the brief PDF is git-ignored (`*.pdf`) and never committed. `CLAUDE.local.md` (VM host, SSH command, paths) is git-ignored; its values never appear in committed files, docs, commit messages or logs. Exported agent transcripts are redacted of the VM host address, SSH command and key path before they are committed.
3. **Repository**: private GitHub repository, access given to the Cognivra reviewers. The 10 samples are committed (invented data, needed by the eval).
4. **External LLM / data residency**: for this test, invoice text is sent to the DeepSeek API; this is acceptable because all sample data is invented and the purpose is to assess engineering approach. **In a real deployment, supplier invoices go to a self-hosted LLM** behind an OpenAI-compatible endpoint (for example vLLM); the switch is `LLM_BASE_URL` + `LLM_MODEL` + prices, then a comparison eval run (section 3.4.6). No real supplier data is sent to DeepSeek.
5. **Raw text retention**: raw invoice text and raw LLM outputs are stored (database and Langfuse) for audit, with no automatic deletion in the MVP. The production retention period is an open question for Cognivra (`docs/QUESTIONS.md`).
6. **Network exposure**: API published on `127.0.0.1` only; Postgres not published; Langfuse reached through the host gateway. Public exposure only with the author's approval (deployment rules).
7. **Untrusted input / prompt injection**: invoice text is untrusted. The LLM has no tools and no side effects; its output is only accepted through the strict schema; acceptance is decided by code. The worst an injected instruction can do is produce wrong field values, which the arithmetic rule and the eval are designed to surface. The UI escapes all invoice text (Jinja2 autoescape) and never renders it as HTML.
8. **No PII in logs**: see 4.7.

### 4.9 Decision Records Referenced

Recorded in `docs/DECISIONS.md` during Phase 1 (one short record each: context, decision, consequence).

| ID | Decision |
|---|---|
| D-001 | The LLM transcribes; code normalises, validates and decides |
| D-002 | `quantity × unit_price ≠ amount` is a warning, not a rejection |
| D-003 | Numeric dates are parsed day-first |
| D-004 | Rejected invoices return HTTP 200; 422 for bad input; 502 for failed extraction (stored as `failed`) |
| D-005 | Line items in a separate table; raw LLM output in JSONB |
| D-006 | Langfuse Python SDK v4 (server 4.56.0 is below the 4.59.0 that SDK v5 needs) |
| D-007 | DeepSeek `deepseek-flash` in non-thinking mode, JSON mode, one repair retry |
| D-008 | Cost computed with peak prices (upper bound) |
| D-009 | Money serialised as 2-decimal strings in the API |
| D-010 | Eval results stored in Langfuse (primary) and PostgreSQL (UI, offline fallback), from one comparator |

---

## 5. Risks & Roadmap

### 5.1 Delivery Phases (within the 180-minute timebox)

Each phase ends green: `make check` passes and `make up` gives healthy containers before the next starts. Commits only when the author asks, one atomic change per commit, conventional messages.

| Phase | Name | Minutes | Cumulative |
|---|---|---|---|
| 0 | Setup | 25 (≈20 already spent) | 25 |
| 1 | Specification | 20 | 45 |
| 2 | Deterministic core | 25 | 70 |
| 3 | Extraction | 25 | 95 |
| 4 | Pipeline, API and storage | 25 | 120 |
| 5 | Evaluation | 25 | 145 |
| 6 | Observability | 10 | 155 |
| 7 | UI | 15 | 170 |
| 8 | Hardening and docs | 10 | 180 |

#### Phase 0 — Setup

- **Goal**: an empty but runnable service: containers start, health check passes, quality gate runs, secrets and confidential files cannot be committed.
- **Steps**:
  1. `git init`; create the private GitHub repository; add the remote.
  2. Verify `.gitignore` covers `.env`, `.env.*` (except `.env.example`), `CLAUDE.local.md`, `.claude/settings.local.json`, `*.pdf`, caches.
  3. Complete `.env.example` with every variable in section 4.5 (add `LANGFUSE_UI_URL`, `LANGFUSE_PROJECT_ID`, `LLM_TIMEOUT_SECONDS`, `LLM_MAX_TOKENS`, `MAX_INVOICE_CHARS`, `GIT_SHA`).
  4. Pin `langfuse>=4,<5` in `pyproject.toml`; `uv lock`.
  5. `app/config.py` (settings) and `app/main.py` with `GET /health` (database check; Langfuse check that never fails the endpoint).
  6. `db/init.sql` (empty schema placeholder) mounted into the `db` service's `/docker-entrypoint-initdb.d/`.
  7. Makefile: add `eval` and `eval-replay` targets (passing `GIT_SHA`).
- **Output**: `app/main.py`, `app/config.py`, `db/init.sql`, updated `.env.example`, `pyproject.toml`, `uv.lock`, `Makefile`, `docker-compose.yml`; git repository with remote.
- **Done when**: `make check` passes; `make up` then `docker compose -p document-intake ps` shows `api` and `db` healthy within 90 s; `curl -fsS http://localhost:8090/health` returns 200; `git check-ignore .env CLAUDE.local.md Cognivra_AIX_Practical_Test_AI_Native_Engineer_v0.1.pdf` prints all three.
- **Dependencies**: Docker, `uv`, a filled `.env`.

#### Phase 1 — Specification

- **Goal**: the build contract exists before any feature code, and the author has approved it.
- **Steps**:
  1. `docs/PRD.md` (this document) and `docs/QUESTIONS.md`; author review.
  2. `docs/SPEC.md`: module contracts (function signatures, Pydantic models, reason and warning codes, error codes, table DDL, prompt rules, the change points of US-10).
  3. `docs/DECISIONS.md`: D-001 to D-010.
  4. `docs/NOTE.md` skeleton with the "Agent errors log" section; `docs/PROMPTS.md` with the prompts given so far.
  5. Send the questions in `docs/QUESTIONS.md` to Cognivra (author's call).
- **Output**: `docs/PRD.md`, `docs/QUESTIONS.md`, `docs/SPEC.md`, `docs/DECISIONS.md`, `docs/NOTE.md`, `docs/PROMPTS.md`.
- **Done when**: the author has approved PRD and SPEC; every brief requirement maps to a section and a phase (Appendix A); no `TBD` that the author did not mark unknown.
- **Dependencies**: Phase 0 (repository exists).

#### Phase 2 — Deterministic core

- **Goal**: normalisation, validation and comparison proven correct on all 10 samples without any LLM call.
- **Steps**:
  1. `app/domain/` models: `RawExtraction`, `RawLineItem`, `NormalisedInvoice`, `LineItem`, `Reason`, `Warning`, `Check`, enums.
  2. `app/normalise/`: N-1 to N-10 as pure functions.
  3. `app/validation/`: V-1 to V-3 and W-1 to W-3, a rule list, and `validate()` returning status, reasons, warnings and checklist.
  4. `app/eval/compare.py`: the comparator (section 3.4.2) and the expected-cause table.
  5. `tests/fixtures/as_written/invoice_01..10.json`: hand-written raw extractions, values exactly as written on each invoice.
  6. Tests: (a) for each sample, as-written fixture → normalise → validate → compare with `expected.json`: all 8 fields, status and cause match; (b) unit tests per rule: `31/02/2026`, `29/02/2027` vs `29/02/2028`, `03/11/2026` day-first, `Oct 28, 2026`, every currency symbol in the map, unknown symbol, `ROUND_HALF_UP` on `0.085`, negative discount line, null tax, missing line amount, whitespace collapsing; (c) comparator unit tests.
- **Output**: `app/domain/`, `app/normalise/`, `app/validation/`, `app/eval/compare.py`, `tests/unit/`, `tests/fixtures/as_written/`.
- **Done when**: `make check` passes; the as-written test reports 10/10 on every scored field, status 10/10, cause match 3/3; no network access in unit tests.
- **Dependencies**: Phase 1 (SPEC).

#### Phase 3 — Extraction

- **Goal**: a DeepSeek client that returns a schema-valid raw extraction, with one repair retry, usage and cost; tests never call the network.
- **Steps**:
  1. Verify in the DeepSeek docs and record in `docs/DECISIONS.md`: model id `deepseek-flash`, how to disable thinking mode, whether `temperature` is honoured, usage field names, peak prices and their column mapping.
  2. `app/extraction/prompts/extract_v1.md`: transcription rules (section 3.1), the word "json", an output example built from an invented invoice (not from the samples).
  3. `app/extraction/client.py`: `openai` SDK with `base_url`, timeout, JSON mode, `max_tokens`, non-thinking; returns content, usage, latency, returned model.
  4. `app/extraction/extract.py`: parse into `RawExtraction`; repair retry; `ExtractionFailed` / `LLMUnavailable`.
  5. `app/observability/cost.py`: cost formula (section 3.4.4) with `Decimal`.
  6. Record fixtures: one live call per sample, saved to `tests/fixtures/llm_responses/invoice_XX.json` (content, usage, model returned); reviewed by hand against the as-written fixtures.
  7. Tests with a fake client: valid first call; invalid then repaired; invalid twice → `ExtractionFailed`; blank content → repair; timeout → `LLMUnavailable`; cost of 2 calls summed; cost formula on known numbers.
- **Output**: `app/extraction/`, `app/observability/cost.py`, `tests/fixtures/llm_responses/`, tests.
- **Done when**: `make check` passes; one live extraction of invoice_03 returns `currency_raw: "DA"` and `total: "320824.00"`; fixtures for all 10 samples exist; every difference between LLM fixtures and as-written fixtures is listed in `docs/NOTE.md`.
- **Dependencies**: Phase 2 (`RawExtraction`), a DeepSeek API key.

#### Phase 4 — Pipeline, API and storage

- **Goal**: the end-to-end path; accepted, rejected and failed are all stored and returned per section 4.2.
- **Steps**:
  1. `db/init.sql`: `invoices`, `line_items`, `eval_runs`, `eval_results` with indexes (section 4.3).
  2. `app/storage/`: SQLAlchemy models and repository.
  3. `app/intake/`: text adapter.
  4. `app/pipeline.py`: `process_invoice()` (5 steps, timing, cost, failure path).
  5. `app/api/`: routes, response models, uniform error handlers (422, 404, 502, 500).
  6. Integration tests (in the container, `make test`) with the fake LLM client: accepted → 200 and rows; rejected → 200 with reasons; extraction failure → 502 and a `failed` row; empty text → 422 and no row; `GET /api/invoices?status=rejected`.
- **Output**: `db/init.sql`, `app/storage/`, `app/intake/`, `app/pipeline.py`, `app/api/`, `tests/integration/`.
- **Done when**: `make check` and `make test` pass; on the live stack, `curl -s -X POST http://localhost:8090/api/invoices -H 'Content-Type: application/json' -d @<invoice_04 as JSON>` returns `rejected` with `totals_mismatch`; the row is visible with `docker compose -p document-intake exec db psql -U $POSTGRES_USER -d $POSTGRES_DB -c "select status, rejection_reasons from invoices order by created_at desc limit 1"`.
- **Dependencies**: Phases 2 and 3.

#### Phase 5 — Evaluation

- **Goal**: one command producing the full report, stored in PostgreSQL and Langfuse; a recorded baseline.
- **Steps**:
  1. `app/eval/__main__.py`: load samples and `expected.json`; `--replay` uses `tests/fixtures/llm_responses/` through the fake client.
  2. Langfuse: upsert dataset `invoice-samples-v0.1`; run the pipeline as the experiment task; item and run scores (section 3.4.5); verify SDK v4 parameter names in the Langfuse docs first.
  3. Fallback loop when Langfuse is unreachable.
  4. Store `eval_runs` and `eval_results`; tag the processed invoices `source = eval`.
  5. `rich` report (section 3.4.4), `NO_COLOR` respected.
  6. Run the baseline (`make eval`), review every miss, record the numbers and the run name in `docs/NOTE.md`.
- **Output**: `app/eval/`, report, Langfuse dataset and run, baseline in `docs/NOTE.md`.
- **Done when**: `make eval-replay` and `make eval` print every metric; targets met (status 10/10, false accepts 0, every field ≥ 9/10) or each miss explained in `docs/NOTE.md`; the Langfuse run `deepseek-flash-v1-<sha>` shows 10 items with field scores; with `LANGFUSE_HOST` pointed at a closed port, `make eval` still prints the report and a warning.
- **Dependencies**: Phase 4.

#### Phase 6 — Observability

- **Goal**: every API and UI request traced in Langfuse with the 5 spans.
- **Steps**:
  1. `app/observability/tracing.py`: safe client, span helpers, generation with usage and cost.
  2. Instrument `process_invoice()`; store `langfuse_trace_id`; build `trace_url`.
  3. Test: tracing disabled or unreachable → the pipeline result is unchanged.
- **Output**: `app/observability/tracing.py`, instrumented pipeline.
- **Done when**: one `POST /api/invoices` produces a trace with `intake`, `extract` (generation with tokens and cost), `normalise`, `validate`, `persist`; the response's `trace_url` opens it through the tunnel; with Langfuse stopped or unreachable the API still returns 200.
- **Dependencies**: Phase 4 (Phase 5 reuses the same traces when done after; the order 5 then 6 follows CLAUDE.md).

#### Phase 7 — UI

- **Goal**: the three pages in section 2.3, at least the Process page.
- **Steps**:
  1. Base layout: Jinja2, Tailwind and HTMX at pinned exact versions, neutral palette with one accent colour, light and dark mode (`prefers-color-scheme`), semantic HTML landmarks.
  2. Process page and result panel partial (US-2, US-3, US-4).
  3. History page and record view (US-5).
  4. Evaluation page (US-6.6).
- **Output**: `app/web/`.
- **Done when**: processing invoice_04 in the browser shows "Rejected" with the failed `totals_match` check and its message; the whole Process flow works with the keyboard only; History filters by status and opens a record; Evaluation shows the latest run; no console errors.
- **Dependencies**: Phases 4 and 5.

#### Phase 8 — Hardening and docs

- **Goal**: deliverables complete and reproducible from a clean clone.
- **Steps**:
  1. `README.md`: what it does, how to run (`cp .env.example .env`, `make up`, `make eval`), architecture summary, links to docs.
  2. `docs/NOTE.md`: half page: what the agent got wrong, what was corrected, what we would do with two more days (section 5.2 v1.1); agent errors log complete.
  3. `docs/PROMPTS.md`: every prompt given to the coding agent, in order; export the session transcripts and redact the VM host address, SSH command and key path.
  4. Final `make eval`; numbers in `README.md` and `docs/NOTE.md`.
  5. Optional: deploy to the VM with the `/deploy` skill (only when the author asks), then verify through the SSH tunnel.
- **Output**: `README.md`, `docs/NOTE.md`, `docs/PROMPTS.md`, transcripts, final eval run.
- **Done when**: on a fresh clone with a filled `.env`, `make up` and `make eval` work; `make check` passes; `git grep` for the VM host address (value from `CLAUDE.local.md`) returns nothing; no `.env`, PDF or `CLAUDE.local.md` in `git ls-files`.
- **Dependencies**: all previous phases.

**If time runs short** (CLAUDE.md section 8): the core is protected and is always finished: extraction, validation, storage, the eval command and `docker compose`. Cut in this order, and write every cut in `docs/NOTE.md`:

1. UI polish (dark mode, layout refinements);
2. the History and Evaluation pages (the Process page always ships);
3. Langfuse tracing on the API path (eval runs in Langfuse are kept).

### 5.2 Phased Rollout beyond the test

| Release | Scope | Exit criteria |
|---|---|---|
| **MVP (this test)** | The brief's six requirements: text API, LLM extraction, code validation with stored rejections, PostgreSQL, one-command eval with accuracy and cost, one-command containers; plus the UI (Process, History, Evaluation), Langfuse tracing and dataset runs | SC-1 to SC-5 met; deliverables sent |
| **v1.1 (the "two more days")** | 1. **More and harder test invoices**: ≥ 50, with a held-out set never used while writing prompts; US-format dates, OCR-like noise, multi-page, credit notes, unknown symbols, injected instructions. 2. **Confidence signals**: per-field grounding check (every extracted string and number must appear in the source text, after number-format normalisation) and agreement between two extractions; low confidence routes to review. 3. **Human review queue** for rejected and low-confidence invoices: correct a field, re-validate, keep both versions. 4. Subtotal cross-check warning. 5. Self-hosted LLM evaluated against DeepSeek with the same dataset. 6. Langfuse server upgrade (≥ 4.59.0) and SDK v5. 7. Alembic migrations. | Held-out accuracy reported with the same metrics; false accepts 0 on the larger set; review queue usable end to end |
| **v2.0** | 1. **PDF intake**: text layer first, **OCR fallback** for scanned pages, as a new input adapter. 2. **Async ingestion**: queue, batch upload, retries, idempotency keys. 3. **Supplier master-data matching** and duplicate-invoice detection (supplier + number + amount). 4. Authentication, multi-tenancy, retention jobs, backups. 5. Production deployment behind the reverse proxy. | Agreed with Cognivra once v1.1 numbers are known |

### 5.3 Technical Risks

| # | Risk | Likelihood | Impact | Mitigation | How we detect it |
|---|---|---|---|---|---|
| R-1 | LLM "fixes" a total, a date or a missing field (invents an invoice number, corrects 4539 to 4439, turns 31/02 into 28/02) | Medium | High (false accept) | Prompt forbids computing and filling; `date_raw` / `currency_raw` as written; code decides; trap invoices 04, 07, 09 in every eval | False-accept count; per-item `cause_match` score; raw output compared with as-written fixtures |
| R-2 | Day-first assumption wrong for US-style `MM/DD` invoices | Medium (in real data) | High (wrong date, possibly valid-looking) | Rule is explicit, in one function, documented in QUESTIONS and DECISIONS; ambiguous formats never guessed | Question to Cognivra; v1.1 test set includes US-format invoices |
| R-3 | Unknown currency symbol (`£`, `AED`, `د.إ`, `CHF`) | Medium | Medium (false reject) | Unknown → `null` → rejected with the symbol in the message; the map is one line per symbol | Rejections with `missing_field: currency` in History; eval misses |
| R-4 | JSON or schema failures (blank content, truncated JSON, wrong types) | Low–Medium | Medium (502) | JSON mode, schema with `extra="forbid"`, `max_tokens`, one repair retry including the error | Schema-failure and retry counts in the report; `failed` rows |
| R-5 | Prompt overfitted to the 10 samples | High | High (good score, poor production accuracy) | No sample content in the prompt; general rules; 10/10 not claimed as accuracy; v1.1 held-out set | Accuracy drop on new invoices; review of prompt diffs |
| R-6 | Model or price changes (DeepSeek retires or remaps a model id, as with `deepseek-v4-flash`; prices change) | Medium | Medium (silent behaviour or cost change) | Model and prices from env; returned model string stored per record; eval run names include the model | `model_returned` differs from expected; eval comparison against baseline |
| R-7 | DeepSeek outage or slow responses | Medium | High during the review call | 30 s timeout, transport retries, 502 stored as `failed`; `make eval-replay` runs from recorded fixtures with no API | 502 `llm_unavailable` count; latency p95 in the report |
| R-8 | Langfuse unreachable (VM down, tunnel closed, wrong host) | Medium | Low | Every Langfuse call wrapped; health shows `"langfuse": "unreachable"`; eval falls back to PostgreSQL and still prints | Health endpoint; eval warning; `eval_runs.langfuse_status` |
| R-9 | Decimal / rounding mistakes (float parsing, half-even rounding, `1,068.00` read as 1.068) | Medium | High (wrong totals, false reject or accept) | `Decimal` from strings only; `ROUND_HALF_UP`; numbers requested as decimal strings; unit tests on each number format in the samples | Phase 2 as-written test; `precision_lost` warnings; total misses in eval |
| R-10 | Confidential data in the repository (brief PDF, VM host, SSH details, API keys, transcripts) | Medium | High | `.gitignore` for `*.pdf`, `.env`, `CLAUDE.local.md`; transcripts redacted; secrets only in env | `git check-ignore` and `git grep` checks in Phases 0 and 8 |
| R-11 | Timebox overrun (UI and Langfuse runs are the largest unknowns) | High | Medium | Phase budgets; cut order in 5.1; core protected | Cumulative time against the phase table |
| R-12 | Langfuse SDK v4 API differs from what the docs show (experiment runner parameters, link format) | Medium | Low–Medium | Read the v4 docs before Phase 5; fallback loop shares the comparator; links fall back to the dataset page | Phase 5 tests; manual check of the run in the UI |
| R-13 | Prompt injection inside invoice text | Low (samples) / Medium (real data) | Medium | No tools; strict schema; code decides; UI escapes text | v1.1 test set includes injected instructions |

---

## Appendix A — Traceability: brief requirement → PRD → phase → check

| Brief item | PRD section | Phase | Verified by |
|---|---|---|---|
| T1 API endpoint returns the listed fields | 2.2 US-1, 4.2 | 4 | Integration tests; `curl` on invoice_04 |
| T2 Extraction uses an LLM | 3.1, 3.2 | 3 | Live extraction; Langfuse generation |
| T3 Validation (lines + tax = total, valid date, required fields); failures stored as rejected with reason | 4.4, 2.2 US-4 | 2, 4 | As-written test 10/10; rejected rows with reasons |
| T4 Results stored in PostgreSQL | 4.3 | 4 | `psql` check |
| T5 One command runs 10 samples, accuracy per field, cost per document | 3.4, 2.2 US-6 | 5 | `make eval` output |
| T6 One command starts the service in containers | 2.2 US-8 | 0 | `make up`, health 200 |
| S1 Repository link | 4.8 (private GitHub) | 0, 8 | Remote exists, reviewers invited |
| S2 Spec written before the code | 5.1 Phase 1 | 1 | `docs/PRD.md`, `docs/SPEC.md` dated before feature code |
| S3 Agent session history / prompts | 5.1 Phase 8 | 8 | `docs/PROMPTS.md`, redacted transcripts |
| S4 Half-page note | 5.1 Phase 8, 5.2 v1.1 | 8 | `docs/NOTE.md` |
| Review call: one small change live | 2.2 US-10 | 1 (SPEC change points) | Change made with `make check` green |

## Appendix B — Decisions made while drafting (confirmed 2026-11-26)

These were not covered by the discovery answers. The author confirmed all eight on 2026-11-26. They are written into the document above; each can be changed in one place.

1. **Money as decimal strings in the API** (`"1842.30"`), quantity as a decimal string as written (D-009, section 4.2).
2. **A line item without an amount is a missing required field** (`missing_field`, `line_items[n].amount`), because the sum rule cannot be checked without it; missing quantity or unit price is allowed (V-1).
3. **French month names are parsed** in addition to English (N-4), since the sample set includes French invoices.
4. **New environment variables**: `LANGFUSE_UI_URL`, `LANGFUSE_PROJECT_ID`, `LLM_TIMEOUT_SECONDS`, `LLM_MAX_TOKENS`, `MAX_INVOICE_CHARS`, `GIT_SHA` (section 4.5).
5. **Phase time split** in section 5.1 (sums to 180 minutes, Phase 0 counted at 25 with about 20 already spent).
6. **Change-acceptance rule** for prompt or model changes (section 3.3): false accepts 0, no field loses a point, status 10/10, every changed item explained.
7. **Health endpoint**: 503 when the database is down, 200 with `"langfuse": "unreachable"` when only Langfuse is down (section 4.2.6).
8. **UI routes** under `/ui/...` for HTMX fragments, `/history`, `/evaluation` (section 4.2.7).
