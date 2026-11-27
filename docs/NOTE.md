# Note

## Agent errors log

One line per corrected mistake: what the agent did, why it was wrong, the fix.

- 2026-11-27: committed the PRD (Phase 1) without running `make check` because it was docs only; ruff 0.17 also formats Python code blocks inside Markdown, so `ruff format --check` failed on `docs/PRD.md`. Fix: `ruff format docs/PRD.md` (whitespace only); run `make lint` on docs commits too.
