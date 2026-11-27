# CLAUDE.md — document-intake-service

Guide for any coding agent working in this repository.

---

## 1. Context

Practical test for Cognivra AIX (AI-native software engineer). The brief is `Cognivra_AIX_Practical_Test_AI_Native_Engineer_v0.1.pdf`; the samples are in `data/samples/` (10 invoices in `invoices/`, `expected.json`, `README.txt`), unchanged from the delivered `samples_v0.1` set.

**The ask:** a service that takes a supplier invoice as **plain text** and returns structured fields:
supplier name, invoice number, invoice date, currency, total, tax amount, and line items (description, quantity, unit price, amount).

**Hard requirements from the brief**
1. An API endpoint receives the invoice text and returns the structured result.
2. The extraction uses an LLM.
3. The result is validated before it is accepted (lines + tax = total, valid date, required fields present). An invoice that fails is **stored as rejected, with the reason**.
4. Results are stored in PostgreSQL.
5. **One command** runs the 10 samples, compares them with `expected.json`, and prints **accuracy per field** and **cost per document**.
6. **One command** starts the whole service, in containers.

**Deliverables:** repo link · the spec written before the code · agent session history / prompts · a half-page note (what the agent got wrong, what was corrected, what we would do with two more days).

**Constraints:** about 3 hours of work. An unfinished part explained in the note is acceptable. In the review call (45 min) we walk through the spec and the code, then make **one small change live with the agent**, so the code must be easy to change.

---

## 2. Skills

Project skills live in `.claude/skills/` and are pinned in `skills-lock.json` (restore with `npx skills experimental_install`). Use them as follows.

### `prd` — requirements

Use when writing or updating `docs/PRD.md`, and whenever scope, success criteria, non-goals, evaluation strategy or risks change.

- Follow its Strict PRD Schema. Section 3 (AI System Requirements) carries the evaluation strategy from section 7 of this file; section 5 (Risks & Roadmap) carries the risks and the MVP → next steps split.
- Discovery: the brief and this file already answer most questions. Ask the user only about real gaps (at least two, as the skill requires), and never re-ask what is decided here.
- `docs/PRD.md` is the single project document: requirements, the build contract (§4.10 to §4.13), decision records (Appendix C) and open questions for Cognivra with the assumption we use until they answer (Appendix D).
- Success criteria must be measurable and match the eval targets in section 7.
- Anything not decided is marked `TBD`, never invented.

### `software-engineer` — all code and code-adjacent docs

Applies to every code change. In this repo it means:

- **Spec first:** `docs/PRD.md` (§4.10 to §4.13) is the build contract. Read it before changing a module. If code and PRD disagree, stop, ask, then update the PRD before the code.
- **Atomic changes:** code and its tests together; each change passes `make check` (lint, types, tests) before it is called done.
- **Git:** follow `.claude/rules/git-workflow.md`, which is the user's standing direction and overrides the skill's "no git modifications" default: commit on `dev` after every finished step, fix or enhancement; push `dev` and open or update the `dev → main` pull request at the end of each PRD phase and after each fix or enhancement, using the `checkpoint` skill. Never commit or push to `main`, never force-push, never merge.
- **Stop and ask** before adding `# type: ignore`, `noqa`, `Any`, or any suppression, and whenever requirements are unclear.
- **Disagree when there is a better way:** say so, with the technical reason, before doing what was asked.
- **Facts, not memory:** check official docs for library and API details (see section 3).
- **No noise:** no comments that restate code, no leftover `TODO`/`FIXME`, no emojis.
- **CLI output** (the eval report): colour via a library (`rich`), respects `NO_COLOR`, no hardcoded ANSI codes.
- **UI:** semantic HTML, keyboard accessible, ARIA where needed, minimal JavaScript (HTMX only).

---

## 3. Locked decisions (stack)

