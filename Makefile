SHELL := /bin/sh
.DEFAULT_GOAL := help

BACKEND_DIR := backend
FRONTEND_DIR := frontend

ENV_LOAD := set -a; [ -f .env ] && . ./.env; set +a

.PHONY: help env db setup migrate seed backend frontend \
	test-unit test-backend test-frontend test lint build audit check \
	up up-d down reset logs migrate-docker seed-docker test-docker check-docker psql

help: ## Show available Make targets
	@awk 'BEGIN {FS = ":.*## "} /^[a-zA-Z0-9_-]+:.*## / {printf "  \033[36m%-18s\033[0m %s\n", $$1, $$2}' $(MAKEFILE_LIST)

# ------------------------------------------------------------------------------
# Hybrid Host Mode (PostgreSQL 17 in Docker + native host backend & frontend)
# ------------------------------------------------------------------------------

env: ## Create .env from .env.example if missing
	@if [ ! -f .env ]; then cp .env.example .env && echo "Created .env from .env.example"; else echo ".env already exists"; fi

db: ## Start PostgreSQL 17 in Docker and wait until ready
	docker compose up -d db
	@echo "Waiting for PostgreSQL 17..."
	@for i in 1 2 3 4 5 6 7 8 9 10 11 12 13 14 15; do \
		if docker compose exec -T db pg_isready -U $${POSTGRES_USER:-aegis} -d $${POSTGRES_DB:-aegis_cases} >/dev/null 2>&1; then \
			echo "PostgreSQL 17 is ready."; \
			exit 0; \
		fi; \
		sleep 1; \
	done; \
	echo "PostgreSQL 17 did not become ready in time." >&2; exit 1

setup: env db ## Bootstrap host venv, pnpm deps, migrations, and synthetic seed data
	@if command -v uv >/dev/null 2>&1; then \
		cd $(BACKEND_DIR) && uv venv --python 3.14 && uv pip install -r requirements-dev.txt; \
	else \
		cd $(BACKEND_DIR) && python3.14 -m venv .venv && .venv/bin/pip install -r requirements-dev.txt; \
	fi
	cd $(FRONTEND_DIR) && corepack enable && pnpm install --frozen-lockfile
	$(MAKE) migrate
	$(MAKE) seed

migrate: db ## Run Django migrations on the host against PostgreSQL 17
	$(ENV_LOAD); cd $(BACKEND_DIR) && .venv/bin/python manage.py migrate

seed: db ## Seed six idempotent synthetic clinical cases on the host
	$(ENV_LOAD); cd $(BACKEND_DIR) && .venv/bin/python manage.py seed_cases

backend: migrate ## Run Django development server on http://localhost:8000
	$(ENV_LOAD); cd $(BACKEND_DIR) && .venv/bin/python manage.py runserver 8000

frontend: ## Run Vite development server on http://localhost:5173
	cd $(FRONTEND_DIR) && pnpm dev

# ------------------------------------------------------------------------------
# Quality Gates (Host)
# ------------------------------------------------------------------------------

test-unit: ## Run pure backend unit tests (no database required)
	$(ENV_LOAD); cd $(BACKEND_DIR) && .venv/bin/pytest cases/tests/test_unit.py

test-backend: db ## Run full backend pytest suite with >=80% coverage against PostgreSQL 17
	$(ENV_LOAD); cd $(BACKEND_DIR) && .venv/bin/pytest cases/tests/ --cov=cases --cov=config --cov-report=term-missing --cov-fail-under=80

test-frontend: ## Run frontend Vitest unit tests
	cd $(FRONTEND_DIR) && pnpm test

test: test-backend test-frontend ## Run all backend and frontend automated tests

lint: ## Run backend ruff and frontend ESLint checks
	cd $(BACKEND_DIR) && .venv/bin/ruff check .
	cd $(FRONTEND_DIR) && pnpm lint

build: ## Typecheck and build the frontend production bundle
	cd $(FRONTEND_DIR) && pnpm build

audit: ## Run dependency vulnerability scans (pip-audit and pnpm audit)
	cd $(BACKEND_DIR) && .venv/bin/pip-audit
	cd $(FRONTEND_DIR) && pnpm audit

check: lint build test audit ## Run every quality gate (lint, build, tests + coverage, audits)

# ------------------------------------------------------------------------------
# Full Docker Compose Mode (db + backend + frontend in containers)
# ------------------------------------------------------------------------------

up: env ## Build and start full Docker Compose stack in the foreground
	docker compose up --build

up-d: env ## Build and start full Docker Compose stack in the background
	docker compose up --build -d

down: ## Stop Docker Compose services (preserves database volume)
	docker compose down

reset: ## Stop Docker Compose services and wipe the PostgreSQL volume
	docker compose down -v

logs: ## Tail logs from all Docker Compose services
	docker compose logs -f

migrate-docker: ## Run Django migrations inside the backend container
	docker compose exec backend python manage.py migrate

seed-docker: ## Seed synthetic cases inside the backend container
	docker compose exec backend python manage.py seed_cases

test-docker: ## Run backend pytest + coverage inside the backend container
	docker compose exec backend pytest cases/tests/ --cov=cases --cov=config --cov-fail-under=80

check-docker: ## Run all backend and frontend quality gates inside Docker Compose
	docker compose exec backend ruff check .
	docker compose exec backend pytest cases/tests/ --cov=cases --cov=config --cov-fail-under=80
	docker compose exec backend pip-audit
	docker compose exec frontend pnpm build
	docker compose exec frontend pnpm lint
	docker compose exec frontend pnpm test
	docker compose exec frontend pnpm audit

psql: ## Open an interactive psql shell into PostgreSQL 17
	docker compose exec db psql -U $${POSTGRES_USER:-aegis} -d $${POSTGRES_DB:-aegis_cases}
