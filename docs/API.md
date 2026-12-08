# API contract (frozen for Phase 1/2)

FastAPI service `apps/api`, port 8000. JSON unless noted. Times are ISO-8601 UTC. IDs are UUID strings.
web, worker and the smoke script are built against this file — change it only together with all consumers.

## Auth
Every route except `GET /health` and `POST /auth/login` requires one of:
- `Authorization: Bearer <token>` — a logged-in user (token from `POST /auth/login`, 12 h, revoked on logout, password reset or deactivation). Actor in `audit_log` = `user:<id>`. Expired/unknown → `401 {"detail": "session expired"}`.
- `X-API-Key: <key>` — scripts/smoke. Key → tenant via `tenants.api_key_hash` (sha256). Actor = `api-key:<tenant>`. Unknown → `401 {"detail": "invalid api key"}`.

A demo tenant is seeded on startup with key `$SEED_API_KEY` (default `dev-api-key`) and, while it has no users, an admin `$SEED_ADMIN_EMAIL` / `$SEED_ADMIN_PASSWORD` (defaults `admin@demo.local` / `admin12345`).
`author` (workpaper) and `confirmed_by` (mapping, account map) are taken from the logged-in user; the body value is ignored. API-key callers must send them (blank → 400).
The web never holds a key: `/api/session` stores the token in an httpOnly cookie and the proxy forwards it as Bearer.

### Users
| Method | Path | Who | Notes |
|---|---|---|---|
| POST | `/auth/login` | anyone | `{email, password}` → `{token, expires_at, user}`; every attempt logged `auth.login` (ok/failed) |
| POST | `/auth/logout` | user | revokes the current token |
| GET | `/auth/me` | user | `{id, name, role, tenant}`; API key → 401 |
| POST | `/auth/password` | user | `{current_password, new_password}` (min 8) |
| GET | `/users` | admin / API key | users of the tenant (no password hash) |
| POST | `/users` | admin / API key | `{email, name, role, password}`; duplicate email → 409 |
| PATCH | `/users/{id}` | admin / API key | any of `name, role, active, password`; admin cannot deactivate/demote self (400); deactivation/password reset revokes sessions |

| GET | `/users/directory` | user | active colleagues `{id, name, role}` (no email) for picking a team |

Roles: `staff, senior, manager, partner, admin`. Users are never deleted (trigger), only deactivated.

### Engagement team
Non-admin users see only engagements they are a member of; everything under such an engagement (uploads, runs, findings, exports, workpaper, account map) answers `404` to non-members, and lists leave it out. Uploads/runs without an engagement stay visible to the whole tenant. Admins and the API key see all. A non-admin must filter `GET /audit-log` by `upload_id` or `run_id` (else 403).
| Method | Path | Who | Notes |
|---|---|---|---|
| GET | `/engagements/{id}/members` | members | `[{id, name, role, active, added_at, added_by}]` |
| PUT | `/engagements/{id}/members` | admin / API key, or manager/partner on the team | `{user_ids}` replaces the team (active users of the tenant only, else 400); non-admins cannot remove themselves (400); logged `engagement.members` with added/removed |

The creator of an engagement becomes its first member.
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
`multipart/form-data`: `file` (.csv, .xlsx or text .pdf, ≤ `MAX_UPLOAD_MB` default 50), `template_id`.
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

### `GET /runs/{id}/results.xlsx` → 200 xlsx
All findings of a `done` run (else 409) as flat, filterable tables: Ringkasan, Kriteria, one sheet per kind of result,
GL lines of the flagged journals. Re-verifies the dataset hash; logged `report.export` {format: results.xlsx}.

### `POST /uploads/{id}/layout` → 200 `Upload`
Body `{sheet, header_row?, skip?, fill_down?}`; omitted `header_row`/`skip` are detected. Status ∈ {uploaded, mapping},
else 409; a layout that does not fit the file → 400. Resets the mapping (status `uploaded`). Logs `layout.update`.

