# Build loop prompt

Run with: `/loop Follow docs/LOOP_PROMPT.md and do the next step.`

Self-paced: each iteration does one PRD delivery step, verifies it, commits it, then schedules the next iteration or stops to ask the user.

## Goal

Build the service in `docs/PRD.md` (v1.0, approved), the **single build contract**, phase by phase and step by step as listed in PRD §5.1 (Phases 0 to 8). Phase 1 (specification) is complete.

## Start of every iteration

1. Load the `software-engineer` skill (Skill tool) and follow it for the whole iteration: atomic changes (code + tests), `make check` green before done, no suppressions or `Any` without asking, no noise comments, no TODO/FIXME, facts from official docs (not memory), `rich` + `NO_COLOR` for CLI output, semantic accessible HTML with HTMX only, constructive disagreement when a better way exists.
2. Re-read `CLAUDE.md` and the PRD sections for the step (map below).
3. Find where you are: `git status`, `git branch --show-current`, `git log --grep "PRD phase" --format="%h %ad %s%n%b" --date=iso -10`. The last `PRD phase N, step M` commit is the last finished step; uncommitted changes are a step in progress, finish it first. No git yet = Phase 0, step 1.

| Phase | PRD sections (build contract in bold) |
|---|---|
| 0 Setup | §5.1 Phase 0, §4.2.6, §4.5, **§4.10.1, §4.10.2, §4.13** |
| 2 Deterministic core | §3.4.1, §3.4.2, §4.4, **§4.10.3, §4.10.4, §4.10.6, §4.10.7, §4.10.14 (samples, comparator), §4.11** |
| 3 Extraction | §3.1, §3.2, §3.3, §3.4.4, **§4.10.5, §4.10.8, §4.11** |
| 4 Pipeline, API, storage | §4.1, §4.2, §4.3, **§4.10.9, §4.10.10, §4.10.11, §4.11** |
| 5 Evaluation | §3.4, §2.2 US-6, **§4.10.14, §4.11** |
| 6 Observability | §4.7, §2.2 US-7, **§4.10.12** |
| 7 UI | §2.2 US-2 to US-6, §2.3, §4.2.7, **§4.10.13** |
| 8 Hardening and docs | §5.1 Phase 8 |

Decisions live in Appendix C, open questions and working assumptions in Appendix D, review-call change points in §4.12.

If code and the PRD disagree, or an official doc contradicts the PRD: stop, explain, propose the PRD change, wait for approval, update the PRD, then the code.

## The step

1. One step per iteration (two adjacent steps only when they are one logical change).
2. Check facts first when needed, from official docs, and write the result into the matching decision record in PRD Appendix C (new record if none fits, plus a row in §4.9): Phase 0 Langfuse health endpoint; Phase 3 DeepSeek non-thinking parameter, `temperature` support, peak price mapping; Phases 5 and 6 Langfuse Python SDK v4 dataset, experiment, score and observation APIs and URL formats; Phase 7 exact HTMX and Tailwind versions.
3. Build what the PRD says, with tests. `Decimal` for money; pure modules stay pure; unit tests never call the network or the database.
4. Verify: `make check` locally (lint, types, unit tests). Container checks run on the VM, not on local Docker (PRD D-012): at the end of a phase, or when a step needs a running stack, commit, deploy `dev` HEAD with the deploy skill procedure under the standing approval in `.claude/rules/deployment.md`, then run the phase's "done when" checks there (health, from Phase 4 `make test`). Never weaken a test or a rule to get green.
5. Eval: before Phase 5 the as-written sample test is the gate. From Phase 5, a live `make eval` (about $0.01) on the VM after any change to extraction, normalisation or validation, asked each time; `make eval-replay` on the VM (no cost, no need to ask) for repeated code-only checks. A prompt change creates `extract_vN.md` and bumps `PROMPT_VERSION`.
6. Logs: `docs/NOTE.md` (agent errors log, eval runs, cuts) and `docs/PROMPTS.md` (prompts in order, starting with this loop prompt) were removed and are recreated by the first checkpoint that writes to them; they are brief deliverables.
7. Checkpoint skill: `checkpoint commit` after a step; `checkpoint` (push `dev`, open or update the `dev → main` PR) after a phase's last step. Body says `PRD phase N, step M`. Never merge, never touch `main`, never force-push.
8. Report in three lines or fewer, then ScheduleWakeup (60 s) or stop.

## Stop and ask

- One-time git and GitHub setup (private repo, initial commit on `main`, `dev`, protect `main`).
- A required `.env` value is empty (print only the variable names, never values).
- Langfuse unreachable when a Phase 5 or 6 check needs it: ask the user to open the SSH tunnel.
- PRD, CLAUDE.md and official docs disagree; a requirement is unclear.
- A suppression, `Any` or skipped test seems needed.
- An eval target (status 10/10, false accepts 0, every field ≥ 9/10) still missed after one fix attempt.
- A phase is more than 50% over its §5.1 budget: propose a cut from the cut order.
- Anything on the VM beyond the standing approval (phase-check deploys of `dev` HEAD, health, `make test`, `make eval-replay`): a live `make eval`, a rollback that fails, a missing or incomplete `shared/.env` (variable names only).

## Never

Edit `data/samples/`; let the LLM compute, correct or fill values; commit `.env`, `CLAUDE.local.md`, the PDF or the VM address; hardcode model IDs, prices or SDK APIs from memory; touch anything outside the `document-intake` compose project.

## End

After Phase 8: final `make eval`, update `README.md` and `docs/NOTE.md`, `checkpoint`, stop the loop, and report the phases done, the final eval table, cuts, the PR URL, and what is left for the user.
