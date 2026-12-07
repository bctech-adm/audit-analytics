# Standard contract — CI and Claude only ever call these targets.
# Mixed monorepo: Python apps (engine/api/worker) via uv, web via npm.
# A target that doesn't apply must print n/a and exit 0.

.PHONY: setup dev lint test build up down logs smoke
COMPOSE ?= docker compose
PY_APPS := apps/engine apps/api apps/worker

setup:   ## install deps, copy .env
	@test -f .env || cp .env.example .env
	@for d in $(PY_APPS); do (cd $$d && uv sync) || exit 1; done
	@if [ -f apps/web/package.json ]; then cd apps/web && npm ci; else echo "web: not initialized yet (see apps/web/README.md)"; fi

dev:     ## run full stack locally
	$(COMPOSE) up

lint:    ## lint + format check
	@for d in $(PY_APPS); do (cd $$d && uv run ruff check . && uv run ruff format --check .) || exit 1; done
	@if [ -f apps/web/package.json ]; then cd apps/web && npm run lint && npx tsc --noEmit; else echo "web: n/a (not initialized)"; fi

test:    ## unit/integration tests
	@for d in $(PY_APPS); do (cd $$d && uv run pytest -q) || exit 1; done
	@if [ -f apps/web/package.json ]; then cd apps/web && npx vitest run; else echo "web: n/a (not initialized)"; fi

build:   ## build docker images
	$(COMPOSE) build

up:
	$(COMPOSE) up -d

down:
	$(COMPOSE) down

logs:
	$(COMPOSE) logs -f --tail=100

smoke:   ## E2E: start stack, run scripts/smoke.py, show persisted findings + audit_log
	$(COMPOSE) up -d --build --wait
	uv run --no-project --python 3.12 scripts/smoke.py
	$(COMPOSE) exec -T db sh -c 'psql -U "$$POSTGRES_USER" -d "$$POSTGRES_DB" -c "SELECT test_code, severity, count(*) FROM audit_findings GROUP BY 1,2 ORDER BY 1,2" -c "SELECT action, count(*) FROM audit_log GROUP BY 1 ORDER BY 1"'