### `POST /uploads/{id}/mapping` → 200 `MappingResult`
Body:
```json
{"rules": [{"source_column": "Tanggal", "target_field": "transaction_date",
            "transform": {"kind": "date", "format": "%d/%m/%Y"}}],
 "confirmed_by": "auditor@example.com", "accept_poor_journal": false}
```
`MappingRule` = `{source_column: string|null, target_field: string, transform: object}` (kinds: see Engine interfaces).
A `journal_key` rule for `journal_no` is compared with `journal_options` (`journal_options.journal_choice`). If it leaves
clearly more journals unbalanced than the suggested option (`unbalanced > 2 × suggested + 10`), the pre-check rejects it
unless `accept_poor_journal: true` (the auditor read the warning).
Server, in order (each step logged). Rules failing the pre-check → 400 + audit_log `mapping.confirm` {status: rejected}.
Step 1 commits on its own (the confirmed decision is durable); steps 2–3 run in a second transaction. If they fail,
audit_log `validation.run` {status: failed, error} is written, status returns to `mapping`, and the call answers 400
(transform rejected the rules) or 500 (integrity: stored file no longer matches `file_sha256`).
1. Persist a new `mapping_profile` + `mapping_rules` (confirmed decision) → audit_log `mapping.confirm` (params: rules, confirmed_by, layout, journal = {method, matched, journals, unbalanced, unbalanced_lines, suggested_method, suggested_unbalanced, poor, accepted_poor} or null; result: profile_id). Set `uploads.mapping_profile_id`.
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
Engagement GL uploads: `datasets.tb` defaults to the latest ingested `trial-balance` upload of the engagement; with a TB and default codes, `tb_rollforward` is added; with default codes `contra_accounts` is always added, using the K11 params of the run. `je_risk_screening` params = engagement-derived (window, PM) ← `screening_params` ← request. Engagement `ar-open-items` uploads: `datasets.receipts` defaults to the latest ingested `cash-receipts` upload; with it and default codes, `ar_subsequent_receipts` is added; `aging` / `ar_subsequent_receipts` get `as_of` = engagement balance date unless the request sets it. Engagement `ap-open-items` uploads: same with `datasets.payments` = latest `cash-disbursements` upload, `ap_unrecorded_liabilities` added and `as_of` pinned for `aging` / `ap_unrecorded_liabilities`. Engagement `fixed-asset-register` uploads: `fa_depreciation_recalc` / `fa_additions_disposals` get `period_start` = engagement period start and `as_of` = balance date unless the request sets them. Resolved params that cannot be valid (`period_start` after `as_of`, unknown `first_month`, `ap_unrecorded_liabilities` `window_days` ≤ 0 or `window_end` on/before `as_of`) → 400 before the run is queued. Test needing a dataset not supplied → 400; dataset not ingested → 409. Resolved params and pinned datasets are stored on the run.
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
- `GET /engagements/{id}/overview` → 200 `{engagement, uploads[+template_code], runs, latest_run (latest done GL run), summaries: {test_code: summary finding}, risks: {total, unanswered: [ref]}}` (dashboard; C3 risks without a response are flagged).
- `POST /uploads` accepts optional form field `engagement_id`; `GET /uploads?engagement_id=`.

