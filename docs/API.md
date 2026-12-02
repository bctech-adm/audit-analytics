# API contract (frozen for Phase 1/2)

FastAPI service `apps/api`, port 8000. JSON unless noted. Times are ISO-8601 UTC. IDs are UUID strings.
web, worker and the smoke script are built against this file — change it only together with all consumers.

## Auth
Every route except `GET /health` requires header `X-API-Key: <key>`.
Key → tenant via `tenants.api_key_hash` (sha256). Missing/unknown key → `401 {"detail": "invalid api key"}`.
A demo tenant is seeded on startup with key `$SEED_API_KEY` (default `dev-api-key`).
All data is tenant-scoped: another tenant's id → `404`. Global templates (`tenant_id NULL`) are visible to all.

## Errors
FastAPI default: `{"detail": "<message>"}` with 400 (bad input), 401, 404, 409 (wrong status for the action), 422 (schema).

## Upload status machine
`uploaded → mapping → validating → ingested → processing → done | failed`
- `POST /uploads` → `uploaded`.
- `POST /uploads/{id}/mapping` → `mapping` → `validating` → `ingested` (no validation errors) **or** back to `mapping` (errors; client fixes mapping or re-uploads). Allowed only when status ∈ {uploaded, mapping}; else 409.
- `POST /uploads/{id}/audit` → upload `processing`; worker sets `done` / `failed` when the run ends. Allowed when status ∈ {ingested, done, failed-after-ingest (dataset_sha256 set)}; else 409. Re-running is allowed (new run).

## Routes

### `GET /health` → 200 `{"status": "ok"}`

### `GET /tests` → 200
`[{"code": "benford", "required_roles": ["amount"]}, ...]` — from the engine registry (`all_tests()`, `required_roles()`).

### `GET /templates` → 200
`[TemplateSummary]` = `{id, code, version, name, description, field_count}` (global + own tenant).

### `GET /templates/{id}` → 200 `Template`
```json
{"id": "...", "code": "bank-statement", "version": 1, "name": "...", "description": "...",
 "roles": {"date": "transaction_date", "id": "doc_no", "amount": "amount"},
 "default_tests": ["duplicates", "benford", "gaps"],
 "cross_rules": [{"kind": "balance_continuity", "...": "..."}],
 "fields": [{"key": "transaction_date", "label": "Tanggal Transaksi", "data_type": "date",
             "required": true, "unique": false, "rules": {}, "guidance": "...", "example": "2026-01-31"}]}
```

### `POST /templates` → 201 `Template`
Body `TemplateIn` = the Template shape without `id` (`version` default 1; `fields` order = display order).
Validation: unique field keys; `data_type` ∈ date|number|currency|text|bool; every `roles` value is a field key; every `default_tests` code exists. `(code, version)` taken → 409.
Writes audit_log `template.create`.

### `GET /templates/{id}/excel` → 200 xlsx
`Content-Type: application/vnd.openxmlformats-officedocument.spreadsheetml.sheet`,
`Content-Disposition: attachment; filename="<code>-v<version>.xlsx"`. Built by `templates.generator.generate_xlsx`.

### `POST /uploads` → 201 `Upload`
`multipart/form-data`: `file` (.csv or .xlsx, ≤ `MAX_UPLOAD_MB` default 50), `template_id`.
Server: stream file to immutable storage `$UPLOAD_DIR/<upload_id>/<sha256>.<ext>` (write-once, `0o444`),
SHA-256 of original bytes, `mapping.layout.detect_layout` + `apply_layout`, `templates.generator.read_marker` → `source_kind`
(`template` if marker matches the chosen template code, else `raw`), `source_signature`, detector suggestions,
and the latest saved `mapping_profile` for (tenant, template, signature) if any.
Writes audit_log `upload.create` (params: filename, size, template_id; result: file_sha256, source_kind, row_count_raw, headers, layout).

### `GET /uploads` → 200 `[UploadSummary]`
`{id, filename, template_id, source_kind, status, file_sha256, dataset_sha256, row_count, created_at}` newest first.

