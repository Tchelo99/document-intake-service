# Note

## Summary

All six brief requirements are delivered: a text API, LLM extraction, validation in code with rejections stored with their reasons, PostgreSQL, one command for the eval (accuracy per field, cost per document) and one for the containers. On top of that come the UI (Process, History, Evaluation), Langfuse traces, and a Langfuse dataset run per eval. Nothing in the cut order was cut. The live eval on the 10 samples scores 10/10 on every field with 0 false accepts, at about 0.00026 USD and 1 s per invoice (final run `deepseek-flash-v1-03d2fa5`).

**What the agent got wrong, and how it was corrected.** The 13 entries are in the log below. They fall into three kinds:

- **Unchecked assumptions about the environment.** It planned local Docker checks while the service runs on the VM, designed a deploy flow without asking how the author deploys, and ran pytest in a production image that has no dev dependencies. The author corrected all three; each became a decision record (D-012 to D-014).
- **Breaking its own rules.** It twice wrote a `type: ignore` without asking, and once committed while `make check` was failing, because a pipe hid the exit code. Its Langfuse test clients also sent DNS lookups for a fake host, although unit tests must stay off the network. The first three were caught before or right after commit, the lookups only in Phase 8. Checks now run with the exit code printed.
- **Bugs only a real run could show.** Langfuse counted input tokens twice. On the UI, keyboard users could not get past the first sample, and the sample list logged console errors. All were found by reading the trace back on the VM and by a keyboard-only browser check, not by unit tests. That is why every phase ended with checks on the deployed stack.

**Known gaps.**

- With Langfuse down, the response still carries a `trace_url` for a trace that was never stored.
- Our Langfuse server cannot read runs back through its API (v4 `events_only` mode).
- A schema change has to be applied to the VM by hand.
- The CSS exists only in the Docker image.
- Ten samples prove little about harder invoices.

**With two more days** (PRD §5.2, v1.1), in this order:

1. 50 or more harder invoices, with a held-out set: US-style dates, OCR noise, credit notes, unknown currency symbols, injected instructions.
2. A grounding check: every extracted value must appear in the source text.
3. A review queue for rejected and low-confidence invoices.
4. A subtotal cross-check warning.
5. Alembic migrations.
6. Upgrading the Langfuse server and moving to SDK v5.

## Agent errors log

One line per corrected mistake: what the agent did, why it was wrong, the fix.

