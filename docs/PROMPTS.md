# Prompts given to the coding agent

In order. Long prompts that live in the repo are referenced by path instead of copied.

## 1. Build loop (2026-11-27)

```
/loop Follow docs/LOOP_PROMPT.md and do the next step.
```

Self-paced loop over the PRD delivery phases. The full loop prompt is `docs/LOOP_PROMPT.md`.

## 2. Runtime is the VM (2026-11-27)

At the Phase 0 container check the agent waited for local Docker Desktop. The user:

```
but,we are running our application on vm,not localy !
```

Asked how the loop should run container checks, the user chose a standing approval for phase-check deploys of `dev` HEAD to the VM (PRD D-012, `.claude/rules/deployment.md`).