### `GET /uploads/{id}` → 200 `Upload`
```json
{"id": "...", "filename": "mutasi.csv", "template_id": "...", "source_kind": "raw",
 "status": "uploaded", "file_sha256": "...", "file_size": 1234, "dataset_sha256": null,
 "row_count": null, "error": null, "created_at": "...", "updated_at": "...",
 "headers": ["Tanggal", "Keterangan", "Debit", "Kredit", "Saldo"],
 "sample_rows": [{"Tanggal": "02/01/2026", "...": "..."}],
 "suggestions": [{"source_column": "Tanggal", "target_field": "transaction_date",
                  "confidence": 0.95, "transform": {"kind": "date", "format": "%d/%m/%Y"}}],
 "profile": null,
 "mapping": null,
 "validation": null}
```
- `sample_rows`: first 20 raw rows (`{header: string|null}`), re-read from the stored file.
- `profile`: `{id, confirmed_by, created_at, rules: [MappingRule]}` of the latest profile matching the signature that led to an ingested dataset, else null.
- `mapping`: the confirmed profile used by this upload (same shape) once confirmed, else null.
- `validation`: latest `ValidationSummary` (below) or null.

- `layout`: how the file is read (docs/MAPPING.md), null for uploads from before layouts.
- `file_preview`: `{sheets, rows (first 40 raw rows), kept_rows, excluded: {count, by_reason, rows (max 200)}}`.
- `journal_options`: `[{method, rule: MappingRule, journals, merged, unbalanced, unbalanced_lines}]`, best first; only while
  the mapping is open and the file lacks (some) journal numbers.

### `POST /uploads/{id}/layout` → 200 `Upload`
Body `{sheet, header_row?, skip?, fill_down?}`; omitted `header_row`/`skip` are detected. Status ∈ {uploaded, mapping},
else 409; a layout that does not fit the file → 400. Resets the mapping (status `uploaded`). Logs `layout.update`.

### `POST /uploads/{id}/mapping` → 200 `MappingResult`
Body:
```json
{"rules": [{"source_column": "Tanggal", "target_field": "transaction_date",
            "transform": {"kind": "date", "format": "%d/%m/%Y"}}],
 "confirmed_by": "auditor@example.com"}
```
`MappingRule` = `{source_column: string|null, target_field: string, transform: object}` (kinds: see Engine interfaces).
Server, in order (each step logged). Rules failing the pre-check → 400 + audit_log `mapping.confirm` {status: rejected}.
Step 1 commits on its own (the confirmed decision is durable); steps 2–3 run in a second transaction. If they fail,
audit_log `validation.run` {status: failed, error} is written, status returns to `mapping`, and the call answers 400
(transform rejected the rules) or 500 (integrity: stored file no longer matches `file_sha256`).
1. Persist a new `mapping_profile` + `mapping_rules` (confirmed decision) → audit_log `mapping.confirm` (params: rules, confirmed_by; result: profile_id). Set `uploads.mapping_profile_id`.
2. Re-hash the stored file (must equal `file_sha256`) → re-read it → `mapping.transformer.transform` → `validation.validator.validate(df, fields, cross_rules)`; store all issues in `validation_results` (new `attempt`) → audit_log `validation.run` (result: counts per severity).
3. If **no errors**: `validator.coerce` → rows → `raw_rows` (INSERT only) → `dataset_sha256 = integrity.hash_records(records)`, `row_count` → status `ingested` → audit_log `ingest` (result: row_count, dataset_sha256, file_sha256).
   If errors: status `mapping`, nothing ingested.
Response:
```json
{"status": "ingested", "mapping_profile_id": "...", "dataset_sha256": "...", "row_count": 42,
 "validation": {"attempt": 1, "errors": 0, "warnings": 1, "infos": 0,
                "issues": [{"row_index": 7, "field": "balance", "severity": "warning", "message": "..."}]}}
```
`issues` capped at 500 here; full list via `GET /uploads/{id}/validation`. Bad rule (unknown kind, missing column, unknown target) → 400.

### `GET /uploads/{id}/validation` → 200 `ValidationSummary` (latest attempt, all issues) or 404 if never validated.

