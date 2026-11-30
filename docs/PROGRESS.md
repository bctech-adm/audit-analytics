# Progress

## Current
**Done (2026-11-30):**
- Foundation: SQL migrations (0001 schema + append-only triggers, 0002 write-once guards), seed template `bank-statement` v1, `docs/API.md`, `docs/DATA-MODEL.md`
- Engine: reader/detector/transformer, validator (+balance continuity), Excel generator, 12 audit tests (duplicates, fuzzy_duplicates, benford, gaps, aging, stratification, summarization, outliers, sampling_random, sampling_mus, gaps_dates, join_match)
- API: all routes in `docs/API.md`, write-once storage, mapping→validation→ingest with file + dataset SHA-256, RQ enqueue
- Worker: `run_audit_job` with dataset hash re-verification, findings + audit_log persistence
- Web: dashboard, upload, mapping confirm, validation feedback, run findings drill-down, CSV export, audit-log panel (server-side API proxy)
- `make lint`, `make test`, `make smoke` green; all 5 compose services healthy
- Integrity review done; fixes applied (durable mapping confirm, failure logging, file re-hash, write-once guards)

**How to try it:** `make smoke` then open http://127.0.0.1:3100 (API: http://127.0.0.1:8000, key `dev-api-key`).

**Next / TODO:**
1. Separate DB roles: run api/worker as non-owner (INSERT/SELECT + status UPDATE) so triggers can't be disabled
2. Real auth (users/JWT) instead of one API key per tenant; web proxy currently injects a single key
3. Stale-run reaper for runs stuck in `running` (worker crash)
4. `join_match`: worker support for a second dataset (pass other upload id, record its hash instead of inline rows)
5. CI: add a Postgres service + `TEST_DATABASE_URL` so API/worker integration tests run in CI (they skip today)
6. CLAUDE.md says tests return a "findings DataFrame"; implementation returns `list[Finding]` (per ENGINE.md) — align wording
7. Optional LLM mapping suggestion (Phase 2, suggest-only)

**Blockers / questions:**
- Expected data scale (rows/file) still unknown — validation of 100k rows takes ~1s

## History (last 3 sessions)
- 2026-11-30: foundation → engine/api/worker/web in parallel → integration, smoke E2E, integrity fixes
- 2026-11-30: project scaffolded & documented
