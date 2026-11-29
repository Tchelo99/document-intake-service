# Prompts given to the coding agent

Every prompt, in order, quoted as typed (typos kept). Long prompts are referenced by their transcript instead of copied. Short answers to the agent's questions ("Confirm all 8") are listed with the question they answer.

The full sessions are in [`docs/transcripts/`](transcripts/): user prompts, the agent's replies and the tools it called, with the VM host, SSH command, key path and any keys redacted. Sessions 2 and 4 ran beside sessions 1 and 3.

| Session | Started (UTC) | What it did |
|---|---|---|
| [1](transcripts/session-1.md) | 2026-11-26 20:18 | Read the brief, chose the stack, wrote `CLAUDE.md`, installed the skills, set up the deployment rules, git workflow and GitHub |
| [2](transcripts/session-2.md) | 2026-11-26 21:51 | Wrote `docs/PRD.md` with the `prd` skill and the build loop prompt |
| [3](transcripts/session-3.md) | 2026-11-27 00:19 | The build loop: Phases 0 to 8 |
| [4](transcripts/session-4.md) | 2026-11-27 00:58 | Set up the VM clone, deploy key and first deploy |

## Session 1: brief, stack and repo setup

1. Understanding the brief (with the PDF attached):

   ```
   i was given this task to do and discuss its details after its done and sent to the company that is willing to recruit to me,here is the task @Cognivra_AIX_Practical_Test_AI_Native_Engineer_v0.1.pdf , read it and tell me what is this task about
   ```

2. ```
   shouldn't the invoices be in pdfformat, i mean most of the time are in pdf ?
   ```

   The answer (plain text in the brief, PDF as a later input adapter) became the `app/intake/` boundary.

3. ```
   what the satck we can use ?
   ```

4. The stack and the ask for `CLAUDE.md`:

   ```
   well we will use python,fastapi,docker dockerfile,docker compose,for db PostgreSQL 16 + SQLAlchemy 2 + psycopg 3,for validation we will use Plain Python functions, no LLM, for eval and tracing we will use langfuse, i already have deployed langfuse,the whole work will be in my vm,also we need an interface,usualy it's better to show your work ,the interaface must be visuall appealing ,now we eneed to create a claude.md file for this repo document-intake-service,this repo will be later presented to the team to review it,here we are not just focsuing on the implmenetation,but we re focsuing on the approach,how we would approach this problem,from building the prd,defining the specs,what is in scope vs out of scope,what it can go wrong,the evaluation metrcis to decide if our system is doing good or notand the implementation ofourse
   ```

5. Answers while drafting `CLAUDE.md`: "Revise CLAUDE.md first", then `move them to data/samples` (the sample files), then "More revisions".

6. Skills:

   ```
   create a .claude directory and install these skills
   npx skills add https://github.com/siviter-xyz/dot-agent --skill software-engineer
   npx skills add https://github.com/github/awesome-copilot --skill prd
   and update the claude.md file to make sure we use these skills in the most suitable way,and get rid of the approach part,we will show it by our actions not by stating it
   ```

7. ```
   now propose a repo architecture that fits our task with what should be ignored
   ```

8. ```
   now give me the prompt to use prd skills to build the prd fiele with the task and the right context
   ```

   ```
   want a detailed prd,with detailed phases and steps ,also asks me if there questions without answers
   ```

   The prompt the agent wrote is the one used in session 2.

9. Deployment rules (the SSH command is redacted here; it lives only in the git-ignored `CLAUDE.local.md`):

   ```
   and now create in .claude workflow or rules ,where the deployment will be in docker ofcouse in our vm ,you can reach thes erver using this command ssh <redacted> ,however this command wont be pushed it will be used just localy
   ```

10. Skeleton: "Create skeleton", interrupted, then:

    ```
    just the sceleton part,don't run anything till we start implenentation
    ```

    ```
    i d rather start from empty folders
    ```

11. Git workflow:

    ```
    add a workflow in .claude to make sure at each phase of impementationwether implementing in the prd ,or implementing something else, fix a bug,we are committing it,also we if we we are bout to enhance something or whatsoever,we are not pushing directly to main ,we are pushing to the dev and then open a pr
    ```

    Then "Yes, test the hook" (the git guard hook in `.claude/hooks/guard-git.mjs`).