- 2026-11-27: committed the PRD (Phase 1) without running `make check` because it was docs only; ruff 0.17 also formats Python code blocks inside Markdown, so `ruff format --check` failed on `docs/PRD.md`. Fix: `ruff format docs/PRD.md` (whitespace only); run `make lint` on docs commits too.
- 2026-11-27: planned the Phase 0 container check on local Docker (waited for Docker Desktop, filled prices in the local `.env`) although the service runs on the VM. The PRD checks were written for a local stack. Fix: D-012, container checks run on the VM through phase-check deploys of `dev` HEAD.
- 2026-11-27: designed deploys as `git archive` streamed from the author's machine into `releases/<sha>/` with a `current` symlink, without asking how the author wanted to deploy. The author wanted the common flow, a clone on the VM. Fix: D-013, clone on the VM with a read-only deploy key, deploys check out one pushed commit.
- 2026-11-27: wrote D-012 with `make test` running `pytest` in the `api` service on the VM, but `docker-compose.prod.yml` builds `api` without dev dependencies, so pytest is not there. Fix: D-014, a `test` compose service built with dev dependencies, against a `_test` database.
- 2026-11-27: `test_defaults_match_the_prd` read optional settings from the process environment, so it failed in the `test` container, which sets `GIT_SHA`. Fix: the fixture clears every settings variable before setting the required ones.
- 2026-11-27: wrote a `# type: ignore[misc]` and an `Any` annotation in the first domain model tests, which the rules say to ask about first. Fix: removed both before commit; frozen-ness is checked through `model_config` and `json.loads` needs no annotation.
- 2026-11-27: wrote the `totals_mismatch` message test with invoice_04's lines and tax but a stated total that added up (4439.00), so the test expected a failure that could not happen. Fix: the stated total from `expected.json` (4539.00), difference -100.00.
- 2026-11-27: committed the intake adapter while `make check` failed (ruff RUF043), because the command piped `make check` into `grep`, which hid its exit code. Fix: the unpushed commit was amended after the fix; checks now run as `make check > log; echo exit=$?`.
- 2026-11-27: wrote `"﻿"` through the file tool, which stored an invisible literal BOM character in the source. Fix: `"\N{BYTE ORDER MARK}"`, readable and immune to the escape.
- 2026-11-27: sent the generation usage to Langfuse as `input` (total) plus `input_cache_hit` and `input_cache_miss`; Langfuse sums every key containing "input", so input usage showed 2236 instead of 1118. Found by reading the trace back on the VM. Fix: only the cache hit, cache miss and output keys.
- 2026-11-27: wrote `# type: ignore[arg-type]` in the first UI tests to pass loosely typed helpers, the second time a suppression was written without asking. Fix: removed before running the checks; the helpers are typed `ProcessedInvoice`, so no suppression is needed.
- 2026-11-27: set `hx-disabled-elt="this"` on the sample select, so the select was disabled during each sample request and keyboard users could not move past the first option with the arrow keys. Found in the keyboard-only browser check. Fix: the select stays enabled and uses `hx-sync="this:replace"`, so the last choice wins.
- 2026-11-27: gave the Langfuse eval tests the host `http://langfuse.test`. The SDK keeps one client per public key, so the `test_tracing` spans later went to that host and every `make check` sent DNS lookups for it, against the rule that unit tests never touch the network. Found in Phase 8 from the exporter warnings in the `make check` output. Fix: every test client uses the closed loopback port `http://127.0.0.1:9`.
- 2026-11-28: for the public exposure (D-017) added 8090 to the VM's `docker-user-firewall.sh` using `-m multiport --dports 80,443,8090`. From my PC port 8090 still timed out while the VM itself could reach it, so a `tcpdump` on `eth0` showed inbound SYN packets arriving three times with no SYN-ACK. `multiport --dports` matches the destination port **after** DNAT, which Docker rewrites to the container port 8000, so the 8090 rule never fired and the packets hit the DROP at the end. Fix: match the pre-DNAT host port with `-m conntrack --ctorigdstport 8090 -j RETURN`, the same pattern the existing Postgres rules use. Patched the active script, the systemd-reapplied provision script, and recorded both the rule and the public URL in `CLAUDE.local.md`.
- 2026-11-29: closed Phase 8 with "one command starts the service" checked only through the VM deploy, which brings its own `.env`; a reviewer's fresh clone was never run. Reading that path found three blockers: empty `LLM_PRICE_*` values in `.env.example` make settings fail on the first request, the Tailwind binary was x64 only (the image build fails on Apple Silicon), and `.env` had to be copied by hand. Fix: prices in `.env.example`, a build-platform Tailwind stage with per-architecture checksums, `make up` creates `.env` and waits for health. The first fresh-clone run on local Docker Desktop then failed: Postgres took about 70 s to initialise on a slow disk, the `db` healthcheck (10 × 5 s, no start period) gave up, and `pg_isready` on the Unix socket also reported healthy during init, before `db/init.sql` had run. Fix: `start_period: 120s` and `pg_isready -h 127.0.0.1`, which only answers once the real server is up.
- 2026-11-29: the README promised `502 llm_unavailable` without an API key, but the `openai` SDK refuses an empty key when the client is built, inside the request dependency, so the fresh-clone POST returned `500 internal_error` and stored nothing. No test built the client without a key. Fix: `DeepSeekClient` builds no SDK client when the key is empty and `complete()` raises `LLMClientError`, which the pipeline already turns into 502 and a `failed` record; unit test added.

## Phase 3 live fixtures (2026-11-27)

Recorded with `deepseek-flash`, prompt `v1`, non-thinking mode, temperature 0: 10 calls, no repair retry, every response valid json on the first call.

- Differences between the LLM fixtures and the hand-written as-written fixtures: **none**. All 10 raw extractions are field-for-field identical (dates and currencies as written, e.g. invoice_03 `currency_raw: "DA"`, `total: "320824.00"`; invoice_07 `date_raw: "31/02/2026"`; invoice_09 `invoice_number: null`).
- Through the code side (normalise, validate, compare): 10/10 exact match, status 10/10, causes 3/3, no warnings.
- Cost at peak prices: 0.003184 USD for the 10 (0.000212 to 0.000556 per document). Latency 802 to 1820 ms per call.

## Phase 4 on the VM (2026-11-27)

- `d5cd6cf` deployed; `api` and `db` healthy, `/health` reports database and Langfuse ok.
- The VM database volume was created in Phase 0, before the tables existed, and Postgres runs `db/init.sql` only on an empty volume. With the author's approval the script was applied once by hand (`psql -v ON_ERROR_STOP=1 -f -`, 0 tables and no data before). A later schema change needs the same, or a migration tool (out of scope).
- `make test` on the VM: 239 passed (227 unit, 12 integration against `intake_test`, created by the test fixture).
- Live check: `POST /api/invoices` with invoice_04 returned `rejected` with `totals_mismatch` (one DeepSeek call, 0.000234 USD, 1292 ms); the row is in `invoices`.

