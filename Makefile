COMPOSE := docker compose -p document-intake
GIT_SHA := $$(git rev-parse --short HEAD 2>/dev/null || echo nogit)

.PHONY: up down logs ps eval eval-replay check lint format types unit test bruno

up:
	$(COMPOSE) up -d --build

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

bruno:
	cd bruno && bru run --env local -r