### `GET /uploads/{id}/rows?offset=0&limit=100&row_index=3,7` → 200
`{"total": 42, "rows": [{"row_index": 0, "data": {"transaction_date": "2026-01-02", "amount": 1500000.0, ...}}]}`
Read-only view of `raw_rows` (row_index filter overrides paging; limit ≤ 1000). For drill-down.

### `POST /uploads/{id}/audit` → 202 `{"run_id": "...", "status": "queued"}`
Body (all optional): `{"test_codes": ["duplicates","benford","gaps"], "params": {"benford": {"mad_threshold": 0.015}}, "datasets": {"tb": "<upload id>"}}`.
Engagement GL uploads: `datasets.tb` defaults to the latest ingested `trial-balance` upload of the engagement; with a TB and default codes, `tb_rollforward` is added; with default codes `contra_accounts` is always added, using the K11 params of the run. `je_risk_screening` params = engagement-derived (window, PM) ← `screening_params` ← request. Test needing a dataset not supplied → 400; dataset not ingested → 409. Resolved params and pinned datasets are stored on the run.
Default `test_codes` = template `default_tests`. Unknown code → 400. Test needing a role the template lacks → 400.
Creates `audit_runs` (status `queued`, resolved `roles` = template roles, params), upload → `processing`,
enqueues RQ job `worker.jobs.run_audit_job(run_id)` on queue `audit`, audit_log `audit.enqueue`.

### `GET /runs?upload_id=<id>` → 200 `[RunSummary]` newest first
`{id, upload_id, status, test_codes, created_at, finished_at, finding_count}`.

### `GET /runs/{id}` → 200 `Run`
```json
{"id": "...", "upload_id": "...", "status": "done", "test_codes": ["duplicates"], "params": {},
 "roles": {"id": "doc_no"}, "dataset_sha256": "...", "error": null,
 "created_at": "...", "started_at": "...", "finished_at": "...",
 "summary": [{"test_code": "duplicates", "count": 2, "by_severity": {"warning": 2}}]}
```

### `GET /runs/{id}/findings?test_code=<code>` → 200 `[Finding]`
`{id, test_code, severity, summary, row_refs: [int], data: object, created_at}` ordered by id.

### `GET /runs/{id}/findings.csv` → 200 `text/csv`
Columns: `id,test_code,severity,summary,row_refs,data` (row_refs `;`-joined, data as JSON). For export.

### `GET /runs/{id}/kkp.xlsx` → 200 xlsx
KKP Uji Jurnal workbook (JE-0, JE-2, JE-3, JE-3B contra accounts, JE-4 prefilled with priority journals, JE-5, JE-6, Data_GL with K1–K11 flags, Legenda). Needs a `done` run with `je_risk_screening` (else 409); re-verifies the GL dataset hash; logged `report.export`.

### Engagements
- `POST /engagements` → 201 `{client_name, period_start, period_end, balance_date?, overall_materiality?, performance_materiality?, screening_params?}`; unknown screening keys → 400.
- `GET /engagements` → 200 list · `GET /engagements/{id}` → 200 (+ `effective_screening_params`) · `PATCH /engagements/{id}` → 200 (logged with before/after).
- `GET /engagements/{id}/overview` → 200 `{engagement, uploads[+template_code], runs, latest_run (latest done GL run), summaries: {test_code: summary finding}}` (dashboard).
- `POST /uploads` accepts optional form field `engagement_id`; `GET /uploads?engagement_id=`.

### Working paper (KKP JE-0/4/5/6 + sign-off)
- `POST /engagements/{id}/workpaper` → 201 `{kind, ref, data, author}` with kind ∈ `memo` (ref `je0`), `je_test` (ref = journal no; must be a flagged journal of the latest done GL run — the server stores a `snapshot` copied from that run), `topside` (ref e.g. `TS-01`), `finding` (ref auto-numbered when omitted), `signoff` (ref ∈ prepared/senior/manager/partner/eqr; server stores `state_hash`). Unknown fields / bad tick values → 400. `data.deleted = true` retires an entry. Logged `workpaper.<kind>`.
- `GET /engagements/{id}/workpaper` → 200 `{entries: {kind: [current versions]}, summary, state_hash, latest_run_id}`; je_test/topside carry `result` (Pengecualian / Memuaskan / Belum selesai), sign-offs carry `stale` (state changed after signing).
- `GET /engagements/{id}/workpaper/history?kind=&ref=` → 200 all versions, newest first.
- `GET /runs/{id}/kkp.xlsx` fills JE-0 memo + sign-offs, JE-4 attribute rows, JE-5 recon + rows, JE-6 from the current entries.

