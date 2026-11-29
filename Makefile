COMPOSE := docker compose -p document-intake
GIT_SHA := $$(git rev-parse --short HEAD 2>/dev/null || echo nogit)

.PHONY: up down logs ps eval eval-replay check lint format types unit test bruno

up: .env
	$(COMPOSE) up -d --build --wait
	@port=$$(sed -n 's/^API_HOST_PORT=//p' .env); echo "UI and API on http://localhost:$${port:-8090}"

.env:
	cp .env.example .env
	@echo "Created .env from .env.example. Set LLM_API_KEY in it to process invoices with the LLM."

down:
	$(COMPOSE) down

logs:
	$(COMPOSE) logs -f api

ps:
	$(COMPOSE) ps

eval:
	$(COMPOSE) run --rm -e GIT_SHA=$(GIT_SHA) api python -m app.eval

eval-replay:
	$(COMPOSE) run --rm -e GIT_SHA=$(GIT_SHA) api python -m app.eval --replay

check: lint types unit

lint:
	uv run ruff check .
	uv run ruff format --check .

format:
	uv run ruff format .
	uv run ruff check --fix .

types:
	uv run mypy app tests

unit:
	uv run pytest tests/unit

test:
	$(COMPOSE) run --rm --build test

BRUNO_ENV ?= local

# Load any apiToken=... from bruno/.env (git-ignored) and pass it as a secret
# env-var to the CLI. The .env file is not committed, so the token never
# touches a tracked file. For a local run the token is empty and auth is off.
bruno:
	cd bruno && bru run --env $(BRUNO_ENV) $$([ -f .env ] && grep -E '^apiToken=' .env | sed 's/^apiToken=\(.*\)/--env-var apiToken=\1/') -r