### Account map (K11 rule set id-1, FS lines set sak-1)
- `GET /engagements/{id}/account-map` → 200 `{engagement_id, gl_upload_id, tb_upload_id, accounts: [{account, name, journals, debit, credit, confirmed, suggestion: {category, confidence, source, reason}, fs_confirmed, fs_suggestion: {fs_line, confidence, source, reason}}], categories: [{key, label, group}], fs_line_set, fs_lines: [{key, label, section}], rules: [{debit, credit, reason, enabled, disabled_reason}], previous_engagement}`. Accounts come from the latest ingested GL of the engagement, plus TB accounts without GL activity, plus confirmed accounts missing from both.
- `PUT /engagements/{id}/account-map` `{account_map: {account: category}, disabled_rules: [{debit, credit, reason}], fs_map?: {account: fs_line}, confirmed_by}` → 200 same shape. Stored in `screening_params` (`contra_rule_set` = `id-1`) and `engagements.fs_grouping` (`{fs_line_set, fs_map}`; `fs_map` omitted = unchanged, unknown line → 400), logged `account_map.confirm` (GL upload + dataset SHA-256, previous engagement, and per account the old/new category with the suggestion shown). Unknown category, non-standard rule or empty reason → 400; blank `confirmed_by` → 422.
- `contra_rule_set`, `account_map`, `disabled_rules` change only here: a `PATCH /engagements/{id}` that changes them, or run params (`je_risk_screening` / `contra_accounts`) that contain them → 400.
- `previous_engagement` = same client with a confirmed map: the latest earlier period, else the nearest later one.

