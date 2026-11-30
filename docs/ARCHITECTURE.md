# Architecture

## Overview
Clients submit data (guided template / raw file / API). Raw data is normalized to a canonical template, validated, stored read-only with a hash, then audit tests run async in a worker and surface in the Next.js dashboard. Every step is logged for repeatability.

```
[web] ─http─ [api] ─┬─ [postgres]
                    ├─ [redis] ─ [worker → audit_engine]
                    └─ [immutable storage]
```

## Services
| Service | Tech | Port | Notes |
|---|---|---|---|
| web | Next.js (Node 22) | 3000 | dashboard, upload, mapping confirm, export |
| api | FastAPI (Py 3.12) | 8000 | auth, upload, template, mapping, trigger audit |
| worker | RQ (Py 3.12) | — | runs audit runs from the queue |
| engine | `audit_engine` lib | — | pure logic, imported by api + worker |
| db | PostgreSQL 17 | 5432 | metadata, templates, results, audit_log, raw_rows |
| redis | Redis 7 | 6379 | queue + cache |

## Data
See `DATA-MODEL.md`. Key rule: `raw_rows` and `audit_log` are append-only. Originals live in immutable storage; DB keeps hashes.

## Deploy
Local: docker compose · Staging/Prod: 3 GHCR images → VPS via `deploy.yml`.
