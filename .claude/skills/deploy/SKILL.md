---
name: deploy
description: Deploy a pushed commit of document-intake-service to the shared VM with Docker Compose, from the git clone on the VM, verify it, and roll back if it fails. Run only when the user asks for a deploy or a rollback.
disable-model-invocation: true
---

# Deploy to the VM

Follow `.claude/rules/deployment.md` at every step. Connection details come from `CLAUDE.local.md`; if it is missing, stop and ask. In the commands below, `$SSH` means the SSH command from that file, `$APP` means `/opt/document-intake-service` and `$REPO` means `$APP/repo` (a git clone that fetches with the read-only deploy key `$APP/shared/deploy_key`).

Arguments: none for a normal deploy; `rollback` to go back to the previous release; `status` to only report what is live.

## 1. Preflight (local)

1. `git status --porcelain` is empty. If not, stop: only committed work is deployed.
2. `make check` passes. If not, stop and report.
3. Note `SHA=$(git rev-parse --short HEAD)` and the commit subject.
4. The commit is on GitHub: `git fetch origin && git branch -r --contains $SHA` lists `origin/dev` or `origin/main`. If not, push `dev` first (`git-workflow.md`); never push `main`.
5. `$SSH 'test -s $APP/shared/.env'` succeeds. If not, stop and ask the user to fill it (list the variables from `.env.example`; never copy the local `.env`).
6. Tell the user what will be deployed (sha, subject) and get a yes. Exception: a phase-check deploy of `dev` HEAD by the build loop has standing approval (`deployment.md`); report the sha and subject instead of asking.

## 2. Check out the commit

```bash
$SSH "cd $REPO && test -z \"\$(git status --porcelain)\" && git fetch --prune origin && git checkout --detach $SHA"
```

If the working tree on the VM is not clean, stop and report: nobody edits files on the VM. Never `git reset --hard` or `git clean` there without the user's yes.

## 3. Start it

```bash
$SSH "cd $REPO && GIT_SHA=$SHA docker compose -p document-intake --env-file $APP/shared/.env \
  -f docker-compose.yml -f docker-compose.prod.yml up -d --build --remove-orphans"
```

`GIT_SHA` from the shell overrides the placeholder in `shared/.env`, so the API and eval run names report the deployed commit. Pass it the same way to every `run --rm api ...` check from the clone: `GIT_SHA=$(git -C $REPO rev-parse --short HEAD)`.

## 4. Verify

1. Wait for healthy: `docker compose -p document-intake ps` shows `api` and `db` healthy (poll up to 90 s).
2. Smoke test on the VM: `curl -fsS http://127.0.0.1:8090/health`.
3. The health response reports Postgres reachable. It also reports Langfuse; Langfuse unreachable is a **warning** to report, not a failure (the service works without it).
4. `docker compose -p document-intake logs --tail 50 api`: no errors.

If any check fails: show the failing output, run **Rollback** below, and report. Do not try fixes on the server.

## 5. Record

```bash
$SSH "echo \"$SHA $(date -u +%FT%TZ)\" >> $APP/DEPLOYED"
```

## 6. Report

Deployed sha and subject, health result, and the tunnel command from `CLAUDE.local.md`. Ask before running `make eval` on the VM (it calls the paid LLM API).

## Rollback

1. Target sha:
   - after a failed deploy (not yet recorded in step 5): the **last** line of `$APP/DEPLOYED`;
   - for `/deploy rollback` of a live release: the **second-to-last** line.
   If there is no such line (first deploy), stop the new containers with `docker compose -p document-intake stop` and report.
2. Run steps 2 and 3 for the target sha, then steps 4 and 5 for it.
3. The database volume is kept; never use `down -v`.

## Status

`$SSH "tail -3 $APP/DEPLOYED; cd $REPO && git log -1 --oneline; docker compose -p document-intake ps"`, then report.