12. GitHub:

    ```
    do the git setup and push to github,here is the remote repo origin https://github.com/Tchelo99/document-intake-service.git
    ```

    Then `main is pushed` and "Yes, set it" (`main` as the default branch on GitHub).

## Session 2: the PRD

1. The PRD prompt written in session 1 (about 90 lines: sources, questions to ask first, how to fill each section of the schema). Full text in [session 2](transcripts/session-2.md):

   ```
   /prd Write a detailed PRD for this repo in docs/PRD.md using the prd skill's Strict PRD Schema. Detailed means a reviewer can understand every requirement, decision, phase and step without asking.
   ...
   ```

2. Answers to the agent's open questions:

   ```
   for the part of data handling,note this is just a task to evaluate my technical abilities and how i would approach such problem with ai solution,so it's ok to use deepseek api this time,but in real use case, we would go with selg hosted llm, also the repo is private and it's ok to commit the samples, for where are eval runs stored,they suggested to store it potsgres,although i used to store evals in langfuse,we will go with both since langfuse is more designed for eval pipelines where it can ,the input,the expected output,the score for different metrics ,latency scores, we will langfuse our primary choice without neglecting postgres, we need to set a strategy make sure we are matching the expected output, for deepseek model we will go with DeepSeek-V4.1-Flash-1017, for langfuse i will make to put all of the needed env vars, for the deployment it's stated in deploy skill ,for the rest of options i reviewed them all and i approve them
   ```

3. Approvals: "Confirm all 8" (the decisions the agent made while drafting that the answers did not cover), "Approve all five" (the five sections the agent asked to be checked: change acceptance rule, API contract, rules table, time per phase, Langfuse scores), "Yes, write SPEC", "Approve SPEC".

4. ```
   give me the loop prompt to tackle the prd with the needed specs,all the phases,the needed context
   ```

5. ```
   in fact get rid of spec.md and another unecessary doc,keep only the prd,and update the loop prompt and make use the software engineer skill
   ```

   ```
   the prd should contain everyhting,don't iclude only the specs
   ```

   Result: `docs/PRD.md` v1.0 as the single build contract, and `docs/LOOP_PROMPT.md`.

## Session 3: the build loop

1. The loop, started once and resumed after each stop:

   ```
   /loop Follow docs/LOOP_PROMPT.md and do the next step.
   ```

   Self-paced over the PRD delivery phases; the full prompt is [`docs/LOOP_PROMPT.md`](LOOP_PROMPT.md).

2. Runtime is the VM. At the Phase 0 container check the agent waited for local Docker Desktop:

   ```
   but,we are running our application on vm,not localy !
   ```

   Asked how the loop should run container checks, the user chose a standing approval for phase-check deploys of `dev` HEAD to the VM (PRD D-012, `.claude/rules/deployment.md`).

3. After the VM setup in session 4: `continue the build loop`.

4. Live fixture recording. After the Phase 3 code, asked before spending on live calls, the user first answered "Not now", then `continue the build loop`, then:

   ```
   Record fixtures now
   ```

5. ```
   Start Phase 4
   ```

   Before the Phase 4 deploy the agent asked two questions. The answers: commit the `.env.example` header removal (an uncommitted edit that blocked the clean-tree deploy check), and "Yes, apply it" to running `db/init.sql` once by hand against the existing VM database, which Postgres had initialised before the tables existed.

6. Phase 5 live baseline, asked before the paid `make eval` on the VM (10 DeepSeek calls, about $0.003): "Run it now".

7. Phase 7 UI. Asked how the UI should get its CSS, since Tailwind v4's CDN build is a browser script its docs call not for production: "Standalone CLI" (PRD D-016). Then, before the paid browser check: "Run it now".

8. Phase 8, before the final paid `make eval` on the VM: "Run it now".

## Session 4: VM clone and first deploy

1. ```
   did you cone the repo in vm ?
   ```

2. Told that nothing was on the VM yet and that deploys stream `git archive` into release directories:

   ```
   we are doing then in the wrong way,we should clone the vm and deploy within the repo like what most people do
   ```

   The agent laid out the cost (private repo, so the VM needs its own read access) and proposed a read-only deploy key:

   ```
   yes, switch to clone with deploy key
   ```

   Recorded as PRD D-013; `.claude/rules/deployment.md` and the deploy skill updated.

