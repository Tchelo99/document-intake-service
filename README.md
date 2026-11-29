# document-intake-service

Takes a supplier invoice as plain text and returns its fields: supplier, invoice number, date, currency, total, tax and line items. An LLM (DeepSeek) reads the text; plain Python decides. Every invoice is stored in PostgreSQL, accepted or rejected with the reasons, and traced in Langfuse.

**The LLM reads, the code decides.** The model transcribes what the invoice says (dates and currency symbols exactly as written, numbers reformatted to plain decimals) and never computes, corrects or fills a value. Code parses the date, maps the currency to ISO 4217, rounds money to 2 places and runs the validation rules. An invoice is accepted only when the line items plus tax equal the total exactly, the date is a real date, and supplier, number, date, currency and total are present.

## Run it

Needs Docker with Compose (x64 or Apple Silicon). A DeepSeek API key is needed only for live LLM calls.

```bash
make up                  # creates .env from .env.example if missing, builds, starts api + db, waits until healthy
make eval                # the 10 samples against the live LLM: accuracy per field, cost per document
make eval-replay         # the same from recorded LLM answers: no API key, no cost
```

`make up` is the one command. The first time it writes `.env`; put your key in `LLM_API_KEY` there (and change `POSTGRES_PASSWORD` if you like), then run `make up` again. Without `make`: `cp .env.example .env && docker compose -p document-intake up -d --build --wait`. The UI and API are on `http://localhost:8090`.

| Command | What it does |
|---|---|
| `make up` / `make down` | start / stop the `api` and `db` containers (`-p document-intake`) |
| `make eval` | run the 10 samples through the live pipeline, print the report, store the run (and a Langfuse dataset run when reachable) |
| `make eval-replay` | the same from recorded LLM answers in `tests/fixtures/llm_responses/`: no API cost, deterministic |
| `make check` | ruff lint and format check, mypy (strict), unit tests (no network, no database) |
| `make test` | all tests in a container with dev dependencies, against the `<POSTGRES_DB>_test` database |
| `make logs` | API logs: one JSON line per event, never the invoice text |
| `make bruno` | the Bruno collection against `http://localhost:8090` (needs the Bruno CLI; the four sample `POST`s call the LLM) |

Langfuse is optional: with `LANGFUSE_HOST` empty or unreachable the service and the eval work the same, without traces.

## Use it

**UI** at `http://localhost:8090`: *Process* (paste text or load a sample, see the result beside the original), *History* (filter by status, open any stored record), *Evaluation* (the latest eval run).

**Public test deployment** at `http://157.173.113.252:8090` (shared VM). Every endpoint but `GET /health` needs `Authorization: Bearer <token>`; ask the maintainer for the token (never committed). The UI pages are reachable on the public URL, but the Process form posts to `/ui/process`, which also requires the token, so use Bruno or `curl` to exercise the API.

**API**:

```bash
curl -s -X POST http://157.173.113.252:8090/api/invoices \
  -H "Authorization: Bearer $DIS_TOKEN" \
  -H 'Content-Type: application/json' \
  -d '{"text": "Sample Print Works\nINVOICE PW-00731\n...", "source_name": "invoice_04.txt"}'
```

| Request | Response |
|---|---|
| `POST /api/invoices` `{"text", "source_name"?}` | `200` with `status` `accepted` or `rejected` (plus `rejection_reasons`), the fields, the validation checks, cost, latency and trace link; `401` for missing or invalid bearer token; `422` for empty or too-long text; `502` when no valid extraction could be made (`extraction_failed`, `llm_unavailable`), stored as `failed` |
| `GET /api/invoices?status=&source=&limit=&offset=` | stored records, newest first |
| `GET /api/invoices/{id}` | one stored record, same body as the POST |
| `GET /health` | database and Langfuse reachability |

Money is returned as strings with 2 decimals (`"4539.00"`), never as floats. A rejected invoice is a business result (HTTP 200), not an error.

