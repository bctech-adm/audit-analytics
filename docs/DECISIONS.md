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
| 2026-11-30 | Excel template: header = label verbatim; required = red fill + comment; `__meta` hidden sheet (code, version); "Petunjuk" sheet in Indonesian | Detector matches labels exactly; client-facing guidance per spec |
| 2026-11-30 | Mapping detector: exact label 1.0 > normalized label 0.97 > key/synonym 0.95 > fuzzy ≤0.9 (≥0.75); greedy 1:1; Debit+Kredit columns → derived amount/direction; ambiguous numbers default to ID locale | Deterministic, explainable suggestions; ID bank formats first |
| 2026-11-30 | Transformer uses Decimal; canonical number string dot-decimal (`1500000.0`); thousands groups must be 3 digits; both debit & credit non-zero → debit wins | Exact money parsing; no silent "1.5"→15 |
| 2026-11-30 | Validator: blank = null; issues ordered by check then row; unique compares typed values; balance_continuity tolerance 0.01; unknown rule keys/kinds raise (API rejects with 400) | Precise, reproducible feedback; typos caught at template creation |
| 2026-11-30 | Audit test defaults (all runnable with `{}`): fuzzy threshold 90; aging as_of = max date in data; outliers IQR k=1.5; sampling n=25 seed=42; MUS interval=total/n; gaps_dates per day; join_match second dataset via `params.other_rows` (worker doesn't feed it yet) | Repeatable runs without wall-clock or hidden randomness |
| 2026-11-30 | Worker: atomic claim `queued→running` (+`audit.run` running log); integrity mismatch → run failed, no tests; failure re-raised so RQ records it; NaN/Inf in finding data → null; SimpleWorker on Windows | Idempotent under retries; jsonb rejects NaN |
| 2026-11-30 | API: one DB connection per request (no pool); actor = `api-key:<tenant_id>`; enqueue after commit, Redis failure → run failed + 503; findings CSV `findings-<run_id>.csv` | Minimal deps; clear failure states |
| 2026-11-30 | Mapping confirm commits in its own transaction before transform/validate/ingest; stored file re-hashed (must equal `file_sha256`) before reading; failures logged as `validation.run {status: failed}`; pre-check rejections logged as `mapping.confirm {status: rejected}` | Integrity review: decision must be durable + every failure in the audit trail |
| 2026-11-30 | Migration 0002: insert-only triggers on templates/fields/mapping/validation_results/findings; write-once integrity columns on uploads/audit_runs | Hashes and confirmed decisions cannot be rewritten by SQL |
| 2026-11-30 | Web: Next 16 + Tailwind (create-next-app defaults), no UI/chart libs, English UI, system fonts (offline build), vitest for pure helpers | Minimal deps; Docker build needs no network for fonts |
| 2026-11-30 | Host ports configurable: API `${API_HOST_PORT:-8000}`, web `${WEB_HOST_PORT:-3100}` | Port 3000 is taken on the dev machine by another project |
| 2026-11-30 | `make smoke` = compose up --wait + `scripts/smoke.py` (stdlib) + psql counts; sample `scripts/fixtures/mutasi_rekening.csv` (40 rows, TRX-000112 duplicated, TRX-000125 missing) | Repeatable E2E proof with known expected findings |
| 2026-11-30 | Scope next: Journal Entry testing (GL + TB) end-to-end first; then in-app auditor work (JE-4/5/6, sign-off); then fixed assets / AR / AP / inventory | Target output = KKP Uji Jurnal (`docs/sample data/`), the most common audit-analytics deliverable |
| 2026-11-30 | New `engagements` entity (client, period, balance date, overall materiality, PM, screening params); uploads & runs belong to an engagement | K2/K9 and the JE-0 memo need period + materiality |
| 2026-11-30 | K1–K10 screening params configurable per engagement, defaults from the sample KKP; K10 = auditor-defined Dr/Cr account-prefix pair rules (deterministic, no LLM) | Rule #5; repeatable screening |
| 2026-11-30 | Phase 1: manual parts (attribute tests A–E, findings register, sign-off) are filled in the exported Excel KKP; in-app in phase 2 | Ship analytics first |
| 2026-11-30 | Charts = hand-written SVG components, still no chart library | Keeps the "no UI/chart libs" decision |
| 2026-11-30 | UI language switched to Bahasa Indonesia (supersedes "English UI") | Users are Indonesian auditors; KKP terminology |
| 2026-11-30 | Fixtures: fictitious GL/TB derived from the PT Maju Bersama sample (same anomalies, numbers must match the KKP) + a large generated GL for perf | Known expected results for tests & smoke |
| 2026-11-30 | Auxiliary datasets per test (`register(datasets=[...])`, `audit_runs.datasets` pinned by hash at enqueue, worker re-verifies each) | Rollforward needs GL + TB in one repeatable run; also unblocks join_match (TODO #4) |
| 2026-11-30 | GL run in an engagement auto-uses the latest ingested TB and adds `tb_rollforward`; K2 default window = period_end −3 / +15 days | Matches the sample KKP (28 Dec – 15 Jan); zero-config for the common case |
| 2026-11-30 | Test summaries are findings with `data.kind = "summary"` (detail rows `kind = journal/rollforward/unbalanced_journal`) | No schema change; dashboard reads one finding per test |
| 2026-11-30 | KKP export generated on demand from persisted findings + re-verified GL dataset; logged `report.export` with workbook sha256 | Workbook always reproducible from the audited run |
| 2026-11-30 | Phase 2 working paper = one insert-only table `wp_entries` (kind memo/je_test/topside/finding/signoff), latest version per ref is current; delete = new version with `deleted: true` | Full edit history for review, same append-only guarantee as raw data |
| 2026-11-30 | JE-4 rows store a server-side snapshot of the journal from the latest run; only screened journals can be tested | Tested population is provably the screened one, not client input |
| 2026-11-30 | Sign-off stores a hash of the current entry versions + latest run; later changes mark it stale | Reviewer sign-off must refer to a fixed state (audit-grade review trail) |
| 2026-11-30 | Entry author = name typed by the user (remembered per browser) until real user auth (TODO #2) | No auth system yet; audit_log still records the API-key actor |
| 2026-12-03 | Client files are read as received: a layout (sheet, header row, skip rules, fill-down) is detected, human-correctable until ingestion, stored in `uploads.layout` and logged with the excluded row numbers | Testing with a real GL needed 7 uploads and manual row deletion; editing client files breaks the file hash evidence |
| 2026-12-03 | One generic layout detector instead of one parser per client format; mapping profiles keep remembering column choices | New formats need no code |
| 2026-12-03 | GL without No Jurnal: `journal_no` stays required; auditor picks a `journal_key` rule (date+description, or balance run); derived numbers are `AUTO-…` and flagged in validation, dashboard and KKP | Tests need a journal key, but a derived one must never look like client data |
| 2026-12-03 | Uploads with `layout` NULL keep the old reader behaviour | Already ingested datasets stay reproducible |
| 2026-12-03 | `journal_key` method `group_match`: merge same-date groups that offset each other, numbered `AUTO-M…`; never across dates | Real GL words debit and credit sides differently (payroll, loans); cross-date differences are cut-off findings and must stay visible |
| 2026-12-03 | K1/K3/K8 whose source/user column is entirely empty are reported "tidak dapat diuji" (`criteria[].untestable`), never as 0 | A zero reads as "tested, nothing found" in the KKP |
| 2026-12-03 | Upload page disables tests that cannot say anything about the data (GL: duplicates, gaps on AUTO numbers; join_match; rollforward without TB); API unchanged | 14k meaningless warnings and false comfort in the first real run |
| 2026-12-03 | PT AHB is audited from the GL only for now; missing TB is stated as a limitation in dashboard and KKP JE-2 | Client has not provided a TB |
| 2026-12-03 | Contra-account anomalies = pairs rare in the client's own GL (≤3 journals and ≤5% of both accounts' journals) + a fixed rule matrix on auditor-set account categories; no LLM | K10 only finds pairs the auditor thought of; frequency alone misses repeated wrong pairs |
| 2026-12-03 | They count as new criterion K11 (K10 keeps its meaning) and towards JE-4 priority; off in engine defaults, on per engagement | User choice; KKP exports of older runs must not change |
| 2026-12-03 | Journals with several accounts on both sides: all combinations kept, marked uncertain, proportional amounts; a rule hit on an uncertain pair is listed but does not trigger K11 | No journal left out, yet combined sales entries must not flood K11 |
| 2026-12-03 | Dashboard section + KKP sheet JE-3B: anomaly list and explorer of all counterparts of one account | Auditor needs both the flags and the full picture |
| 2026-12-03 | `gl_running_balance` + template `general-ledger` v2 (optional `balance` = Saldo Akhir, default test); v1 stays for existing uploads | Client gives GL only: internal consistency is the best available completeness evidence, always labelled "bukan pengganti TB" |
| 2026-12-03 | Opening balance is derived from the first line, not read from the excluded "Saldo Awal" rows; accounts are chained by name, number/name conflicts reported separately | Datasets hold transactions only; in the AHB GL 83 lines of PPh 21 carry the number of Hutang Usaha |
| 2026-12-03 | API/worker Dockerfiles keep uv downloads in a BuildKit cache mount; `.dockerignore` excludes nested `.venv`/`node_modules`/caches | Every code change re-downloaded ~90 MB; a dropped connection failed the whole build |
| 2026-12-03 | PDF upload = data source read deterministically from text positions (pdfplumber, MIT); scans rejected, no OCR; totals always shown as a validation warning | User request; OCR/LLM would put an unauditable step in the data path |
| 2026-12-03 | `results.xlsx` = flat export of all findings, next to the KKP working paper | User wants results to filter/pivot; the KKP layout stays fixed |
| 2026-12-03 | Dashboard redesign: navy hero, tabs, attention list, heatmap criteria × month, one filter row driving all charts; still hand-written SVG/HTML, no chart/UI library | User asked for a modern, interactive, premium look |
| 2026-12-07 | Account categories for K11 are suggested by a deterministic keyword dictionary (Indonesian + English) and the account number, then confirmed by the auditor per account; no LLM | Rule #4/#5; account names are client data and stay local |
| 2026-12-07 | A confirmed account map is reused as the suggestion for the next engagement of the same client | Clients keep their chart of accounts across years |
| 2026-12-07 | Contra-rule matrix = fixed Indonesian standard (`id-1`, revenue vs expense flagged both ways); rules can be switched off per engagement only with a reason that is logged and printed in JE-3 | Comparable results across engagements, room for client-specific business |
| 2026-12-07 | Rule sets are versioned (`contra_rule_set`): engine default stays `v1` so older runs re-export identically; engagements use `id-1` | KKP exports are recomputed from stored run params |
| 2026-12-07 | `account_map`, `disabled_rules`, `contra_rule_set` can only be set through the logged confirm endpoint (not engagement PATCH, not run overrides) | Rule #4: no unconfirmed mapping can reach a run |
| 2026-12-07 | Engagements with old prefix categories and no confirmed map keep rule set `v1`; rule set `id-1` is frozen (changes = new set) | No silent change of K11 behaviour; repeatable reruns |
| 2026-12-07 | The API rejects a derived-journal option that balances clearly worse than the suggested one (`unbalanced > 2 × suggested + 10`) unless `accept_poor_journal`; `mapping.confirm` logs the chosen option vs the suggested | A reused profile carried `balance_run` onto a per-account GL (8,024 of 8,063 journals unbalanced); the UI guard alone was bypassed by a stale image and left no trace in the log |
| 2026-12-07 | Roadmap `docs/ROADMAP.md` approved: target = KAP (external audit); order F → A → B → C → D; practice admin (proposal/contract/invoice/timesheet) out of scope | Analytics stays the moat; add only the working-paper layer needed to finish a cycle |
| 2026-12-07 | ATLAS export (D3) deferred until a current ATLAS workbook is available | Cell mapping cannot be built without the file |
| 2026-12-07 | Auth = email + password in-app (SSO later); passwords hashed with stdlib scrypt; opaque session token (sha256 stored in `user_sessions`, 12 h, revocable) instead of JWT | No new dependency; logout/deactivation take effect immediately |
| 2026-12-07 | Roles `staff, senior, manager, partner, admin`; only admin manages users; a seeded admin per demo tenant (`SEED_ADMIN_EMAIL`/`SEED_ADMIN_PASSWORD`) | Sign-off levels (A1) need roles; first login needs a user |
| 2026-12-07 | `X-API-Key` stays for scripts/smoke (actor `api-key:<tenant>`); the web proxy stops injecting it and forwards the user's session cookie as `Authorization: Bearer` | Browser access always tied to a person |
| 2026-12-07 | For a logged-in user, `author` / `confirmed_by` is the user's name set by the server (typed value ignored); API-key callers must still send it | Sign-offs and confirmations are authenticated |
| 2026-12-07 | F1 split: F1a users/login/actor now; F1b engagement membership next | Membership touches every engagement-scoped loader |
| 2026-12-07 | Engagement visibility: non-admin users see only engagements they are a member of; uploads/runs without an engagement stay tenant-wide; admin + API key see all; non-members get 404 (not 403) | KAP independence/confidentiality per engagement; 404 does not reveal that an engagement exists |
| 2026-12-07 | Team managed by admin or a manager/partner on the team; creator auto-member; removal = `removed_at` (history kept); engagements created before F1b have no members → only admins see them until a team is set | Least privilege; no backfill guesswork |
