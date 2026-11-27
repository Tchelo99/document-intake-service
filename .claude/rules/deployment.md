# Deployment rules

The service is deployed with Docker Compose on our own VM. The VM is **shared**: other projects, databases and a Langfuse instance run there. Connection details (SSH command, host, paths, port inventory) are in `CLAUDE.local.md`, which is local only and never committed. If that file is missing, stop and ask the user.

## Never

- Never put the host address, SSH command, key path or any secret in a committed file, commit message, log line or doc.
- Never touch anything outside our compose project. Always pass `-p document-intake`. No `docker system prune`, `docker volume prune`, `docker network prune`, `docker rm`/`stop`/`restart` on containers we did not create, and no changes to other projects' compose files, networks or volumes.
- Never publish a port on `0.0.0.0`. Docker bypasses the VM firewall (ufw), so a `0.0.0.0` port is open to the internet. Bind to `127.0.0.1` only.
- Never publish the Postgres port. The database is reachable only inside the compose network.
- Never copy the local `.env` to the VM. The VM keeps its own `.env` (see layout below), created once by the user.
- Never deploy uncommitted work. A deploy ships exactly one git commit.
- Never run `docker compose down -v` on the VM: it deletes the database volume.

## Ask first

- Every deploy (`/deploy` runs only when the user asks), except the phase checks below.
- Running a live `make eval` on the VM: it calls the paid LLM API.

## Standing approval: phase checks on the VM

The service runs on the VM, not on local Docker (user decision, 2026-11-27; PRD D-012). The build loop may, without asking each time:

- deploy the committed `dev` HEAD to the VM at the end of a PRD phase (or when a step needs a running stack), following the deploy skill procedure (preflight, release, verify, rollback on failure, record);
- run that phase's container checks there: `ps` health, `curl http://127.0.0.1:8090/health`, `make test` (integration tests, `run --rm api pytest`) and `make eval-replay` (no LLM cost), always with `-p document-intake` from the release directory.

Still asked every time: a live `make eval` on the VM, public exposure, anything outside `/opt/document-intake-service`. Every rule under "Never" still holds.
- Exposing the service publicly (through the VM's existing reverse proxy, with a domain and authentication). Default access is an SSH tunnel.
- Any change to the VM outside `/opt/document-intake-service`.

## Layout on the VM

```
/opt/document-intake-service/
├── shared/.env              # production env, created by the user, never overwritten by a deploy
├── releases/<git-sha>/      # one directory per deployed commit (git archive), keep the last 3
├── current -> releases/<git-sha>
└── DEPLOYED                 # sha and UTC time of the live release, one line per deploy
```

## Compose on the VM

- Run from the release directory with an absolute env path: `docker compose -p document-intake --env-file /opt/document-intake-service/shared/.env -f docker-compose.yml -f docker-compose.prod.yml ...`
- `docker-compose.prod.yml` (committed) sets: `restart: unless-stopped`, API port `127.0.0.1:${API_HOST_PORT:-8090}:8000`, no Postgres port, no source mounts, healthchecks on `api` and `db`, and `extra_hosts: ["host.docker.internal:host-gateway"]` so the API can reach Langfuse through the host.
- Host port 8000 is already used by another service on the VM; ours defaults to **8090**. Check the port inventory in `CLAUDE.local.md` before changing it.
- The database volume is `document-intake_pgdata`; it survives redeploys and rollbacks.

## Langfuse

Langfuse v4 already runs on the VM in another compose project. Reach it from our container at `http://host.docker.internal:<langfuse host port>` (port in `CLAUDE.local.md`). Do not join or modify the Langfuse project's networks unless the host route fails and the user agrees.

## Access

Default: SSH tunnel from the user's machine (command in `CLAUDE.local.md`), then open `http://localhost:8090`.
