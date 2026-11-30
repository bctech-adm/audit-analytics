# audit-analytics

Multi-tenant web audit-analytics platform (inspired by Caseware IDEA & Diligent ACL). Clients submit data via a guided template, raw file, or API → it is normalized, validated, stored read-only with a hash, run through audit tests async, and surfaced in a dashboard — with a full audit trail.

Scaffolded from the personal standard kit (Makefile contract, Docker, CI/CD, docs).

## Quick start
```bash
make setup     # install deps, create .env
make dev       # run full stack (api, worker, web, db, redis)
make test      # run engine tests
```
Initialize the web app first: see `apps/web/README.md`.

## Where to look
- `CLAUDE.md` — rules & commands (read first)
- `docs/WORKFLOW.md` — end-to-end flow
- `docs/ENGINE.md`, `docs/AUDIT-TESTS.md` — the audit engine
- `docs/MAPPING.md`, `docs/TEMPLATE.md`, `docs/VALIDATION.md`, `docs/DATA-MODEL.md`
- `docs/ARCHITECTURE.md`, `docs/DECISIONS.md`, `docs/PROGRESS.md`

## Layout
```
apps/engine   core library (templates, mapping, validation, tests, integrity)
apps/api      FastAPI (enqueues audit runs)
apps/worker   RQ worker (runs audit runs)
apps/web      Next.js dashboard
```
