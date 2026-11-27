# Git workflow

Every finished piece of work is committed. Nothing reaches `main` except through a reviewed pull request from `dev`. These rules are a standing instruction from the user: committing and pushing to `dev` as described here does not need a separate request each time. Merging always does.

## Branches

| Branch | Role | Who writes to it |
|---|---|---|
| `main` | Reviewed, releasable history. Release deploys come from here (phase-check deploys of `dev` HEAD: see `deployment.md`). | Only merged pull requests from `dev`. Never a direct commit or push. |
| `dev` | Integration branch. All work is committed here. | The agent and the user. |

One-time setup (only if missing, and only with the user): initial commit on `main` (the repo has no commits yet, so the guard allows it), `git switch -c dev`, add the `origin` remote, push both branches. On GitHub, protect `main` (require a pull request) and use **merge commits** for `dev → main` pull requests, not squash, so `dev` can fast-forward after each merge.

## When to commit

Commit on `dev` after each of these, as soon as it is done:

- each step of a PRD delivery phase (`docs/PRD.md`, Risks & Roadmap);
- each bug fix (with the test that reproduces it);
- each enhancement or refactor;
- each docs or config change that stands on its own.

One logical change per commit: code and its tests together. Do not batch unrelated changes; do not leave finished work uncommitted at the end of a turn.

## When to push and open a pull request

Push `dev` and open (or update) the `dev → main` pull request:

- at the end of each PRD delivery phase;
- after each bug fix;
- after each enhancement.

If a `dev → main` pull request is already open, pushing updates it: refresh its description and add a comment listing what the new commits add. Never merge it: the user reviews and merges.

Use the `checkpoint` skill for this; it runs the steps in order.

## Before every commit

1. On `dev`. If on `main`, switch to `dev` first (create it from `main` if it does not exist).
2. Review `git status` and `git diff`. Stage explicit paths. Never stage `.env`, `CLAUDE.local.md`, secrets, `reports/`, the brief PDF, or unrelated changes.
3. `make check` passes when code changed. `make eval` when extraction, normalisation or validation changed, and record the numbers for the pull request.
4. `docs/PROMPTS.md` and the agent errors log in `docs/NOTE.md` are up to date for this change.

## Commit messages

Conventional Commits: `<type>(<scope>): <subject>`

- types: `feat`, `fix`, `refactor`, `test`, `docs`, `chore`, `build`, `ci`, `perf`
- scopes: `extraction`, `normalise`, `validation`, `storage`, `api`, `web`, `eval`, `observability`, `infra`, `deploy`, `prd`, `spec`, `docs`
- subject: imperative, lower case, no full stop, at most 72 characters
- body (when the why is not obvious): what changed and why; reference the PRD phase and step (e.g. `PRD phase 2, step 3`)
- no attribution or co-author trailers

## Pull request

- base `main`, head `dev`, title in Conventional Commits form summarising the phase, fix or enhancement
- body sections: **Summary** · **PRD phase / steps** · **Changes** · **How it was verified** (commands run and their result, eval numbers when relevant) · **Risks and follow-ups** · **Agent errors corrected**

## After the user merges

`git fetch origin && git switch dev && git merge --ff-only origin/main`, then continue on `dev`.

## Never

- commit on `main`, push to `main`, or push with `--force` / `--force-with-lease` / `+refspec` (a project hook blocks these: `.claude/hooks/guard-git.mjs`)
- merge a pull request (`gh pr merge` is blocked too) or rewrite history that was already pushed
- skip hooks with `--no-verify`
- commit secrets or local-only files