**Bruno collection** in [`bruno/`](bruno/): every endpoint with documentation and tests, including one accepted and three rejected samples (04 totals, 07 date, 09 number), invalid input and an unknown id. Open the folder in [Bruno](https://www.usebruno.com/) and pick the `local` or `vm` environment, or run it with the [Bruno CLI](https://docs.usebruno.com/bru-cli/overview) (`npm install -g @usebruno/cli`).

The bearer token is a Bruno **secret variable** (`apiToken`). To run from the CLI, copy `bruno/.env.example` to `bruno/.env` (git-ignored) and set `apiToken=<token>`; `make bruno` reads it and passes it to the CLI without writing it to any tracked file. From the Bruno app, set it under the environment's gear icon > Secret vars tab.

```bash
make bruno                       # local, whole collection (no token needed when API_BEARER_TOKEN is empty)
make bruno BRUNO_ENV=vm          # against the public VM, bearer taken from bruno/.env
cd bruno && bru run --env vm -r --reporter-json bruno-report.json   # same, with a JSON report (apiToken from bruno/.env auto-loaded by make; for a direct call, pass --env-var apiToken=$TOKEN)
```

The four `POST` samples call the LLM; the other requests cost nothing.

Last run against the VM (release `03d2fa5`, 2026-11-27):

| Request | Result |
|---|---|
| `GET /health` | 200, database and Langfuse ok |
| `POST` invoice_01 | 200 `accepted` |
| `POST` invoice_04 / 07 / 09 | 200 `rejected`: `totals_mismatch` / `invoice_date_invalid` / `missing_field` (`invoice_number`) |
| `POST` empty text | 422 `invalid_input` |
| `GET` list, by id, unknown id | 200, 200, 404 `not_found` |
| Total | 9/9 requests, 13/13 tests, 0.000968 USD for the four LLM calls, about 0.9 s each |

The live OpenAPI schema is at `/docs` and `/openapi.json`.

## Results on the 10 samples

Final live run `deepseek-flash-v1-03d2fa5` (prompt `v1`), the same as the Phase 5 baseline:

| | Result |
|---|---|
| Accuracy, each of the 8 scored fields | 10/10 |
| Status, false accepts, false rejects | 10/10, 0, 0 |
| Rejection cause (invoices 04, 07, 09) | 3/3 |
| Cost per document | 0.000257 USD (DeepSeek peak prices, an upper bound) |
| Latency per document | p50 1026 ms, max 1265 ms |

Ten samples say little about harder invoices; the misses of a run are listed one by one in the report and on the Evaluation page.

## How it works

```
text ─▶ intake ─▶ extract (LLM) ─▶ normalise ─▶ validate ─▶ persist ─▶ response
        clean      values as        dates, ISO     rules from   raw text, LLM output,
        text       written, JSON    currency,      the brief    result, tokens, cost,
                   + 1 repair       Decimal 2dp                 trace id
        └──────────── one Langfuse trace per invoice, one span per step ────────────┘
```

| Path | Role |
|---|---|
| `app/intake/` | input adapter (text today; a PDF adapter would go here) |
| `app/extraction/` | versioned prompt (`prompts/extract_v1.md`), DeepSeek client, schema, one repair retry, replay client |
| `app/normalise/`, `app/validation/` | pure functions: dates (day first), currency map, money; the acceptance rules and warnings |
| `app/pipeline.py` | `process_invoice()`: the five steps, timing, cost, failure path |
| `app/storage/`, `db/init.sql` | SQLAlchemy models and repository; the schema |
| `app/api/`, `app/web/` | JSON routes; Jinja2 + HTMX pages (Tailwind compiled at image build) |
| `app/eval/` | `python -m app.eval`: runner, comparator, report, Langfuse dataset run |
| `app/observability/` | Langfuse tracer, cost formula, JSON logging |

## Documents

- [`docs/PRD.md`](docs/PRD.md): the spec written before the code, used as the build contract; decision records in Appendix C, open questions for Cognivra with our working assumptions in Appendix D.
- [`docs/NOTE.md`](docs/NOTE.md): what the agent got wrong and how it was corrected, the eval and VM check logs, what we would do with two more days.
- [`docs/PROMPTS.md`](docs/PROMPTS.md): the prompts given to the coding agent, in order.
- [`docs/LOOP_PROMPT.md`](docs/LOOP_PROMPT.md): the build loop the agent followed, one PRD step per iteration.

## Deployment

The service runs with Docker Compose on a shared VM, from a git clone that checks out one pushed commit. The public port 8090 is bound to `0.0.0.0` and protected by a static bearer token (`API_BEARER_TOKEN`) that lives only in the VM `.env`. The rules are in `.claude/rules/deployment.md` and the procedure in the `deploy` skill; connection details are kept out of the repository.
