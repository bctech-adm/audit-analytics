# Standard contract — CI and Claude only ever call these targets.
# Mixed monorepo: Python apps (engine/api/worker) via uv, web via npm.
# A target that doesn't apply must print n/a and exit 0.

.PHONY: setup dev lint test build up down logs
COMPOSE ?= docker compose
PY_APPS := apps/engine apps/api apps/worker

setup:   ## install deps, copy .env
	@test -f .env || cp .env.example .env
	@for d in $(PY_APPS); do (cd $$d && uv sync); done
	@test -f apps/web/package.json && (cd apps/web && npm ci) || echo "web: not initialized yet (see apps/web/README.md)"

dev:     ## run full stack locally
	$(COMPOSE) up

lint:    ## lint + format check
	@for d in $(PY_APPS); do (cd $$d && uv run ruff check . && uv run ruff format --check .); done
	@test -f apps/web/package.json && (cd apps/web && npm run lint && npx tsc --noEmit) || echo "web: n/a (not initialized)"

test:    ## unit/integration tests
	@for d in $(PY_APPS); do (cd $$d && uv run pytest -q); done
	@test -f apps/web/package.json && (cd apps/web && npx vitest run) || echo "web: n/a (not initialized)"

build:   ## build docker images
	$(COMPOSE) build

up:
	$(COMPOSE) up -d

down:
	$(COMPOSE) down

logs:
	$(COMPOSE) logs -f --tail=100
