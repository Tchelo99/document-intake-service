---
name: checkpoint
description: Commit finished work on the dev branch, push dev, and open or update the dev → main pull request. Use after each step of a PRD delivery phase (commit only), and at the end of each phase, after each bug fix and after each enhancement (commit, push and pull request). Never merges.
---

# Checkpoint

Follow `.claude/rules/git-workflow.md`. Arguments:

- none: commit, push `dev`, open or update the pull request (end of a phase, a bug fix, an enhancement);
- `commit`: commit only (a step inside a phase).

## 1. Preconditions

1. This is a git repository with at least one commit. If not, stop and ask the user to do the one-time setup in the rules.
2. Current branch is `dev`. If it is `main`: `git switch dev` (or `git switch -c dev` if it does not exist). If it is any other branch: stop and ask.
3. For a push: remote `origin` exists and `gh auth status` succeeds. If not, commit only and tell the user what is missing.

## 2. Review the change

1. `git status` and `git diff` (plus `git diff --staged`).
2. Confirm every changed file belongs to this unit of work. Leave unrelated changes out and mention them.
3. Confirm nothing ignored or secret is included: `.env`, `CLAUDE.local.md`, keys, `reports/`, `*.pdf`.

## 3. Verify

- Code changed: `make check` must pass. If it fails, stop, fix the cause (never weaken a test or a rule), and start again.
- Extraction, normalisation or validation changed: `make eval`; keep the per-field accuracy, false accepts and cost per document for the pull request.
- Docs only: no checks needed.

## 4. Logs

Append this unit's prompts to `docs/PROMPTS.md` and any agent mistake that was corrected to the agent errors log in `docs/NOTE.md`. Stage them with the change.

## 5. Commit

Stage explicit paths (`git add <paths>`), then commit with a Conventional Commits message (see the rules): `<type>(<scope>): <subject>`, a body with the why and the PRD phase/step when relevant, no attribution trailers. Several logical changes → several commits.

If the argument was `commit`, stop here and report the commit sha and subject.

## 6. Push

`git push -u origin dev`

## 7. Pull request (dev → main)

1. `gh pr list --base main --head dev --state open --json number,url`
2. None open: `gh pr create --base main --head dev --title "<conventional title>" --body-file <file>` with the sections from the rules: Summary · PRD phase / steps · Changes · How it was verified · Risks and follow-ups · Agent errors corrected. Write the body file in the scratchpad, not in the repo.
3. One open: `gh pr edit <number> --body-file <file>` with the updated description, then `gh pr comment <number> --body "<what the new commits add>"`.
4. Never run `gh pr merge`.

## 8. Report

Commit sha(s) and subjects, checks run and their result, eval numbers if run, and the pull request URL. Remind the user that merging is theirs, and that after merging, `dev` is fast-forwarded to `main`.
