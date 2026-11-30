# audit-analytics

Multi-tenant web audit-analytics platform (like Caseware IDEA / Diligent ACL): clients submit data → normalize → validate → store read-only → run audit tests → dashboard.

## Stack
Mixed monorepo. Pin exact versions below.
- Engine/API/Worker: **Python 3.12** (polars, pandas, FastAPI, RQ) — managed with `uv`
- Frontend: **Next.js** (TS, app router, Node 22)
- DB **PostgreSQL 17** · Queue/cache **Redis 7** · Deploy **Docker Compose**

## Commands (the only ones you need)
| Task | Command |
|---|---|
| First setup | `make setup` |
| Run locally | `make dev` |
| Lint / format | `make lint` |
| Tests | `make test` |
| Build images | `make build` |
| Start / stop | `make up` / `make down` |

## Folder map
- `apps/engine/` — core library `audit_engine` (templates, mapping, validation, tests, integrity). No HTTP.
- `apps/api/` — FastAPI: auth, upload, mapping, trigger audit, results.
- `apps/worker/` — RQ worker that runs audit runs async.
- `apps/web/` — Next.js dashboard.
- `docs/` — PROGRESS, DECISIONS, ARCHITECTURE + domain specs (WORKFLOW, DATA-MODEL, ENGINE, MAPPING, TEMPLATE, VALIDATION, AUDIT-TESTS).

## Audit-grade rules (project-specific, non-negotiable)
1. **Source data is read-only & append-only.** Never UPDATE/DELETE `raw_rows`; all tests run on copies.
2. **Integrity.** Every upload stores SHA-256 of the original file and of the ingested dataset + metadata.
3. **Audit trail.** Every import/mapping/validation/test writes to `audit_log` with params + result → runs are repeatable.
4. **Mapping is suggested, confirmed by a human, then logged.** Never auto-transform without a stored, logged decision.
5. **LLM may only suggest** (mapping, anomalies). Never put an LLM in the data-transformation path — keep it deterministic & auditable.
6. Audit tests are **pure functions**: `(DataFrame, params) -> findings DataFrame`. No I/O, no side effects. One test per file in `audit_engine/tests/`, registered in the registry.

## Read next (only when needed)
`docs/WORKFLOW.md` for the flow · `docs/ENGINE.md` to touch orchestration · `docs/AUDIT-TESTS.md` to add a test · `docs/MAPPING.md`, `docs/TEMPLATE.md`, `docs/VALIDATION.md`, `docs/DATA-MODEL.md`.

## Environments
Local: docker compose · Staging: `staging` branch → VPS · Production: tag `v*` → VPS (manual approval).
