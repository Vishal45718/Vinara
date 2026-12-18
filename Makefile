.DEFAULT_GOAL := help
COMPOSE ?= docker compose
PY ?= python3
VENV := backend/.venv
BIN := $(VENV)/bin

.PHONY: help env up down logs ps compose-config backend-install backend-dev worker migrate \
        lint typecheck test test-db test-integration db-reset backend-check frontend-install frontend-dev frontend-lint \
        frontend-typecheck frontend-build frontend-test frontend-check e2e check capacity benchmark

help: ## Show this help
	@grep -E '^[a-zA-Z_-]+:.*?## ' $(MAKEFILE_LIST) | awk 'BEGIN {FS = ":.*?## "}; {printf "  %-20s %s\n", $$1, $$2}'

env: ## Create .env from .env.example if missing
	@test -f .env || (cp .env.example .env && echo "Created .env (local placeholders only)")

up: env ## Start PostgreSQL, Redis, MinIO, edge proxy
	$(COMPOSE) up -d --wait postgres redis minio
	$(COMPOSE) run --rm minio-init
	$(COMPOSE) up -d --wait edge

down: ## Stop local infrastructure (keeps volumes)
	$(COMPOSE) down

logs: ## Tail infrastructure logs
	$(COMPOSE) logs -f --tail=100

ps: ## Show service status
	$(COMPOSE) ps

compose-config: ## Validate docker-compose.yml
	$(COMPOSE) --env-file .env.example config --quiet && echo "compose config OK"

backend-install: ## Create venv and install backend deps
	$(PY) -m venv $(VENV)
	$(BIN)/pip install -r backend/requirements-dev.txt

backend-dev: ## Run the API with reload
	cd backend && .venv/bin/uvicorn app.main:app --reload --host 0.0.0.0 --port 8000

worker: ## Run the Celery worker
	cd backend && .venv/bin/celery -A app.worker.celery_app:celery_app worker --loglevel=INFO -Q default,transcode

migrate: ## Apply Alembic migrations
	cd backend && .venv/bin/alembic upgrade head

lint: ## Backend lint + format check
	cd backend && .venv/bin/ruff check . && .venv/bin/ruff format --check .

typecheck: ## Backend mypy
	cd backend && .venv/bin/mypy app

test: ## Backend tests
	cd backend && .venv/bin/pytest

test-db: ## DB tests only; fails (not skips) if PostgreSQL is unreachable
	cd backend && REQUIRE_DB=1 .venv/bin/pytest -m db

test-integration: ## Backend integration and module-boundary tests
	cd backend && REQUIRE_DB=1 .venv/bin/pytest tests/integration -rs

db-reset: ## Rebuild the DEV database schema from migrations (downgrade base, upgrade head)
	@test "$${APP_ENV:-local}" != "production" || (echo "refusing: APP_ENV=production" && exit 1)
	cd backend && .venv/bin/alembic downgrade base && .venv/bin/alembic upgrade head

backend-check: lint typecheck test ## All backend checks

frontend-install: ## Install frontend deps
	cd frontend && npm ci

frontend-dev: ## Run Next.js dev server
	cd frontend && npm run dev

frontend-lint: ## Frontend lint
	cd frontend && npm run lint

frontend-typecheck: ## Frontend TypeScript check
	cd frontend && npm run typecheck

frontend-build: ## Production build
	cd frontend && npm run build

frontend-test: ## Frontend unit tests
	cd frontend && npm test

frontend-check: frontend-lint frontend-typecheck frontend-test ## Frontend lint + types + unit tests

e2e: ## Playwright end-to-end tests
	cd frontend && npm run e2e

check: backend-check frontend-check ## Run all static checks and backend tests

capacity: ## Print the capacity model
	$(PY) scripts/capacity_model.py

benchmark: ## Run API and FFmpeg performance benchmarks
	cd backend && .venv/bin/python ../scripts/load/benchmark_ffmpeg.py --duration-seconds 10
	cd backend && .venv/bin/python ../scripts/load/benchmark_api.py --concurrency 16 --requests 100 --workers 2