### `GET /audit-log?upload_id=<id>&run_id=<id>&limit=200` → 200 `[AuditLogEntry]`
`{id, action, actor, upload_id, run_id, params, result, created_at}` ordered by id, tenant-scoped.

## Worker job (RQ)
`worker.jobs.run_audit_job(run_id: str) -> str` on queue `audit` (Redis `$REDIS_URL`).
1. Atomically claim the run (`queued` → `running`, `started_at`) + audit_log `audit.run` {status: running}. Not queued → LookupError, untouched.
2. `SELECT row_index, data FROM raw_rows WHERE upload_id=… ORDER BY row_index` (read-only).
   Recompute `hash_records([data...])`; mismatch with `uploads.dataset_sha256` → run `failed` ("integrity check failed").
3. Build polars df: column `row_index` (Int64) + one column per template field typed by `data_type`
   (date → `pl.Date` from ISO string, number/currency → Float64, text → Utf8, bool → Boolean).
4. `audit_engine.run_audit(df, run.roles, run.test_codes, run.params)`.
5. INSERT `audit_findings` per finding; audit_log `audit.test` per test (params, finding count, duration_ms).
6. Run `done` (+`dataset_sha256`, `finished_at`), upload `done`, audit_log `audit.run` (result: status, totals).
   Any exception → run `failed` + `error`, upload `failed`, audit_log `audit.run` with the error. Returns run_id.

## Stored row format (`raw_rows.data`)
`{field_key: value}` for every template field: date → `"YYYY-MM-DD"`, number/currency → JSON number,
text → string, bool → bool, empty → `null`. `row_index` = 0-based data row position in the source file.
`dataset_sha256 = audit_engine.integrity.hashing.hash_records(records in row_index order)`.

## Engine interfaces (frozen; implemented in `apps/engine`)
| Function | Contract |
|---|---|
| `mapping.reader.read_table(path) -> pl.DataFrame` | csv/xlsx → all-Utf8 df (see docstring) |
| `mapping.reader.source_signature(headers) -> str` | sha256 of normalized header set |
| `mapping.detector.suggest(headers, sample_rows, fields) -> list[Suggestion]` | `Suggestion(source_column, target_field, confidence, transform)` |
| `mapping.transformer.transform(df, rules) -> pl.DataFrame` | kinds: `rename`, `number`, `date`, `map`, `debit_credit_amount`, `debit_credit_direction`, `journal_key` → Utf8 canonical columns |
| `validation.validator.validate(df, fields: list[FieldDef], cross_rules) -> list[Issue]` | `Issue(row_index, field, severity, message)` |
| `validation.validator.coerce(df, fields) -> pl.DataFrame` | typed canonical df |
| `templates.generator.generate_xlsx(template, fields, out_path) -> Path` | Data + Petunjuk + hidden `__meta` |
| `templates.generator.read_marker(path) -> (code, version) \| None` | |
| `integrity.hashing.hash_file(path)`, `hash_records(records)` | SHA-256 hex |
| `engine.run_audit(df, roles, test_codes, params) -> RunResult` | `tests.registry.all_tests()`, `required_roles(code)` |

## Config (env)
`DATABASE_URL`, `REDIS_URL`, `UPLOAD_DIR` (default `/data/uploads`), `SEED_API_KEY` (default `dev-api-key`),
`MAX_UPLOAD_MB` (default 50), `DB_DIR` (migrations/seed root; default repo `db/`).
web: `API_URL` (server-side, e.g. `http://api:8000`), `API_KEY` (server-side; injected by the web proxy).
