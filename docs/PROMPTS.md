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

## 3. Deploy from a clone on the VM (2026-11-27)

Told that nothing was on the VM yet and that deploys stream `git archive` into release directories, the user:

```
we are doing then in the wrong way,we should clone the vm and deploy within the repo like what most people do
```

The agent laid out the cost (private repo, so the VM needs its own read access) and proposed a read-only deploy key. The user:

```
yes, switch to clone with deploy key
```

Recorded as PRD D-013; `.claude/rules/deployment.md` and the deploy skill updated.

## 4. Tests on the VM (2026-11-27)

After the agent reported that the production image has no pytest, so `make test` cannot run on the VM, the user:

```
fix the pytest issue on the vm now
```

Recorded as PRD D-014.

## 5. Live fixture recording (2026-11-27)

After the agent finished the Phase 3 code and asked before spending on live calls, the user first answered "Not now", then:

```
continue the build loop
```

and, when asked again whether to record the 10 live fixtures:

```
Record fixtures now
```

## 6. Phase 4 (2026-11-27)

After the Phase 3 checkpoint, asked whether to restart the loop for Phase 4:

```
Start Phase 4
```

Before the Phase 4 deploy the agent asked two questions. The answers: commit the `.env.example` header removal (an uncommitted edit that blocked the clean-tree deploy check), and "Yes, apply it" to running `db/init.sql` once by hand against the existing VM database, which Postgres had initialised before the tables existed.

## 7. Phase 5 live baseline (2026-11-27)

Asked before the paid `make eval` on the VM (10 DeepSeek calls, about $0.003):

```
Run it now
```

## 8. Phase 7 UI (2026-11-27)

Asked how the UI should get its CSS, since Tailwind v4's CDN build is a browser script its docs call not for production:

```
Standalone CLI
```

Recorded as PRD D-016. Then, before the paid browser check:

```
Run it now
```
