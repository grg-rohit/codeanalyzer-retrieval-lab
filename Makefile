# ─────────────────────────────────────────────────────────────────────────────
# CodeAnalyzer — Makefile
#
# All targets run inside Docker so the host only needs Docker + Git.
# ─────────────────────────────────────────────────────────────────────────────

COMPOSE       := docker compose
API_RUN       := $(COMPOSE) run --rm api
FRONTEND_RUN  := $(COMPOSE) run --rm frontend

.DEFAULT_GOAL := help

# ── Stack lifecycle ───────────────────────────────────────────────────────────

.PHONY: up
up: ## Start all services (waits for health checks)
	$(COMPOSE) up --build --wait

.PHONY: up-detach
up-detach: ## Start all services in the background
	$(COMPOSE) up --build -d

.PHONY: down
down: ## Stop and remove containers (keeps volumes)
	$(COMPOSE) down

.PHONY: down-volumes
down-volumes: ## Stop containers and DELETE all volumes (destructive)
	$(COMPOSE) down -v

.PHONY: restart
restart: down up ## Full restart

.PHONY: logs
logs: ## Tail logs from all services
	$(COMPOSE) logs -f

.PHONY: logs-api
logs-api: ## Tail API logs only
	$(COMPOSE) logs -f api

.PHONY: ps
ps: ## Show running container status
	$(COMPOSE) ps

# ── Python: test / lint / typecheck / format ──────────────────────────────────

.PHONY: test
test: ## Run pytest inside the api container
	$(API_RUN) pytest --tb=short -q

.PHONY: test-cov
test-cov: ## Run pytest with HTML coverage report
	$(API_RUN) pytest --tb=short --cov=src/codeanalyzer --cov-report=html --cov-report=term-missing

.PHONY: lint
lint: ## Ruff lint check (no autofix)
	$(API_RUN) ruff check src/ tests/

.PHONY: lint-fix
lint-fix: ## Ruff lint with autofix
	$(API_RUN) ruff check --fix src/ tests/

.PHONY: format
format: ## Ruff format (autofix)
	$(API_RUN) ruff format src/ tests/

.PHONY: format-check
format-check: ## Ruff format dry-run (CI mode)
	$(API_RUN) ruff format --check src/ tests/

.PHONY: typecheck
typecheck: ## mypy strict type checking
	$(API_RUN) mypy src/

.PHONY: check
check: lint format-check typecheck test ## Run all Python checks (CI equivalent)

# ── Frontend: build / lint / test ─────────────────────────────────────────────

.PHONY: frontend-install
frontend-install: ## Install npm deps inside the frontend container
	$(FRONTEND_RUN) npm install --legacy-peer-deps

.PHONY: frontend-build
frontend-build: ## next build inside the frontend container
	$(FRONTEND_RUN) npm run build

.PHONY: frontend-lint
frontend-lint: ## ESLint check
	$(FRONTEND_RUN) npm run lint

.PHONY: frontend-typecheck
frontend-typecheck: ## tsc --noEmit
	$(FRONTEND_RUN) npm run typecheck

.PHONY: frontend-test
frontend-test: ## Vitest run (single-pass, no watch)
	$(FRONTEND_RUN) npm run test

.PHONY: frontend-check
frontend-check: frontend-lint frontend-typecheck frontend-test frontend-build ## All frontend checks

# ── Database migrations ───────────────────────────────────────────────────────

.PHONY: migrate
migrate: ## Apply Alembic migrations (SQLite)
	$(API_RUN) alembic upgrade head

.PHONY: migrate-postgres
migrate-postgres: ## Apply Alembic migrations (PostgreSQL — cloud/hybrid RUNTIME_MODE)
	$(API_RUN) sh -c "ALEMBIC_DB=postgres alembic upgrade head"

.PHONY: migrate-new
migrate-new: ## Create a new Alembic migration (use: make migrate-new MSG="description")
	$(API_RUN) alembic revision --autogenerate -m "$(MSG)"

# ── Utilities ─────────────────────────────────────────────────────────────────

.PHONY: shell-api
shell-api: ## Open a bash shell in the api container
	$(COMPOSE) exec api bash

.PHONY: shell-frontend
shell-frontend: ## Open a sh shell in the frontend container
	$(COMPOSE) exec frontend sh

.PHONY: health
health: ## Query /health and print the result
	curl -s http://localhost:8000/health | python -m json.tool

.PHONY: env
env: ## Copy .env.example to .env if .env does not exist
	@test -f .env || (cp .env.example .env && echo "Created .env from .env.example — fill in secrets before running.")

# ── CI helper ─────────────────────────────────────────────────────────────────

.PHONY: ci
ci: check frontend-check ## Full CI suite (same as GitHub Actions)

# ── Help ──────────────────────────────────────────────────────────────────────

.PHONY: help
help: ## Show this help message
	@grep -E '^[a-zA-Z_-]+:.*?## .*$$' $(MAKEFILE_LIST) \
		| sort \
		| awk 'BEGIN {FS = ":.*?## "}; {printf "  \033[36m%-22s\033[0m %s\n", $$1, $$2}'