| Concern | Choice |
|---|---|
| Language | Python 3.12, dependencies managed with `uv` (`pyproject.toml` + `uv.lock`) |
| API | FastAPI, Pydantic v2, `pydantic-settings` for config |
| LLM | **DeepSeek** API through the `openai` Python SDK (`base_url=https://api.deepseek.com`). Model set by `LLM_MODEL` (e.g. `deepseek-chat`; confirm current model IDs in the DeepSeek docs) |
| LLM output | JSON mode (`response_format={"type": "json_object"}`; the prompt must contain the word "json") + validation against a Pydantic schema + **one** repair retry that includes the validation error |
| Validation | Plain Python functions. **No LLM in validation** |
| Money | `decimal.Decimal`, quantised to 2 places. Never `float` for money |
| Database | PostgreSQL 16, SQLAlchemy 2 (typed ORM), psycopg 3. Schema from `db/init.sql` (no migration tool within the timebox) |
| Tracing and eval | **Langfuse v4**, self-hosted on our VM. Use the Langfuse Python SDK v4 (`langfuse>=4,<5`): SDK v5 needs server ≥ 4.59.0 and the VM runs 4.56.0 (PRD D-006) |
| UI | Server-rendered: FastAPI + Jinja2 + HTMX + Tailwind, served by the same container as the API. No JS build step |
| Containers | `Dockerfile` (multi-stage, slim) + `docker-compose.yml` (`api`, `db`) |
| Quality | pytest (unit tests never call the LLM), ruff (lint + format), mypy (types) |
| CLI output | `rich` |

**Do not guess library APIs.** For the Langfuse v4 SDK, the DeepSeek API (models, JSON mode, usage fields, pricing), HTMX and Tailwind, check the official docs before writing code. Langfuse v4 is newer than most training data, so read its docs first.

---

## 4. Architecture

```
            POST /api/invoices  (text)          UI (HTMX) ──┐
                     │                                      │
                     ▼                                      ▼
  ┌─────────────┐  ┌─────────────┐  ┌──────────────┐  ┌────────────┐  ┌──────────┐
  │ input       │→ │ extract     │→ │ normalise    │→ │ validate   │→ │ persist  │→ response
  │ adapter     │  │ (LLM)       │  │ (code)       │  │ (code)     │  │ (Postgres)│
  └─────────────┘  └─────────────┘  └──────────────┘  └────────────┘  └──────────┘
   text today;      values AS        dates, currency    rules from      raw text, raw LLM
   PDF later        WRITTEN; no      codes, Decimal     the brief;      output, result,
                    arithmetic       2dp                reasons list    tokens, cost, trace id
                     └──────────────── one Langfuse trace per document, one span per step ───────┘
```

Module boundaries (each step is a pure function or a thin adapter, easy to test and to change live):

- `app/intake/` — input adapter. `text → text` today. PDF is a future adapter here; nothing downstream changes.
- `app/extraction/` — prompt (versioned file), DeepSeek client, schema of the raw extraction, retry.
- `app/normalise/` — date parsing, currency mapping, number handling. Pure functions.
- `app/validation/` — rule functions; each returns a list of reasons (empty = pass).
- `app/storage/` — SQLAlchemy models and repository.
- `app/api/` — JSON routes. `app/web/` — HTML routes, templates, static files.
- `app/eval/` — the eval runner (`python -m app.eval`).
- `app/observability/` — Langfuse setup and cost calculation.

---

## 5. Principles (non-negotiable)

1. **The LLM reads, the code decides.** The LLM transcribes what the invoice says. It must never compute, correct, complete or guess. A total that does not add up stays wrong; a missing invoice number stays `null`. Acceptance is decided only by code.
2. **Split the work by what each side is reliable at.**
   - LLM: find the fields in free text, convert written numbers to plain decimals (`14 500,00` → `14500.00`, `1,068.00` → `1068.00`) as a format change only, return the date **exactly as written** (`date_raw`), and return the currency **exactly as written** (`currency_raw`: `DA`, `SR`, `€`, `US$`).
   - Code: parse the date (an invalid date such as `31/02/2026` becomes `null` and causes a rejection), map currency to ISO 4217, quantise to 2 places, run validation.
3. **Rejected is a business result, not an error.** A rejected invoice returns HTTP 200 with `status: "rejected"` and `rejection_reasons`. HTTP errors are reserved for bad input (422) and failed extraction (502, recorded with status `failed`).
4. **Everything is auditable.** Each record stores the raw text, the raw LLM output, the normalised result, the validation outcome, prompt version, model, tokens, cost, latency and the Langfuse trace id.
5. **Deterministic where possible.** Fixed LLM settings (temperature 0 where the model supports it), versioned prompt, pinned dependencies, so eval runs can be compared.
6. **Secrets stay out of git.** `.env` is ignored. `.env.example` lists every variable with a placeholder.
7. **Simple beats clever.** No abstraction layers "for later" except the input adapter, which the PDF case justifies. Prefer one obvious file over a framework.

---

## 6. Domain rules (from `data/samples/README.txt`)

