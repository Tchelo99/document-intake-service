COMPOSE := docker compose -p document-intake

.PHONY: up down logs ps check lint format types unit test

up:
	$(COMPOSE) up -d --build

down:
	$(COMPOSE) down

logs:
	$(COMPOSE) logs -f api

ps:
	$(COMPOSE) ps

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
	$(COMPOSE) run --rm api pytest
