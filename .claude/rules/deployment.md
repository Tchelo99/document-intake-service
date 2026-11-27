# Deployment rules

The service is deployed with Docker Compose on our own VM. The VM is **shared**: other projects, databases and a Langfuse instance run there. Connection details (SSH command, host, paths, port inventory) are in `CLAUDE.local.md`, which is local only and never committed. If that file is missing, stop and ask the user.

## Never

- Never put the host address, SSH command, key path or any secret in a committed file, commit message, log line or doc.
- Never touch anything outside our compose project. Always pass `-p document-intake`. No `docker system prune`, `docker volume prune`, `docker network prune`, `docker rm`/`stop`/`restart` on containers we did not create, and no changes to other projects' compose files, networks or volumes.
- Never publish a port on `0.0.0.0` **unless the service behind it enforces its own authentication** and the user approved the exposure in writing (PRD D-017 is the current approval, for port 8090 protected by `API_BEARER_TOKEN`). Docker bypasses the VM firewall (ufw), so a `0.0.0.0` port is open to the internet.
- Never publish the Postgres port. The database is reachable only inside the compose network.
- Never copy the local `.env` to the VM. The VM keeps its own `.env` (see layout below), created once by the user.
- Never deploy uncommitted work. A deploy ships exactly one git commit, pushed to GitHub, checked out detached in the clone on the VM.
- Never edit files in the clone on the VM, and never give it write access to GitHub: it fetches with a read-only deploy key and never pushes.
- Never run `docker compose down -v` on the VM: it deletes the database volume.

## Ask first

- Every deploy (`/deploy` runs only when the user asks), except the phase checks below.
- Running a live `make eval` on the VM: it calls the paid LLM API.

## Standing approval: phase checks on the VM

The service runs on the VM, not on local Docker (user decision, 2026-11-27; PRD D-012). The build loop may, without asking each time:

- deploy the committed `dev` HEAD to the VM at the end of a PRD phase (or when a step needs a running stack), following the deploy skill procedure (preflight, push `dev` if needed, check out, verify, rollback on failure, record);
- run that phase's container checks there: `ps` health, `curl http://127.0.0.1:8090/health`, `make test` (integration tests, `run --rm --build test`) and `make eval-replay` (no LLM cost), always with `-p document-intake` from the clone (`repo/`).

Still asked every time: a live `make eval` on the VM, public exposure, anything outside `/opt/document-intake-service`. Every rule under "Never" still holds.
- Exposing the service through the VM's existing reverse proxy (a domain, HTTPS, extra auth layer). The current test exposure is **bare IP with bearer token** on port 8090; a proxy-based exposure needs a new user decision.
- Any change to the VM outside `/opt/document-intake-service`.

## Layout on the VM

```
/opt/document-intake-service/
├── shared/
│   ├── .env                 # production env, created by the user, never overwritten by a deploy
│   ├── deploy_key(.pub)     # read-only GitHub deploy key for this repo only (PRD D-013)
│   └── known_hosts          # GitHub host keys from `gh api meta`, strict checking
├── repo/                    # git clone of the repo; the live release is the checked-out (detached) commit
└── DEPLOYED                 # sha and UTC time of the live release, one line per deploy
```

The clone uses `core.sshCommand` pointing at `shared/deploy_key` and `shared/known_hosts`, so nothing is written to `/root/.ssh`. Rollback checks out an earlier sha and rebuilds. To revoke VM access, delete the deploy key on GitHub (repo settings, Deploy keys).

## Compose on the VM

- Run from `/opt/document-intake-service/repo` with an absolute env path: `docker compose -p document-intake --env-file /opt/document-intake-service/shared/.env -f docker-compose.yml -f docker-compose.prod.yml ...`
- `docker-compose.prod.yml` (committed) sets: `restart: unless-stopped`, `INSTALL_DEV=false`, and overrides the API port to `${API_HOST_PORT:-8090}:8000` (bound to `0.0.0.0` so the service is reachable on the VM's public IP). Base compose already binds Postgres only inside the network and adds `extra_hosts: ["host.docker.internal:host-gateway"]` on `api` so it can reach Langfuse through the host. Public reachability is only acceptable while `API_BEARER_TOKEN` is set in the VM `.env` (PRD D-017); redeploying with it empty leaves the LLM open to anyone and is forbidden.
- Host port 8000 is already used by another service on the VM; ours defaults to **8090**. Check the port inventory in `CLAUDE.local.md` before changing it.
- The database volume is `document-intake_pgdata`; it survives redeploys and rollbacks.

## Langfuse

Langfuse v4 already runs on the VM in another compose project. Reach it from our container at `http://host.docker.internal:<langfuse host port>` (port in `CLAUDE.local.md`). Do not join or modify the Langfuse project's networks unless the host route fails and the user agrees.

## Access

Public: `http://<VM public IP>:8090` from anywhere, with `Authorization: Bearer <API_BEARER_TOKEN>` on every endpoint except `/health` (PRD D-017). The token lives only in the VM `.env` and is never committed. Rotate it by writing a new value to the VM `.env` and running `/deploy` (or `docker compose -p document-intake ... up -d api`).

Tunnel: still works for local-only access and for browsing the UI (which has no token-aware form of its own). Command in `CLAUDE.local.md`, then open `http://localhost:8090`.