- `invoice_date`: ISO `YYYY-MM-DD`, or `null` when the written date is not a real date.
- Date parsing order for numeric dates: **day first** (`03/11/2026` → 2026-11-03, `12.11.2026` → 2026-11-12). ISO and month-name formats are unambiguous. This assumption is in the PRD open questions (Appendix D, Q1) and risks (US-style MM/DD would break it).
- `currency`: ISO 4217 code whatever symbol is used. Initial map: `SAR, SR, ر.س → SAR` · `USD, $, US$ → USD` · `EUR, € → EUR` · `DZD, DA, دج → DZD`. Unknown symbol → `null` → rejected (required field missing).
- Numbers: plain decimals with two places. A discount is a line item with a **negative amount**.
- `status`: `accepted` or `rejected`. A rejected invoice carries the reason(s); the wording may differ from `expected.json`, the cause must match.
- For a rejected invoice, the fields hold the values as written on the invoice.
- **Validation rule:** accepted only when
  - `sum(line_items.amount) + tax_amount == total` (exact, after quantising to 2 places),
  - `invoice_date` is a valid date,
  - `supplier_name`, `invoice_number`, `invoice_date`, `currency` and `total` are present.
- Not part of acceptance (recorded as **warnings** only): `quantity × unit_price != amount` on a line. The reasoning is PRD decision D-002.

Known traps in the samples (the eval must show we handle them):
`invoice_04` totals do not add up by 100 → rejected · `invoice_07` date `31/02/2026` → rejected, date `null` · `invoice_09` no invoice number → rejected · `invoice_03` French number format, `DA` · `invoice_05` negative discount line · `invoice_06/08` one-line invoices, no table · `invoice_10` `US$`.

**Out of scope** (do not build; the PRD non-goals hold the full list): PDF/image intake and OCR · authentication and multi-tenancy · async queue and batch ingestion · human review workflow · currency conversion · supplier master-data matching · migration tooling · production hardening.

---

## 7. Evaluation

**Scored fields** (per invoice, as the README defines): `supplier_name`, `invoice_number`, `invoice_date`, `currency`, `total`, `tax_amount`, `line_items` (all lines correct: same count, same order, every sub-field matches), `status`.

**Comparison rules:** numbers equal at 2 decimal places · dates exact ISO string or both `null` · strings exact after trimming and collapsing whitespace (case kept) · `null` matches only `null`.

**Metrics printed by `make eval`:**
- accuracy per field over the 10 invoices, plus overall document exact-match rate
- **false-accept count** (an invoice expected `rejected` but accepted). Target 0.
- false-reject count (expected `accepted` but rejected)
- rejection-cause match for rejected invoices
- cost per document (mean and total, USD) from the API usage fields (cache hit / cache miss input tokens, output tokens) × prices from config
- latency per document (p50, max), JSON-schema failure and retry counts
- every miss listed with expected vs actual

**Targets for this sample set:** status 10/10, false accepts 0, every field ≥ 9/10, cost per document reported.

**Langfuse:**
- One trace per processed document, with spans `intake`, `extract` (LLM generation with model, tokens, cost), `normalise`, `validate`, `persist`.
- The 10 samples are a Langfuse **dataset** (`invoice-samples-v0.1`). Each `make eval` is a dataset run named `<model>-<prompt_version>-<git_sha>`, with one score per field per item.
- The eval must still print its table when Langfuse is unreachable (log a warning, continue).

---

## 8. Build order

Each slice ends green (`make check` passes, `docker compose up` works) and committed on `dev` before the next starts; the end of a slice is a `checkpoint` (push + pull request to `main`).

1. Skeleton: `pyproject.toml`, app package, `/health`, Dockerfile, compose with Postgres, `.env.example`, Makefile.
2. Normalisation and validation as pure functions, unit-tested against all 10 expected results (no LLM needed).
3. Extraction: versioned prompt, DeepSeek client, schema, repair retry, cost calculation.
4. Pipeline + `POST /api/invoices` + persistence (accepted and rejected both stored).
5. Eval command: printed report, then Langfuse dataset run and scores.
6. Langfuse tracing on the API path.
7. UI (section 9).
8. `README.md`, `docs/NOTE.md`, `docs/PROMPTS.md`.

**If time runs short**, the core is protected: extraction, validation, storage, the eval command and docker compose must be complete. Cut in this order: UI polish → the History and Evaluation pages → Langfuse tracing on the API path. The UI always ships at least the **Process** page. Write any cut in `docs/NOTE.md`.

---

## 9. UI

Server-rendered with Jinja2 + HTMX + Tailwind. Pin exact versions of HTMX and Tailwind. Clean and professional: neutral palette, one accent colour, clear typography, generous spacing, light and dark mode, readable on a laptop screen during a call.

