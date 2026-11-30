# Decisions

One line per decision. Claude reads this before asking questions and must not re-open these unless asked.

| Date | Decision | Reason |
|---|---|---|
| 2026-11-30 | Stack: mixed monorepo (Python engine/api/worker + Next.js web) | Reuse existing Python+Next.js skill; engine must be testable & reusable |
| 2026-11-30 | Engine is a pure library; audit runs are async via Redis/RQ | Audit over large data is slow → never block HTTP |
| 2026-11-30 | Source data read-only & append-only; store SHA-256 of file + dataset | Audit-grade integrity & repeatability |
| 2026-11-30 | Mapping = suggest + human confirm + log; reusable mapping profiles per client/source | Wrong mapping = wrong audit; recurring clients (e.g. per-bank formats) reuse profiles |
| 2026-11-30 | LLM only suggests mapping/anomalies, never transforms data | Transform path must be deterministic & auditable |
| 2026-11-30 | Audit tests are pure functions in a registry, one per file | Add tests without touching orchestration |
| 2026-11-30 | polars as primary compute (pandas allowed for simple tests) | Handles large datasets efficiently |
| 2026-11-30 | First template = `bank-statement` v1 (audit kas / mutasi rekening): date, doc_no, description, counterparty, amount (≥0), direction D/K, balance; default tests duplicates+benford+gaps | User default; canonical amount+direction fits both "Jumlah+DB/CR" and "Debit/Kredit" bank formats |
| 2026-11-30 | Migrations = plain SQL in `db/migrations/*.sql`, applied by the API on startup (advisory lock, `schema_migrations`); seeds in `db/seed/` | No extra dependency (alembic); SQL is the audit-readable source of truth |
| 2026-11-30 | Append-only enforced in DB: triggers reject UPDATE/DELETE/TRUNCATE on `raw_rows` and `audit_log` | Rule #1/#3 guaranteed even against app bugs |
| 2026-11-30 | DB access = thin psycopg3 layer per app (`app/db.py`, `worker/db.py`), no ORM, no shared package | Keeps architecture unchanged; worker needs only a few queries |
| 2026-11-30 | Auth (MVP) = `X-API-Key` per tenant (sha256 in `tenants`); demo tenant seeded with `$SEED_API_KEY` (default `dev-api-key`) | Multi-tenant scoping now; user/JWT auth later |
| 2026-11-30 | Dataset hash = `hash_records` (sha256 of canonical JSON lines of `raw_rows.data` in row_index order); worker re-verifies before each run | Same bytes reproducible from DB → provable run input |
| 2026-11-30 | Original files stored write-once in volume `$UPLOAD_DIR/<upload_id>/<sha256>.<ext>` (read-only perms) | "Immutable storage" without adding S3/minio |
| 2026-11-30 | All uploads (incl. filled templates) go through confirm-mapping; templates get identity suggestions | One code path; rule #4 holds for every upload |
| 2026-11-30 | Mapping confirm → transform → validate → ingest run synchronously in the API call; only audit runs are async | Simplest flow; ingestion is bounded by upload size |
| 2026-11-30 | Transformer outputs normalized Utf8 (ISO dates, dot-decimal); validator coerces + reports; unparseable values passed through | Precise per-row validation messages |
| 2026-11-30 | Compose: `.env` optional with in-file defaults; api/web bound to 127.0.0.1 (8000/3000); healthchecks on api/web/db/redis | Fresh clone runs; nothing exposed publicly |
| 2026-11-30 | web talks to API via a server-side Next.js proxy route that injects `API_KEY` (runtime env `API_URL`) | API stays private; no key in the browser |
| 2026-11-30 | Containers run the synced venv directly (not `uv run`) | `uv run` re-syncs dev deps at start |
| 2026-11-30 | `docs/DATA-MODEL.md` (referenced but missing) and `docs/API.md` written as the frozen contracts | Needed to parallelise api/worker/web |