## Phase 5 eval baseline (2026-11-27)

Run `deepseek-flash-v1-88c710b` (live, prompt `v1`, on the VM, recorded in Langfuse as a run of dataset `invoice-samples-v0.1`):

| Metric | Result | Target |
|---|---|---|
| Accuracy per field (all 8) | 10/10 | ≥ 9/10 |
| Status | 10/10 | 10/10 |
| Document exact match | 10/10 | — |
| False accepts / false rejects | 0 / 0 | 0 |
| Rejection cause match | 3/3 | — |
| Cost per document (mean / total, peak prices) | 0.000258 / 0.002582 USD | reported |
| Latency p50 / max | 1033 / 1286 ms | p50 ≤ 10 s |
| JSON-schema failures, repair retries, extraction failures | 0, 0, 0 | — |

No misses, so there is nothing to attribute to extraction or code. The live cost is lower than the fixture recording (0.003184 USD) because the system prompt is now served from DeepSeek's prompt cache. Ten samples say little about harder invoices (PRD risks).

Checks: `make eval-replay` prints the same table (latency then is pipeline time only, about 1 ms); with `LANGFUSE_HOST` pointed at a closed port the report still prints with the warning "Langfuse unreachable: run not recorded in Langfuse" and exits 0. Our Langfuse server runs in v4 `events_only` mode, so the run's items and scores can only be checked in the Langfuse UI (D-015); the dataset itself was read back with its 10 items.

## Phase 6 tracing on the VM (2026-11-27)

- `8ad94cb` deployed, healthy; `make test` 275 passed at `d468274` (the fix after it changes one usage key).
- One `POST /api/invoices` (invoice_04, recorded LLM answers so no API cost) returned 200, `rejected`, a `trace_id` and a `trace_url`. Read back through the observations API: trace `invoice-intake` with `intake`, `extract`, generation `extract.call_1` (model `deepseek-flash`, version `v1`, input 1118 tokens of which 768 cache hit, output 135, cost 0.000272 USD), `normalise`, `validate`, `persist`; tags `source:api`, `status:rejected`; metadata `invoice_id`, `git_sha`, `prompt_version`, `source`.
- With `LANGFUSE_HOST` on a closed port the same POST returned 200 with the same result; the SDK logged the failed span export. The response still carries a `trace_url`, which then points to a trace that was never stored; the health endpoint shows Langfuse unreachable in that case.
- The trace endpoint itself (`GET /api/public/traces/{id}`) is unavailable in the server's `events_only` mode; the observations endpoint works with `fields=core,basic,usage,...`.

## Phase 7 UI on the VM (2026-11-27)

- `f3ccba5` deployed; `make test` 302 passed. Tailwind 4.3.5 compiled in the image (16 KB `app.css`); HTMX 2.0.11 is the only script.
- Process, keyboard only (Tab to the sample list, arrow keys to invoice_04, Tab, Enter): one live DeepSeek call, result "Rejected" with the failed check "Line items plus tax equal the total" and its message (difference -100.00), cost 0.000247 USD, latency 931 ms, trace and record links. An empty submit shows "Invoice text is empty." beside the textarea.
- History: the status filter and "Show eval records" reload the table and push the query string; a row opens the stored record with a back link that keeps the filter.
- Evaluation: shows the live baseline `deepseek-flash-v1-88c710b` with 8 bars at 10/10, counters and the Langfuse run link.
- Console: clean in a fresh tab across the three pages, after two fixes found in the browser (select inheriting the form's HTMX settings; the select disabled during its own request, then abort errors from rapid arrow keys, now a 250 ms debounce).

## Phase 8 final eval (2026-11-27)

- `03d2fa5` deployed, healthy (database and Langfuse ok); `make test` 302 passed; `make eval-replay` 10/10.
- Final live run `deepseek-flash-v1-03d2fa5` (prompt `v1`, recorded in Langfuse): every field 10/10, document exact match 10/10, false accepts 0, false rejects 0, rejection cause 3/3, cost per document 0.000257 USD (total 0.002567, peak prices), latency p50 1026 ms, max 1265 ms, no schema failures, retries or extraction failures. Same as the Phase 5 baseline within a few milliseconds and a millionth of a dollar: the code since then added tracing, the UI and docs, not changes to extraction, normalisation or validation.
- Done-when checks: a fresh clone of `dev` passes `make check` (279 unit tests); `git grep` finds no VM address, key path or keys; `git ls-files` holds no `.env`, PDF, `CLAUDE.local.md` or `reports/`. `make up` and `make eval` from a clone with a filled `.env` are what each VM deploy runs (the VM checks out a clone and builds with its own `shared/.env`); local Docker was not used (D-012).