### Working paper (KKP JE-0/4/5/6 + sign-off)
- `POST /engagements/{id}/workpaper` → 201 `{kind, ref, data, author}` with kind ∈ `memo` (ref `je0`; `data` = `{risk_ref, scope, conclusion, system, extraction, analytics_tool, approach, profit_per_tb, topside_net, profit_per_fs}`), `je1` (ref = aspect `1`…`13`, else 400; `data` = `{description, evidence ∈ Inquiry/Inspeksi/Observasi/Kombinasi, interviewee, weakness ∈ Ya/Tidak, wp_ref}`), `je_test` (ref = journal no; must be a flagged journal of the latest done GL run — the server stores a `snapshot` copied from that run), `topside` (ref e.g. `TS-01`), `finding` (ref auto-numbered when omitted), `signoff` (ref ∈ prepared/senior/manager/partner/eqr, `data` = `{}`; logged-in users only (API key → 403); min role per ref staff/senior/manager/partner/partner, admin never signs (403); reviewed (senior/manager) needs a fresh `prepared`, approved (partner/eqr) also a fresh reviewed, and one user may hold only one fresh column (409); server stores `name`, `date`, `level`, `role`, `user_id`, `state_hash`; approved is also refused (409) while any review note is not closed), `review_note` (`data` = `{target_ref ∈ je0/je1/je4/je5/je6/paraf, text, status ∈ open/answered/closed}`; logged-in users only (API key → 403); no ref = new note, auto-numbered, must be `open`; with ref = reply on that note (unknown ref → 404), the server keeps the note's `target_ref` and stores `opened_by`; closing, reopening or writing on a closed note only by the opener or a manager/partner (403)), `adjustment` (`data` = `{type ∈ AJE/RJE/PAJE, lines: [{account, debit, credit}], reason, finding_ref}`; no ref = new, numbered per type (`AJE-1`, `RJE-1`, `PAJE-1`, never reused); with ref = new version (unknown → 404, type change → 400); ≥ 2 lines, one positive side per line, total debit = credit (400); every account must be in the latest ingested TB (400), no TB → 409; `finding_ref` must be a current finding (400); server stores `tb_upload_id`), A3 `tickmark` (ref = target `kind:ref`, kind ∈ je_test/topside/finding/fs_line/adjustment, never a raw GL line; `data` = `{symbols: [..], note}`; target must be a current entry or a sak-1 FS line (400), every symbol must be in the engagement legend (400), ≥ 1 symbol unless `deleted`), `tickmark_legend` (ref = symbol, ≤ 8 chars; `data` = `{meaning}` adds or re-words a symbol, `{deleted: true}` removes one, also a built-in default; unknown symbol → 404, still used by a current mark → 409), `xref` (`data` = `{from_ref, to_ref}` targets as above; no ref = new, auto-numbered; both ends must exist (400), self-link 400, same pair again 409; with ref = new version, unknown → 404). Unknown fields / bad tick values → 400. `data.deleted = true` retires an entry. Logged `workpaper.<kind>`.
- `GET /engagements/{id}/adjusted-tb` → `{tb_upload_id, tb_dataset_sha256, rows: [{account, name, unadjusted, aje, rje, adjusted, paje}], totals, entries_on_other_tb}`; computed on demand from the latest ingested TB (closing, Dr +/Cr −) + current AJE/RJE; PAJE listed, never posted; `entries_on_other_tb` = refs made against an older TB upload.
- `GET /engagements/{id}/lead-sheets` → `{lines: [{code, name, section, accounts: [{account, name, py, unadjusted, aje, rje, audited, paje, refs}], totals}], unmapped, totals, tb_upload_id, tb_dataset_sha256, fs_line_set, entry_refs, entries_on_other_tb}`; lines in `sak-1` chart order from the confirmed `fs_map`; `py` = TB opening balance; accounts without a confirmed line stay in `unmapped`; 409 without a TB.
- `GET /engagements/{id}/lead-sheets.xlsx` → KKP lead schedule (LS-0 summary + provenance, LS-n per line, "Belum dipetakan"); TB dataset re-hashed first (409 on mismatch); logged `report.export` (`format=lead_sheets.xlsx`, workbook sha256, TB dataset sha256).
- `GET /engagements/{id}/analytical-review?k=1&pct=10` → `{lines: [{code, name, section, current, py, change, change_pct, threshold, flagged, py_source, accounts}], unmapped, ratios: [{code, name, current, py}], flagged_count, params: {pm, k, pct, days, py_source}, tb_upload_id, tb_dataset_sha256, py_upload_id, py_dataset_sha256, entry_refs}`; `current` = audited (TB + AJE + RJE); PY = closing of the latest `trial-balance-py` upload, else TB opening for balance-sheet lines and `null` for P&L lines; flagged when \|change\| > max(PM × k, \|PY\| × pct %); 409 without a TB, 400 on k < 0 or pct outside 0–1000.
- `GET /engagements/{id}/analytical-review.xlsx?k=1&pct=10` → KKP analytical review (AR-0 summary + provenance + ratios, AR-1 fluctuation per FS line + accounts with empty management-explanation column); TB and PY datasets re-hashed first (409 on mismatch); logged `report.export` (`format=analytical_review.xlsx`, k/pct params, workbook sha256, TB + PY dataset sha256, flagged count).
- `GET /engagements/{id}/materiality` → C2 `{tb: {values: {revenue, total_assets, profit_before_tax, equity}, unmapped_accounts, fs_map_confirmed, tb_upload_id, tb_dataset_sha256} | null, benchmarks: [{code, name, typical: [lo, hi]}], pm_range, trivial_range, engagement: {om, pm}, current: wp entry | null, in_sync}`; benchmarks from the latest TB closing (unadjusted) via the confirmed FS map (revenue = -pendapatan, total assets = both asset sections, PBT = -(P&L excl. beban_pajak), equity = -(Ekuitas + P&L)); `in_sync` false when OM/PM were patched after the calculation was saved.
- `PUT /engagements/{id}/materiality` `{benchmark, pct, pm_pct, trivial_pct, rationale, author?}` → recomputes from the re-hashed TB (409 no TB / FS lines not confirmed / hash mismatch; 400 bad % or benchmark <= 0; 422 empty rationale), inserts wp entry `kind=materiality ref=c2` (input + basis, om, pm, trivial, outside_typical, benchmarks, unmapped_accounts, TB id + sha256), sets engagement OM/PM, logs `workpaper.materiality` with `before`/`after` OM/PM; returns the GET body. Not writable through `POST /workpaper`.
- `GET /engagements/{id}/checklist` → C1 `{version, stage, stages: [{code, label}], gated_stage: "reporting", items: [{code, stage, text, sa, required, status: open|done|na, note, entry: wp entry | null}], open_required: [code]}`; fixed SA-based list from `audit_engine.checklists` (version `sa-2026.1`); `open_required` = required items of the stages before reporting not done/N/A.
- `PUT /engagements/{id}/checklist/{code}` `{status, note, author?}` → inserts wp entry `kind=checklist ref=code` (`{status, note, version}`), logs `workpaper.checklist` with the previous data as `before`; 404 unknown code, 400 N/A without a note; returns the GET body. Excluded from the sign-off `state_hash`; not writable through `POST /workpaper`.
- `PUT /engagements/{id}/stage` `{stage, override_reason?}` → moves forward or back; moving to `reporting` with `open_required` items → 409 unless `override_reason` is non-empty; 400 unknown/same stage or `archived` (C5 only); 409 when already archived; logs `engagement.stage` (`before`, `after`, `open_required`, `overridden`, `checklist_version`, reason in params); returns the checklist body. `stage` is not patchable via `PATCH /engagements/{id}`.
- `GET /engagements/{id}/risks` → C3 `{rows: [{ref, fs_line, fs_line_label, assertion, assertion_label, description, inherent, control, significant, fraud, response_refs, responses: [{kind, ref, result}], answered, entry_id, author, created_at}], total, significant, fraud, unanswered: [ref], options: {fs_lines, assertions, levels, kkp_refs, tests, runs}}`. `fs_line` "" = FS-level risk. A response is `{kind: test|run|kkp, ref}`; `result` = `{run_id, status, findings (non-summary), summary}` — for a test the latest **done** run of the engagement that ran it, for a run that run (all tests); `null` for KKP refs or a test never run.
- `POST /engagements/{id}/risks` `{ref?, fs_line, assertion, description, inherent, control, significant, fraud, response_refs, deleted?, author?}` → 201 `{ref, ...GET body}`; no ref = new `R-n`, ref = new version (404 unknown); inserts wp entry `kind=risk`, logs `workpaper.risk` with `before`. 400: unknown FS line/assertion/test/KKP ref, FS-line risk without assertion, fraud without significant (SA 240), duplicate response, run not of this engagement. Excluded from the sign-off `state_hash`; not writable through `POST /workpaper`.
- `GET /engagements/{id}/risks.xlsx` → KKP risk register (RR-0 summary + entry ids, RR-1 risk → procedure → result, risks without response flagged); logs `report.export` (`format: risks.xlsx`, `entry_ids`, sha256, `unanswered`).
- `GET /engagements/{id}/index` → C4 working-paper index `{latest_run_id, rows: [{ref, title, status: not_started|in_progress|done, items, detail, evidence, open_notes, prepared, reviewed}]}`, one row per ref in KKP order (JE-0, JE-2, JE-2B, JE-3, JE-3B, JE-4, JE-5, JE-6, C2, LS, AR, AJE, SAD, RR, CL, EV). JE-2/2B/3/3B = done when the latest done GL run ran their tests; JE-4/5/6, AJE, RR, EV `items` = current entry counts (in progress while a test is incomplete, a finding open or a risk has no response); CL `items` = checklist size, detail `closed/total`; LS/AR/SAD = done when a TB is ingested. `open_notes` = review notes not closed, by target (`paraf` → JE-0); `evidence` by target (fs_line → LS; EV = all). `prepared`/`reviewed` = `{name, date, slot, stale}`: JE refs share the KKP Uji Jurnal sign-offs (reviewer = highest of eqr/partner/manager/senior); other refs: prepared = author of the latest entry, reviewed `null`. Read-only, not logged.
- `GET /portfolio` → C6 partner portfolio, one row per engagement the caller can see (same membership filter as `GET /engagements`): `{engagement_id, client_name, period_end, stage, report_date, locked_at, papers_total, papers_done, papers_in_progress, open_notes, signoff_level (0..3: prepared/reviewed/approved, fresh only, from the JE-0 index row), signoff_levels, days_to_report (report_date − today, null when unset)}`. Every count is an aggregate of that engagement's `GET /engagements/{id}/index` rows (pure `audit_engine.portfolio.summarize`). Read-only, not logged.
- `GET /engagements/{id}/lock` → C5 `{locked, locked_at, locked_by, archive_sha256, archive_size, blockers: [text]}`; blockers = not in `reporting`, any required checklist item (reporting stage included) not done/N/A, no partner sign-off on the KKP Uji Jurnal or a stale one, runs queued/running, already locked.
- `POST /engagements/{id}/lock` → permanent lock (no unlock). 403 unless the caller is a logged-in **partner**; 409 with the blockers joined. Builds the archive zip once: `results/Hasil-Uji-<run>.xlsx` per done run, `kkp/KKP-Uji-Jurnal.xlsx` (latest done run with je_risk_screening), `kkp/Lead-Schedule.xlsx` + `kkp/Analytical-Review.xlsx` (when a TB exists), `kkp/SAD.xlsx`, `kkp/Risk-Register.xlsx`, `evidence/<kind>-<ref>/<id>-<filename>` (re-hashed), `audit_log.json` (every log row of the engagement, its uploads and runs) and `manifest.json` (`format audit-archive/1`, engagement, sign-offs, state_hash, index, uploads/runs with their hashes, wp entry ids, evidence, `files: [{path, sha256, bytes}]`; verify with `audit_engine.archive.verify_bundle`). Each workbook export re-verifies its dataset (409 on mismatch) and is logged `report.export`. Stored write-once at `$UPLOAD_DIR/archives/<tenant>/<engagement>/<sha256>.zip`; under a row lock the blockers and the inputs (entries, evidence, uploads, done runs) are re-checked (409 "berubah" otherwise, bundle discarded), then stage → `archived`, lock columns set and `engagement.lock` logged (before/after, archive sha256/bytes, state_hash, file list). Returns the GET body.
- `GET /engagements/{id}/archive.zip` → the stored bundle (header `X-Archive-Sha256`), re-hashed first (409 when changed); 404 when not locked; logged `report.export` (`format: archive.zip`).
- After the lock, any write to the engagement (wp entries, evidence, uploads incl. ingest/mapping status, runs, engagement PATCH/stage) is refused by DB triggers with SQLSTATE `AA001`, which the API returns as 409 `perikatan sudah dikunci`.
- `GET /engagements/{id}/sad` → B5 summary of audit differences `{params: {om, pm, trivial_pct, trivial_threshold}, items: [{source: PAJE|JE-6, ref, description, finding_ref, amount, profit, by_line, trivial, unmapped_accounts}], lines: [{code, name, section, net, flagged}], unmapped_net, totals: {items, trivial, accumulated, profit, unallocated}, level, trivial_pct_source: materiality|default, materiality_entry_id, tb_upload_id, tb_dataset_sha256, entry_refs, finding_refs}`; trivial_pct comes from the saved C2 materiality entry (5 until one exists); items = current PAJE (amount = total debit, net effect per confirmed FS line, profit = -net debit on P&L lines) + current JE-6 findings with category "Salah saji" and a non-zero misstatement that no adjustment references via `finding_ref` (no FS line, profit `null`); trivial when amount <= OM × trivial_pct %; `accumulated` sums non-trivial items; `level` = below_pm | above_pm | above_om | no_materiality; line flagged when \|net\| >= PM. No TB needed.
- `GET /engagements/{id}/sad.xlsx` → KKP SAD (SAD-0 summary + conclusion + yellow qualitative-judgement cell + provenance, SAD-1 items, SAD-2 net per FS line); TB dataset re-hashed first when a TB exists (409 on mismatch); logged `report.export` (`format=sad.xlsx`, params, entry + finding refs, materiality_entry_id, workbook sha256, TB dataset sha256, level, accumulated).
- `GET /engagements/{id}/workpaper` → 200 `{entries: {kind: [current versions]}, summary, je1_aspects: {ref: label}, state_hash, latest_run_id}`; JE-1 entries are part of `state_hash` and fill sheet JE-1 of the KKP export; je_test/topside carry `result` (Pengecualian / Memuaskan / Belum selesai), sign-offs carry `stale` (state changed after signing), review notes carry `thread` (all versions, oldest first); `summary.notes_open` counts notes not closed. Review notes are not part of `state_hash`. A3: `legend` = `[{symbol, meaning, default, used}]` (defaults ✓ Σ ↔ ⊗ overlaid with `tickmark_legend` entries; `used` = current marks using it), `backlinks` = `{to_ref: [from_ref]}` of the current xrefs. Tick marks and xrefs are part of `state_hash` (changing them makes sign-offs stale); legend entries are not. KKP Uji Jurnal and lead-sheet exports add a "Tick mark" column (JE-4/5/6, LS-0 + note on each LS-n) and the engagement legend + cross-refs on the "Legenda" sheet.
- `GET /engagements/{id}/workpaper/history?kind=&ref=` → 200 all versions, newest first.
- `GET /runs/{id}/kkp.xlsx` fills JE-0 memo + sign-offs, JE-4 attribute rows, JE-5 recon + rows, JE-6 from the current entries.

### Evidence (A4)
- `GET /engagements/{id}/evidence` → `{items: [Evidence], targets: {je_test|topside|finding|fs_line: [{ref, label}]}}`; `Evidence` = `{id, engagement_id, target_kind, target_ref, filename, file_sha256, file_size, description, uploaded_by, created_at}`; targets = current KKP entries + the sak-1 FS lines.
- `POST /engagements/{id}/evidence` multipart `file` (.pdf .png .jpg .jpeg .xlsx .xls .csv, max `MAX_UPLOAD_MB`), `target_kind`, `target_ref`, `description?`, `author?` → 201 `Evidence + {deduplicated: false}`, logged `evidence.attach` (target, filename, sha256, size, `file_reused`); same bytes already on that ref → 200 existing row `{deduplicated: true}`, not logged again. 400 bad extension / empty / unknown ref (wp ref must be a current entry, fs_line a sak-1 code); 409 when the stored file with the same hash no longer matches it.
- `GET /engagements/{id}/evidence/{evidence_id}/file` → original bytes after re-hashing (409 `integrity check failed` on mismatch or missing file); PDF/images `inline`, others `attachment`; headers `X-Content-Type-Options: nosniff`, `Content-Security-Policy: sandbox`, `X-Evidence-SHA256`.
- KKP: `runs/{id}/kkp.xlsx` and `lead-sheets.xlsx` get a "Bukti" sheet listing the JE-4/5/6 resp. FS-line attachments (ref, file, sha256, size, uploader, date).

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
   Failing only touches a run still `running` (a late error never overwrites a finished or reaped run).

Stale-run reaper: the worker process checks every 5 min (and at start) for runs `running` longer than
`STALE_AFTER_MINUTES` = 90 (> RQ `job_timeout` 3600 s) and fails them the same way, error
"worker lost (stale run)" (covers a crashed container or OOM-killed work-horse).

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
`DATABASE_URL` is the non-owner role `audit_app` (migration 0008: SELECT/INSERT, UPDATE on uploads/audit_runs/engagements/users/user_sessions/engagement_members, no DELETE/TRUNCATE/DDL); `MIGRATION_DATABASE_URL` (schema owner, default `DATABASE_URL`) is used only at startup for migrations + seeds; `APP_DB_PASSWORD` enables `audit_app`'s login at startup. Later migrations must `GRANT UPDATE` explicitly when a new table needs it.
web: `API_URL` (server-side, e.g. `http://api:8000`), `API_KEY` (server-side; injected by the web proxy).
