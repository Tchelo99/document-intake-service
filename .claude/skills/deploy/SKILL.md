---
name: deploy
description: Deploy the committed HEAD of document-intake-service to the shared VM with Docker Compose, verify it, and roll back if it fails. Run only when the user asks for a deploy or a rollback.
disable-model-invocation: true
---

# Deploy to the VM

Follow `.claude/rules/deployment.md` at every step. Connection details come from `CLAUDE.local.md`; if it is missing, stop and ask. In the commands below, `$SSH` means the SSH command from that file and `$APP` means `/opt/document-intake-service`.

Arguments: none for a normal deploy; `rollback` to go back to the previous release; `status` to only report what is live.

## 1. Preflight (local)

1. `git status --porcelain` is empty. If not, stop: only committed work is deployed.
2. `make check` passes. If not, stop and report.
3. Note `SHA=$(git rev-parse --short HEAD)` and the commit subject.
4. `$SSH 'test -f $APP/shared/.env'` succeeds. If not, stop and ask the user to create it (list the variables from `.env.example`; never copy the local `.env`).
5. Tell the user what will be deployed (sha, subject) and get a yes. Exception: a phase-check deploy of `dev` HEAD by the build loop has standing approval (`deployment.md`); report the sha and subject instead of asking.

## 2. Ship the release

```bash
git archive --format=tar HEAD | $SSH "mkdir -p $APP/releases/$SHA && tar -x -C $APP/releases/$SHA"
```

## 3. Start it

```bash
$SSH "cd $APP/releases/$SHA && docker compose -p document-intake --env-file $APP/shared/.env \
  -f docker-compose.yml -f docker-compose.prod.yml up -d --build --remove-orphans"
```

## 4. Verify

1. Wait for healthy: `docker compose -p document-intake ps` shows `api` and `db` healthy (poll up to 90 s).
2. Smoke test on the VM: `curl -fsS http://127.0.0.1:8090/health`.
3. The health response reports Postgres reachable. It also reports Langfuse; Langfuse unreachable is a **warning** to report, not a failure (the service works without it).
4. `docker compose -p document-intake logs --tail 50 api`: no errors.

If any check fails: show the failing output, run **Rollback** below, and report. Do not try fixes on the server.

## 5. Switch and record

```bash
$SSH "ln -sfn $APP/releases/$SHA $APP/current && echo \"$SHA $(date -u +%FT%TZ)\" >> $APP/DEPLOYED"
```

Keep the last 3 release directories; delete older ones under `$APP/releases/` only.

## 6. Report

Deployed sha and subject, health result, and the tunnel command from `CLAUDE.local.md`. Ask before running `make eval` on the VM (it calls the paid LLM API).

## Rollback

1. Target sha:
   - after a failed deploy (not yet recorded in step 5): the **last** line of `$APP/DEPLOYED`;
   - for `/deploy rollback` of a live release: the **second-to-last** line.
   If there is no such line (first deploy), stop the new containers with `docker compose -p document-intake stop` and report.
2. Run step 3 from `$APP/releases/<previous sha>`, then steps 4 and 5 for that sha.
3. The database volume is kept; never use `down -v`.

## Status

`$SSH "tail -3 $APP/DEPLOYED; docker compose -p document-intake ps"`, then report.