3. `did you clone the repo in vm ?`, then `i created .env and put the variables` (the VM's `shared/.env`, written by the user), then:

   ```
   for langfuse project it's document-intake-service
   ```

4. Answers: "Yes, edit it" (the agent fixes the three Langfuse lines in the VM's `shared/.env`), "Yes, deploy", and "Yes, delete it" twice (the `.env.bak` copy left by that edit, and an editor swap file).

5. `continue the build loop`, then, after the agent reported that the production image has no pytest so `make test` cannot run on the VM:

   ```
   fix the pytest issue on the vm now
   ```

   Recorded as PRD D-014.

## Session 5: API collection

1. ```
   add bruno folder in the repo for api documentary
   ```

   The agent adds a Bruno collection in `bruno/` (every endpoint with docs and tests, accepted and rejected samples) and links it from the README.

2. `run the bruno collection against the VM` (through the SSH tunnel: 9/9 requests, 13/13 tests), then:

   ```
   make health run first in the collection
   ```

   The Bruno CLI runs subfolders before root requests, so `health.bru` moves into a `health/` folder with `seq: 1`.

3. `run the collection against the VM again` (health first, 9/9 requests, 13/13 tests), then:

   ```
   add the bruno run to the README
   ```

4. ```
   add a make target for the bruno run
   ```

5. `run make bruno against the VM` (health first, 9/9 requests, 13/13 tests, exit 0), then:

   ```
   commit and push
   ```

## Session 6: Public exposure

1. `what the base url for the dev api`, then `i mean try the api from my pc, to the endpoint that's deployed on the vm` — the agent opens the SSH tunnel and calls `/health`, `/api/invoices` and the invalid-input case.

2. `just give me the url` — reminds the reviewer the VM API is reachable at `http://localhost:8090` only through the tunnel.

3. `i opened bruno and want the url withouut needing the ssh, since the url will be shared with those who see the repo and test it` — the agent lays out three paths (bare IP, domain through Caddy, Cloudflared) and the auth options.

4. `expose it pubicly, and update the deploy policy, it's just a test, it's not a prod case, no need to ssh`, then `bare IP with static bearer token` — the agent:
   - adds a static bearer-token dependency (`app/api/auth.py`, constant-time compare), applied to `/api/*` and `POST /ui/process`; `GET /health` and the UI GET pages stay open;
   - overrides the VM bind to `0.0.0.0:${API_HOST_PORT:-8090}` in `docker-compose.prod.yml`;
   - adds `API_BEARER_TOKEN` to settings and `.env.example`;
   - updates Bruno (collection-level bearer auth from the `apiToken` secret var, new `vm` environment on `http://157.173.113.252:8090`);
   - updates deployment rules, the PRD (new D-017), the README;
   - adds integration tests for 401 and 200 on the protected routes.

## Session 7: Pre-submission review

1. `read the doc that describes the test and its goal, and see if we are getting it right` — the agent checks the repo against the brief: the six task requirements are met; the gaps are in delivery (private repo, note longer than half a page, time spent not stated, a fresh-clone `make up` never run).

2. `For the repo, i'll make it public later, just focus on the part of one command to start the service` — the agent reads the reviewer path (`make up` on a fresh clone) and fixes three blockers:
   - `.env.example` ships the `deepseek-flash` peak prices (D-008) and an empty `LANGFUSE_HOST`, so settings load without edits;
   - the Tailwind stage runs on the build platform and picks the x64 or arm64 binary by checksum, so the image builds on Apple Silicon;
   - `make up` creates `.env` from `.env.example` when missing and waits until the services are healthy.

3. `Test it on local docker desktop` — the agent works around a Docker Desktop start failure on this Windows build (Unix socket files left by earlier runs cannot be removed, so the run folders are moved aside), then runs `make up` from a fresh clone. Two more defects show up: the `db` healthcheck gives up during a slow first init (and passes too early, before `db/init.sql`), and a POST without `LLM_API_KEY` returns 500 instead of 502. Both fixed with a test or a re-run.
