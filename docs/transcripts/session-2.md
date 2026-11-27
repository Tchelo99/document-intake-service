# Session 2 (2026-11-26 21:51 UTC)

User prompts, the agent's replies and the tools it called. Tool outputs and the agent's internal reasoning are left out; the VM host, SSH command, key path and any keys are redacted.

## User (21:51)

> /prd Write a detailed PRD for this repo in docs/PRD.md using the prd skill's Strict PRD Schema. Detailed means a reviewer can understand every requirement, decision, phase and step without asking.
>
> ## Sources (read all before asking anything)
> - Cognivra_AIX_Practical_Test_AI_Native_Engineer_v0.1.pdf — the brief: hard requirements, deliverables, 3-hour timebox, review call with a live change.
> - CLAUDE.md — locked decisions: stack, architecture, principles, domain rules, evaluation, build order, UI. Treat these as decided; do not reopen them.
> - data/samples/README.txt — expected output format, validation rule, accuracy scoring.
> - data/samples/expected.json and data/samples/invoices/*.txt — the 10 samples and their traps (invoice_04 totals off by 100, invoice_07 date 31/02/2026, invoice_09 no invoice number, French number format, DA / SR / € / US$ symbols, negative discount line, one-line invoices).
>
> ## Questions: ask, do not assume
> - Before drafting, list every gap the sources do not answer and ask me about them in one batch, numbered, each with the options you see and your recommendation. Wait for my answers.
> - Starting points (add any others you find):
>   - who consumes the output (an accounts-payable clerk in the UI, a downstream system via the API, or both) and what happens to a rejected invoice;
>   - expected volume and latency per invoice;
>   - data-handling constraints for real supplier invoices sent to an external LLM (DeepSeek);
>   - the API response contract (fields, status codes, error shape);
>   - storage shape for line items (separate table vs JSONB);
>   - retention of raw invoice text.
> - If a new gap appears while drafting, stop and ask me before continuing. Use TBD only for things I explicitly say are unknown.
> - At the end, list any question still open and ask it again.
>
> ## How to fill the schema
>
> ### 1. Executive Summary
> Problem, solution, and 3-5 measurable success criteria matching the eval targets in CLAUDE.md section 7: status 10/10, false accepts 0, every field >= 9/10, cost per document reported.
>
> ### 2. User Experience & Functionality
> - Personas with their goals.
> - User stories, each with numbered acceptance criteria, covering: submitting an invoice via the API; submitting via the UI (paste or pick a sample); seeing extracted fields beside the original text; seeing why an invoice was rejected (per-rule checklist); browsing and filtering history; running the eval and reading the report; following a document's trace in Langfuse; starting the whole service with one command.
> - User flows for the Process, History and Evaluation pages.
> - Non-goals: the out-of-scope list in CLAUDE.md section 6, each with a one-line reason.
>
> ### 3. AI System Requirements
> - The LLM's job (transcribe values as written, convert number formats only, never compute, correct or fill gaps) vs the code's job (parse dates, map currencies, quantise, validate, decide acceptance), and why the line is drawn there.
> - Extraction contract: the raw fields the LLM returns (including date_raw and currency_raw), JSON mode, schema validation, the single repair retry, the failure path.
> - Prompt versioning and how a prompt change is evaluated.
> - Evaluation strategy in full: scored fields, comparison rules, document exact-match, false accept vs false reject and why a false accept costs more, rejection-cause match, cost per document (cache hit / miss / output tokens × configured prices), latency, retry rate, Langfuse dataset runs and per-field scores, and how two runs are compared (model A vs B, prompt v1 vs v2). Say that 10 samples are not statistically meaningful and every miss is reviewed one by one.
>
> ### 4. Technical Specifications
> - Architecture and data flow (CLAUDE.md section 4), module by module.
> - API endpoints with request and response examples for an accepted, a rejected and a failed invoice.
> - Data model: tables and key columns (invoices, line items, eval runs), what is stored and why.
> - Normalisation and validation rules, each listed explicitly.
> - I

<details><summary>Tools</summary>

- `mcp__ccd_turn__update_plan`
- `Bash` List repo and read sample README and expected results
- `Bash` List docs/app dirs, locate brief PDF, print invoices
- `Bash` Read config files and search for brief PDF
- `Read` C:\Users\user\Downloads\Cognivra_AIX_Practical_Test_AI_Native_Engineer_v0.1.pdf
- `mcp__ccd_turn__update_plan`
- `mcp__ccd_turn__wrap_up`

</details>

**Agent:**

I've read all the sources. Before drafting, here are 22 questions the sources don't answer, plus some things I found in the repo.

**Repo state (findings, not questions)**
- The brief PDF is in `Downloads/`, not in the repo, and `.gitignore` already excludes `*.pdf`.
- Phase 0 is partly done: compose, Dockerfile, Makefile, pyproject and `.env.example` exist. Still missing: `app/main.py`, `db/init.sql` and git (the folder isn't a git repo yet). `docs/` is empty.
- `pyproject.toml` asks for `langfuse>=3`, but CLAUDE.md locks the v4 SDK. The Makefile also has no `eval` target. I'll list both in the PRD's Phase 0 steps and won't touch the files.

## A. Users and scope
1. **Who uses the output, and what happens to a rejected invoice?**
   - Options: (a) an accounts-payable clerk using the UI; (b) a downstream system calling the API; (c) both.
   - Rec: **(c)**. The API is the contract for downstream systems; the UI is for the clerk and the demo. A rejected invoice is stored and shown in History, and nothing else happens (human review is a non-goal). Fixing one means submitting it again, which creates a new record.
2. **Volume and latency targets?**
   - Options: demo scale only, or a stated target.
   - Rec: synchronous, one invoice per request, designed for 1,000 invoices/day or less. Latency p50 ≤ 10 s and p95 ≤ 25 s end to end, with a 30 s timeout on each LLM call. No throughput target beyond that.
3. **Input limits?**
   - Rec: empty or whitespace-only text → 422. Text over 20,000 characters → 422. UTF-8 only.
4. **Is resubmission or a duplicate an error?**
   - Options: dedupe by text hash, or store every submission.
   - Rec: **store every submission** (each one is an audit event) and save `text_sha256` so duplicates can be checked later. A duplicate supplier + invoice number is not checked, because supplier matching is a non-goal.

## B. Data handling
5. **Can real supplier invoices be sent to DeepSeek?**
   - Options: (a) invented samples only, real data out of scope and the risk documented; (b) redact personal data before the LLM call; (c) make the provider swappable.
   - Rec: **(a) + (c)**. The PRD states that real supplier data must not go to DeepSeek until Cognivra approves the data processing. The provider can be swapped through `LLM_BASE_URL` (any OpenAI-compatible endpoint).
6. **How long is raw invoice text kept?**
   - Options: indefinitely, purge after N days, or don't store it.
   - Rec: **store it with no automatic deletion in the MVP**. Principle 4 (auditability) needs it. The production retention period goes to QUESTIONS.md as Cognivra's call. Langfuse traces also hold the text, and that instance is self-hosted.
7. **Is committing the sample invoices to the repo OK?** The brief is marked confidential, and the eval needs the samples.
   - Rec: **commit `data/samples/`** (the data is invented and the eval needs it) and never commit the PDF.
8. **Is the repo private or public?**
   - Rec: **private GitHub repo**, with access given to the Cognivra reviewers.

## C. API contract
9. **What is the request shape?**
   - Options: JSON `{"text": "..."}`, `text/plain` body, or both.
   - Rec: **JSON only**: `{"text": str, "source_name": str | null}`.
10. **What are the response shape and status codes?** HTTP 200 for rejected invoices is locked.
    - Rec: HTTP 200 for both accepted and rejected (201 would be more RESTful, but one success code is simpler for clients). The body is `{id, status, rejection_reasons[], warnings[], invoice{...}, meta{model, prompt_version, tokens, cost_usd, latency_ms, trace_id}}`.
    - Errors share one shape, `{"error": {"code", "message", "details", "invoice_id"}}`, used for 422 (replacing FastAPI's default `detail` list), 502 `extraction_failed` and 500.
    - Read routes: `GET /api/invoices?status=` and `GET /api/invoices/{id}`.
11. **Should rejection reasons carry machine-readable codes?**
    - Rec: **yes**, as `{code, field, message}`. Codes: `totals_mismatch`, `invoice_date_invalid`, `missing_field` (with `field` set). The eval's cause-match then compares codes, not wording.

## D. Storage
12. **Line items: separate table or JSONB?**
    - Rec: **separate `line_items` table** (typed `NUMERIC`, `position` column, foreign key to `invoices`), about 10 extra minutes. The raw LLM output is still stored as JSONB on `invoices`.
13. **Where are eval runs stored?** The Evaluation page needs the latest run.
    - Rec: **`eval_runs`** (model, prompt version, git sha, per-field accuracy, cost, latency, Langfuse run link) and **`eval_results`** (one row per invoice with expected vs actual). Invoices processed by the eval also go into `invoices`, tagged `source='eval'` with an `eval_run_id`. History hides them by default and has a filter to show them.

## E. Validation edge cases
14. **Invalid date vs missing date: one reason or two?** For invoice_07, the written date fails to parse, so the date becomes `null`. That makes it both invalid and missing.
    - Rec: a date that is written but can't be parsed gives `invoice_date_invalid` only. A date that isn't written at all gives `missing_field: invoice_date`. The validator reports every failing rule, not just the first.
15. **What if no tax amount is stated?**
    - Options: (a) keep `null` and treat it as 0 in the sum rule, with a warning; (b) reject.
    - Rec: **(a)**. It isn't a required field. The LLM never fills it in, and the code still decides.
16. **What if quantising money changes a value?** For example, a unit price of 0.085.
    - Rec: quantise to 2 places with `ROUND_HALF_UP`, as locked, and add a warning `precision_lost` with the value as written. Quantity is not money: keep it as a Decimal exactly as written (`NUMERIC(18,4)`).
17. **What about an invoice with no line items?**
    - Rec: **no extra rule**. Sum 0 + tax ≠ total already rejects it with `totals_mismatch`, so we stay with the brief's three rules.
18. **Stated subtotal (most invoices print one)?**
    - Rec: **don't extract it in the MVP** (the brief doesn't ask for it). It's a v1.1 cross-check warning.

## F. Eval and delivery
19. **What counts as a rejection-cause match?**
    - Rec: map each `expected.json` reason to a code with a fixed table in the eval. It matches when the set of actual codes equals the expected set. An extraction failure (502) counts as a miss on every field and is counted separately.
20. **Should the eval have a replay mode?**
    - Rec: **yes**. `make eval` calls the API live by default; `make eval-replay` uses the recorded responses in `tests/fixtures/llm_responses/` (no cost, deterministic), as a fallback for the review call if DeepSeek is down.
21. **Which model and which comparisons?**
    - Rec: baseline `deepseek-chat` (non-thinking, JSON mode, temperature 0). I'll confirm the current model ID in the DeepSeek docs during Phase 3. Deliver one baseline run, plus one comparison run (another model or prompt v2) if time allows.
22. **The Langfuse link in the UI needs a URL the browser can reach.** `host.docker.internal:3001` only works from inside the container.
    - Rec: add a new env var `LANGFUSE_UI_URL` (default `http://localhost:3001`, reached through the tunnel). It isn't in CLAUDE.md §11, so I need your OK.
23. **Time budget and deployment.**
    - Does the 180 minutes include the setup already done?
    - Does the PRD include deploying to the VM?
    - Is the agent session history shared as `PROMPTS.md` only, or also as exported transcripts?
    - Rec:
      - 180 min total, counted from the start, with about 20 min already spent on Phase 0.
      - VM deploy as an optional last step of Phase 8.
      - Share `PROMPTS.md` plus exported transcripts **with the VM host, IP and SSH details removed**, since CLAUDE.local.md content appears in the sessions.

Answer by number and anything you don't mention takes my recommendation. Or say "use all recommendations".

## User (22:12)

> for the part of data handling,note this is just a task to evaluate my technical abilities and how i would approach such problem with ai solution,so it's ok to use deepseek api this time,but in real use case, we would go with selg hosted llm, also the repo is private and it's ok to commit the samples, for where are eval runs stored,they suggested to store it potsgres,although i used to store evals in langfuse,we will go with both since langfuse is more designed for eval pipelines where it can ,the input,the expected output,the score for different metrics ,latency scores, we will langfuse our primary choice without neglecting postgres, we need to set a strategy make sure we are matching the expected output, for deepseek model we will go with DeepSeek-V4.1-Flash-1017, for langfuse i will make to put all of the needed env vars, for the deployment it's stated in deploy skill ,for the rest of options i reviewed them all and i approve them

<details><summary>Tools</summary>

- `mcp__ccd_turn__update_plan`
- `Bash` Read deploy skill
- `Agent` DeepSeek model and pricing docs
- `Agent` Langfuse v4 datasets/experiments docs
- `AskUserQuestion` DeepSeek docs: 'DeepSeek-V4.1-Flash-1017' is the model VERSION; the API `model` parameter is `deepseek-flash` (served by V4.1-Flash-1017). Set LLM_MODEL=deepseek-flash and store the model string the A
- `mcp__ccd_turn__update_plan`
- `Write` U:\document-intake-service\docs\PRD.md
- `mcp__ccd_turn__update_plan`
- `Write` U:\document-intake-service\docs\QUESTIONS.md
- `Bash` Check docs for secrets, TBDs, vague words
- `Edit` U:\document-intake-service\docs\PRD.md
- `mcp__ccd_turn__update_plan`
- `mcp__ccd_turn__wrap_up`

</details>

**Agent:**

I've written [docs/PRD.md](docs/PRD.md) and [docs/QUESTIONS.md](docs/QUESTIONS.md). No other files changed and nothing is committed.

**What the PRD contains**
- **Section 1:** five success criteria. Four are the CLAUDE.md eval targets; I added one-command start and eval as SC-5.
- **Section 2:** four personas and ten user stories with numbered acceptance criteria. US-10 covers the live change in the review call: it lists exactly which files each kind of change touches. Also user flows for the three pages and a non-goals table with reasons.
- **Section 3:** what the LLM does and what the code does, the extraction contract with the repair retry and failure path, and the rule for accepting a prompt or model change.
- **Section 3.4.1** answers your "make sure we match the expected output":
  - `expected.json` on disk is the only ground truth; the Langfuse dataset is copied from it on every run.
  - One comparison module produces the printed report, the Postgres rows and the Langfuse scores, so they can't disagree.
  - Phase 2 proves the code side with hand-written "as written" extractions of the 10 invoices before any LLM call.
  - Each live miss is labelled as an extraction miss or a code miss.
- **Section 4:** API with example responses for accepted (invoice_01), rejected (invoice_04) and failed (502); four tables; every normalisation and validation rule listed (N-1 to N-10, V-1 to V-3, W-1 to W-3); integrations; security; tracing.
- **Section 5:** phases 0–8 adding up to 180 minutes, each with steps, output, "done when" checks and dependencies; the cut order; MVP → v1.1 → v2.0; and 13 risks.

**What the docs check changed**
- The API model name is `deepseek-flash`. "DeepSeek-V4.1-Flash-1017" is the version that name serves.
- That model runs in thinking mode by default, so we turn it off explicitly.
- DeepSeek has peak and off-peak prices; we use peak, so reported cost is an upper bound. Estimate: about $0.001 per invoice.
- Langfuse SDK v5 needs server 4.59.0 or later. The VM runs 4.56.0, so we use SDK v4, as you approved.

**Things I didn't change** (you said no other files):
- `pyproject.toml` still says `langfuse>=3`.
- The Makefile has no `eval` target.
- `db/init.sql` isn't mounted in compose.

All three are steps in Phase 0.

**Please check these sections:**
1. **§3.3, the rule for accepting a change.** No new false accepts, no field loses a point, and every changed invoice is explained. Is that too strict for a 10-sample set?
2. **§4.2, the API contract.** Money is returned as strings (`"1842.30"`), and every error uses one shape. This is what a downstream team would code against.
3. **§4.4, the rules table.** V-1 treats a line item with no amount as a missing required field. That's a rule I added; the brief doesn't state it.
4. **§5.1, time per phase.** UI gets 15 min and Phase 0 gets 25, of which about 20 are already spent. Is that realistic for you?
5. **§3.4.5, Langfuse scores.** Each field is scored true/false, and cost and latency are numbers. Is this the setup you want for comparing runs?

Appendix B lists 8 decisions I made while drafting that your answers didn't cover:
1. Money returned as strings.
2. A line item with no amount rejects the invoice.
3. French month names are parsed.
4. Six new env vars: `LANGFUSE_UI_URL`, `LANGFUSE_PROJECT_ID`, `LLM_TIMEOUT_SECONDS`, `LLM_MAX_TOKENS`, `MAX_INVOICE_CHARS`, `GIT_SHA`.
5. The time split per phase.
6. The rule for accepting a change.
7. Health endpoint: 503 when the database is down, still 200 when only Langfuse is down.
8. The UI route names.

Confirm all 8, or tell me which to change?

## User (22:23)

> Confirm all 8

<details><summary>Tools</summary>

- `mcp__ccd_turn__update_plan`
- `Edit` U:\document-intake-service\docs\PRD.md
- `Edit` U:\document-intake-service\docs\PRD.md
- `Edit` U:\document-intake-service\docs\PRD.md
- `mcp__ccd_turn__wrap_up`

</details>

**Agent:**

I've marked all 8 drafting decisions confirmed in Appendix B of [docs/PRD.md](docs/PRD.md) and moved the status line to v0.2.

Your review of five sections is still open:
1. **§3.3, the rule for accepting a prompt or model change:** no new false accepts, no field loses a point, status stays 10/10, and every changed invoice is explained. Is that too strict for 10 samples?
2. **§4.2, the API contract:** the response fields, money returned as strings, and one error shape for 422, 404, 502 and 500.
3. **§4.4, the rules table:** normalisation N-1 to N-10, validation V-1 to V-3, warnings W-1 to W-3.
4. **§5.1, time per phase:** UI 15 min; Phase 0 gets 25, of which about 20 are already spent.
5. **§3.4.5, Langfuse scores:** each field scored true/false; cost and latency as numbers; run-level accuracy per field.

Once you approve, the next step is Phase 1: `docs/SPEC.md`, `docs/DECISIONS.md` (D-001 to D-010), and the first versions of `docs/NOTE.md` and `docs/PROMPTS.md`.

Approve all five sections as written, or comment on some?

## User (22:29)

> Approve all five

<details><summary>Tools</summary>

- `Edit` U:\document-intake-service\docs\PRD.md
- `mcp__ccd_turn__wrap_up`

</details>

**Agent:**

The PRD is approved: [docs/PRD.md](docs/PRD.md) is now v1.0. [docs/QUESTIONS.md](docs/QUESTIONS.md) has 21 questions, each with the assumption we work under, ready to send to Cognivra. No other files changed and nothing is committed.

The rest of Phase 1 is still to do:
- `docs/SPEC.md`: the build contract (module function signatures, data models, reason and error codes, table definitions, prompt rules, and which files each kind of review-call change touches).
- `docs/DECISIONS.md`: short records D-001 to D-010.
- First versions of `docs/NOTE.md` (with the agent errors log) and `docs/PROMPTS.md`.

The CLAUDE.md line about the Langfuse SDK and the Phase 0 fixes in `pyproject.toml`, the Makefile and compose are also still pending.

Start the rest of Phase 1 with SPEC.md and DECISIONS.md now, or not now?

## User (22:48)

> Yes, write SPEC

<details><summary>Tools</summary>

- `mcp__ccd_turn__update_plan`
- `Skill` software-engineer
- `Bash` Read software-engineer skill references
- `Bash` Check docker ignore list and Python version
- `mcp__ccd_turn__update_plan`
- `Write` U:\document-intake-service\docs\SPEC.md
- `mcp__ccd_turn__update_plan`
- `Write` U:\document-intake-service\docs\DECISIONS.md

</details>

**Agent:**

SPEC and DECISIONS are written. Next: PROMPTS.md and a NOTE.md skeleton, then a cross-check against the PRD.

<details><summary>Tools</summary>

- `Write` U:\document-intake-service\docs\PROMPTS.md
- `Write` U:\document-intake-service\docs\NOTE.md
- `mcp__ccd_turn__update_plan`
- `Edit` U:\document-intake-service\docs\PRD.md
- `Bash` Scan docs for secrets and leftover markers
- `mcp__ccd_turn__wrap_up`

</details>

**Agent:**

The SPEC and the other Phase 1 docs are written; SPEC needs your approval before Phase 1 can close. No code changed and nothing is committed.

**[docs/SPEC.md](docs/SPEC.md)**, the build contract:
- Package layout: every file under `app/` and `tests/`.
- Settings: every env var with its type and default.
- Domain models and the API request/response models, written as Python signatures.
- Exact rejection and warning messages and error codes.
- The full `db/init.sql` table definitions.
- Prompt v1: what it must contain, in order, and the repair message.
- Date patterns, including French month names and day-first numeric dates.
- The comparator and how each miss is labelled "extraction" or "code".
- Langfuse score names and the trap labels for each sample.
- The report layout and a test plan for each phase.
- **§16, change points:** which files each kind of review-call change touches, in order.
- **§17, Phase 0 fixes** to files that already exist: pin `langfuse>=4,<5`, add the `eval` and `eval-replay` Makefile targets, mount `db/init.sql`, and add the new env vars.

**[docs/DECISIONS.md](docs/DECISIONS.md):** D-001 to D-010, each with context, decision and consequences.

**[docs/PROMPTS.md](docs/PROMPTS.md):** every prompt from this session, verbatim, plus your multiple-choice answers.

**[docs/NOTE.md](docs/NOTE.md):** empty tables for the agent errors log, the eval runs and any cuts. No agent errors so far.

**Two small additions beyond the approved PRD:**
- Health now returns `"langfuse": "disabled"` when Langfuse isn't configured, and `"status": "unavailable"` with a 503 when the database is down. I updated PRD §4.2.6 to match.
- Fetching a failed record with `GET /api/invoices/{id}` returns 200 with an `error` object. Only the POST that failed returns 502.

**Needs your decision:**
- CLAUDE.md §3 still says to use "the SDK release that matches server v4". It should name SDK v4 (D-006). I haven't edited CLAUDE.md; that needs your OK.
- The new `checkpoint` skill commits to a `dev` branch, but this folder isn't a git repo yet. That gets set up in Phase 0. I'll commit only when you ask.

**Still to check in the official docs:**
- Phase 0: the Langfuse health endpoint path.
- Phase 3: the DeepSeek parameter that turns thinking off, and whether `temperature` is honoured.
- Phase 7: the exact HTMX and Tailwind versions.

Approve SPEC.md as written, or send comments first?

## User (23:01)

> Approve SPEC

<details><summary>Tools</summary>

- `Edit` U:\document-intake-service\docs\SPEC.md
- `Edit` U:\document-intake-service\docs\PROMPTS.md
- `mcp__ccd_turn__wrap_up`

</details>

**Agent:**

SPEC is approved, so Phase 1 is complete. [docs/SPEC.md](docs/SPEC.md) is v1.0, approved 2026-11-27, and I added your approval to [docs/PROMPTS.md](docs/PROMPTS.md).

Phase 0 is still open. What's left:
- `git init` and the private GitHub remote.
- Pin `langfuse>=4,<5` in `pyproject.toml`, then `uv lock`.
- Add `eval` and `eval-replay` targets to the Makefile.
- Mount `db/init.sql` in compose and add the new env vars to compose and `.env.example`.
- `app/config.py` and `app/main.py` with `/health`, after checking the Langfuse health endpoint path in its docs.
- Then the checks: `make check`, `make up`, a 200 from `curl /health`, and `git check-ignore`.

The CLAUDE.md §3 change still waits on your OK: it would name SDK v4 instead of "the release that matches server v4".

Start Phase 0 now with the CLAUDE.md edit, or Phase 0 without touching CLAUDE.md?

## User (23:02)

> give me the loop prompt to tackle the prd with the needed specs,all the phases,the needed context

<details><summary>Tools</summary>

- `Bash` Check local tools and find checkpoint skill
- `Bash` Read git workflow rules
- `Write` U:\document-intake-service\docs\LOOP_PROMPT.md
- `mcp__ccd_turn__wrap_up`

</details>

**Agent:**

I've put the loop prompt in [docs/LOOP_PROMPT.md](docs/LOOP_PROMPT.md). Start it with:

```text
/loop Follow docs/LOOP_PROMPT.md and do the next step.
```

Each iteration does one PRD step:
1. Work out where it is from `git log` (the last `PRD phase N, step M` commit) and `git status`.
2. Pick the next step in the PRD's phase order and re-read the matching SPEC sections (the file has a phase-to-SPEC map).
3. Check the official docs before coding when the step needs it: Langfuse health path in Phase 0, DeepSeek thinking/temperature/prices in 3, Langfuse SDK v4 in 5 and 6, HTMX/Tailwind versions in 7. The result goes in DECISIONS.md.
4. Write the code and its tests together, then run `make check`; from Phase 4 also `make up` and `make test`, and at the end of a phase its "done when" checks.
5. Update the logs (NOTE agent errors, PROMPTS, eval table), then `checkpoint commit` after a step, or the full `checkpoint` (push `dev`, open the PR) at the end of a phase.
6. Report in up to 3 lines, then schedule the next iteration in 60 s or stop.

**It stops and asks you when:**
- it reaches the one-time git and GitHub setup;
- a required `.env` variable is empty (it prints only the variable names, never the values);
- Langfuse is unreachable and a check needs it (it asks you to open the SSH tunnel);
- the SPEC, PRD or official docs disagree;
- a `type: ignore`, `noqa`, `Any` or skipped test seems needed;
- an eval target is still missed after one fix attempt;
- a phase runs more than 50% over its time budget (it proposes a cut);
- an edit to CLAUDE.md or anything on the VM comes up;
- a requirement is unclear.

**Eval policy:** before Phase 5, the hand-written "as written" test is the gate. From Phase 5 on, `make eval` runs live after any change to extraction, normalisation or validation, as the checkpoint rules require (about $0.01 per run, local only).

**What to expect on the first run:**
- The first iteration stops at the git and GitHub setup: it asks before creating the private repo, the first commit on `main`, the `dev` branch and the protection on `main`.
- The Phase 1 docs and this file are not committed yet. They go into that first commit on `main`.
- The CLAUDE.md §3 change to name SDK v4 is listed as needing your approval, so the loop will ask about it.

## User (23:05)

> in fact get rid of spec.md and another unecessary doc,keep only the prd,and update the loop prompt and make use the software engineer skill

<details><summary>Tools</summary>

- `AskUserQuestion` SPEC.md will be deleted. Which other docs in docs/ should go too? NOTE.md and PROMPTS.md are brief deliverables (half-page note, prompts used), and the checkpoint skill and git-workflow rules write to
- `mcp__ccd_turn__update_plan`
- `Bash` Delete four docs and find references to them
- `Write` U:\document-intake-service\docs\LOOP_PROMPT.md

</details>

**Agent:**

Your usage limit was reached, so I stopped partway through. Only some of the changes are done.

**Done**
- Deleted `SPEC.md`, `DECISIONS.md`, `QUESTIONS.md`, `NOTE.md` and `PROMPTS.md` from `docs/`. Only `PRD.md` and `LOOP_PROMPT.md` are left.
- Rewrote [docs/LOOP_PROMPT.md](docs/LOOP_PROMPT.md):
  - Each iteration starts by loading the `software-engineer` skill and follows it throughout.
  - The PRD is the only build contract, with a map from each phase to its PRD sections.
  - Facts checked in the official docs get written into PRD §4.9.
  - `NOTE.md` and `PROMPTS.md` come back automatically the first time the checkpoint skill writes to them, because the brief requires both.

**Not done**
1. **PRD.md still points to the deleted files** in about 25 places: the header, US-10.3, §3.2, §3.3, W-1, §4.8, §4.9, the Phase 1 steps, outputs and "done when", Phase 2 dependencies, Phase 3 step 1, and Appendix A. Phase 1 needs to say "PRD only", and §4.9 needs to become the decision record. A short appendix of the open questions for Cognivra should replace `QUESTIONS.md`.
2. **CLAUDE.md** (you approved this edit): §2 and §12 should point to `docs/PRD.md` instead of SPEC, QUESTIONS and DECISIONS. §6 has two references to fix, the §10 layout needs updating, and §3 should name Langfuse SDK v4 (`langfuse>=4,<5`).
3. **A final search** for stale references, so nothing still mentions the deleted files.

Don't start the loop until items 1 and 2 are done, because it would read broken references in the PRD. When you're back, send "finish the doc cleanup" and I'll do items 1 to 3.

## User (00:13)

> the prd should contain everyhting,don't iclude only the specs

<details><summary>Tools</summary>

- `mcp__ccd_turn__update_plan`
- `Grep` SPEC|DECISIONS|QUESTIONS|NOTE\.md|PROMPTS\.md|### 4\.9|^---$|^## 5\.
- `Edit` U:\document-intake-service\docs\PRD.md
- `Edit` U:\document-intake-service\docs\PRD.md
- `mcp__ccd_turn__update_plan`
- `Edit` U:\document-intake-service\docs\PRD.md
- `Grep` ^How to read this document
- `Edit` U:\document-intake-service\docs\PRD.md
- `Edit` U:\document-intake-service\docs\PRD.md
- `Edit` U:\document-intake-service\docs\PRD.md
- `Edit` U:\document-intake-service\docs\PRD.md
- `Edit` U:\document-intake-service\docs\PRD.md
- `Edit` U:\document-intake-service\docs\PRD.md
- `Edit` U:\document-intake-service\docs\PRD.md
- `Edit` U:\document-intake-service\docs\PRD.md
- `Edit` U:\document-intake-service\docs\PRD.md
- `Edit` U:\document-intake-service\docs\PRD.md
- `Edit` U:\document-intake-service\docs\PRD.md
- `Edit` U:\document-intake-service\docs\PRD.md
- `Edit` U:\document-intake-service\docs\PRD.md
- `Edit` U:\document-intake-service\docs\PRD.md
- `Edit` U:\document-intake-service\docs\PRD.md

</details>

**Agent:**

The PRD now holds the build contract, the decision records and the open questions. Next: update CLAUDE.md.

<details><summary>Tools</summary>

- `mcp__ccd_turn__update_plan`
- `Grep` SPEC|DECISIONS|QUESTIONS|spec written|Langfuse Python SDK release|docs/
- `Read` U:\document-intake-service\CLAUDE.md
- `Read` U:\document-intake-service\CLAUDE.md
- `Edit` U:\document-intake-service\CLAUDE.md
- `Edit` U:\document-intake-service\CLAUDE.md
- `Edit` U:\document-intake-service\CLAUDE.md
- `Edit` U:\document-intake-service\CLAUDE.md
- `Edit` U:\document-intake-service\CLAUDE.md
- `Edit` U:\document-intake-service\CLAUDE.md
- `Edit` U:\document-intake-service\CLAUDE.md
- `mcp__ccd_turn__update_plan`
- `Edit` U:\document-intake-service\docs\LOOP_PROMPT.md
- `Edit` U:\document-intake-service\docs\LOOP_PROMPT.md
- `Bash` Search all markdown for stale doc references and secrets
- `mcp__ccd_turn__wrap_up`

</details>

**Agent:**

[docs/PRD.md](docs/PRD.md) now holds everything, not only the specs. It's the only project document, plus [docs/LOOP_PROMPT.md](docs/LOOP_PROMPT.md) for the build loop. Nothing is committed.

**What moved into the PRD**
- **§4.10 Build contract:**
  - the codebase conventions and package layout;
  - settings and env vars, and the domain models;
  - intake and extraction (DeepSeek client, replay client, prompt contents, repair retry);
  - normalisation (date patterns, currency map, rounding) and validation (exact messages);
  - cost, the pipeline steps and the full `db/init.sql`;
  - API schemas and errors, tracer and logging, UI routes and templates;
  - eval (CLI, comparator, runner, trap labels, Langfuse scores, report).
- **§4.11 Test plan**, the tests to write in each phase.
- **§4.12 Change points**, which files to touch for each kind of review-call change.
- **§4.13 Fixes to existing files** in Phase 0: the langfuse pin, the Makefile eval targets, the compose mount and env vars, and `.env.example`.
- **Appendix C:** the full decision records D-001 to D-010. Facts confirmed in the docs during the build get added here.
- **Appendix D:** the 21 questions for Cognivra (Q1–Q21), each with its working assumption.
- Every reference to the deleted files now points to a PRD section. Phase 1 now produces the PRD and the loop prompt only.

**[CLAUDE.md](CLAUDE.md)**
- It now names the PRD as the single build contract (§2 `prd` and `software-engineer`).
- §3 names Langfuse SDK v4 (`langfuse>=4,<5`).
- §6 points to Q1 and D-002 in the PRD instead of the deleted files.
- The §10 layout lists only `PRD.md`, `LOOP_PROMPT.md`, `NOTE.md` and `PROMPTS.md`.

**[docs/LOOP_PROMPT.md](docs/LOOP_PROMPT.md)**
- Each iteration loads the `software-engineer` skill first.
- Its map now points each phase to the build-contract sections it needs.
- Facts it confirms in the docs go into Appendix C.

`NOTE.md` and `PROMPTS.md` are still deleted. The brief requires both, so the first checkpoint that writes to them will recreate them. That means the prompts from this session are only in the session transcript.

A search finds no remaining references to SPEC, DECISIONS or QUESTIONS, and no VM details in the docs. You can start the loop with:

```text
/loop Follow docs/LOOP_PROMPT.md and do the next step.
```