Pages:
- **Process**: paste invoice text or pick one of the samples → submit (HTMX, no full reload) → result panel: status badge (accepted / rejected), extracted fields beside the original text, line-items table, a validation checklist with a pass/fail mark per rule and the reasons, cost, latency, link to the Langfuse trace.
- **History**: table of processed invoices (status, supplier, number, total, currency, date processed), filter by status, open any record.
- **Evaluation**: latest eval run — accuracy per field as bars, false accepts / false rejects, cost per document, per-invoice table of misses (expected vs actual), link to the Langfuse dataset run.

---

## 10. Repository layout (target)

```
document-intake-service/
├── CLAUDE.md
├── CLAUDE.local.md            # local only (git-ignored): VM connection and facts
├── README.md                  # how to run, overview, links to docs
├── .claude/
│   ├── settings.json          # project hooks (git guard)
│   ├── hooks/guard-git.mjs    # blocks commits/pushes to main, force pushes, PR merges
│   ├── rules/                 # deployment.md, git-workflow.md
│   └── skills/                # prd, software-engineer (pinned in skills-lock.json), deploy, checkpoint
├── skills-lock.json
├── docs/
│   ├── PRD.md                 # single project doc: requirements, build contract, decisions, open questions
│   ├── LOOP_PROMPT.md         # build loop prompt (/loop)
│   ├── NOTE.md                # agent errors log + final half-page note (created by the first checkpoint)
│   └── PROMPTS.md             # prompts given to the coding agent, in order (created by the first checkpoint)
├── app/                       # see section 4
│   └── extraction/prompts/    # extract_v1.md, ...
├── db/init.sql
├── data/samples/              # README.txt, expected.json, invoices/invoice_01..10.txt (unchanged)
├── tests/
├── Dockerfile
├── docker-compose.yml
├── docker-compose.prod.yml    # VM overrides: 127.0.0.1 ports, restart, healthchecks, host-gateway
├── Makefile
├── .env.example
└── pyproject.toml / uv.lock
```

---

## 11. Commands

```bash
make up        # docker compose up -d --build   (api + db; UI on http://localhost:8000)
make down      # docker compose down
make eval      # docker compose run --rm api python -m app.eval
make check     # lint + types + tests: ruff check, ruff format --check, mypy, pytest
make test      # docker compose run --rm --build test   (pytest in a dev-dependency image, test database)
make logs      # docker compose logs -f api
```

Environment (see `.env.example`): `DATABASE_URL`, `LLM_BASE_URL`, `LLM_API_KEY`, `LLM_MODEL`, `LLM_PRICE_INPUT_CACHE_HIT_PER_MTOK`, `LLM_PRICE_INPUT_CACHE_MISS_PER_MTOK`, `LLM_PRICE_OUTPUT_PER_MTOK`, `PROMPT_VERSION`, `LANGFUSE_HOST`, `LANGFUSE_PUBLIC_KEY`, `LANGFUSE_SECRET_KEY`.

Langfuse runs on the same VM in its own compose project: reach it from the `api` container through the host (`host.docker.internal`), not `localhost`.

**Deployment:** Docker Compose on our shared VM. Rules in `.claude/rules/deployment.md` (always read before touching the VM); the procedure is the `/deploy` skill (`/deploy`, `/deploy rollback`, `/deploy status`), run only when the user asks, except the phase-check deploys of `dev` HEAD that the build loop runs under the standing approval in `deployment.md`. The service runs on the VM, not on local Docker: locally only `make check` runs. Connection details live only in `CLAUDE.local.md`, which is git-ignored: never copy them into a committed file.

---

## 12. Rules for the coding agent

- Never edit `data/samples/` or `expected.json` to make a test or the eval pass.
- Never weaken a validation rule or a test to get green. Fix the cause or ask.
- Never let the LLM decide acceptance, fix numbers or fill missing values.
- Run `make eval` after any change to extraction, normalisation or validation, and compare with the previous run.
- Every change to the prompt bumps `PROMPT_VERSION` and creates a new prompt file; old versions stay for comparison.
- Type hints everywhere; small functions; names from the domain (`invoice`, `line_item`, `rejection_reason`).
- When the agent gets something wrong and it is corrected, add one line to the "Agent errors log" in `docs/NOTE.md` right away: what it did, why it was wrong, the fix.
- Append each prompt given to the coding agent to `docs/PROMPTS.md`.
- Pricing, model IDs and SDK APIs change: read them from config or verify them in official docs, never hardcode from memory.
