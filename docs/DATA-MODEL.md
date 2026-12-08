# Data model

PostgreSQL 17. Source of truth: `db/migrations/*.sql` (plain SQL, applied in filename order by the API on startup, tracked in `schema_migrations`). Seeds: `db/seed/templates/*.json` (global templates) + demo tenant.

| Table | Purpose | Mutability |
|---|---|---|
| `tenants` | client orgs; `api_key_hash` (sha256) for auth | admin |
| `templates` | template definition: `code`, `version`, `roles_json` {role: field_key}, `default_tests`, `cross_rules` | insert-only (new version = new row) |
| `template_fields` | per field: `key, label, data_type, required, is_unique, rules_json, guidance, example, ord` | insert-only |
| `mapping_profiles` | a human-confirmed mapping for (tenant, template, `source_signature`), `confirmed_by` | insert-only (latest wins) |
| `mapping_rules` | `source_column`, `target_field`, declarative `transform_json`, `ord` | insert-only |
| `uploads` | original file metadata: `file_sha256`, `file_path` (immutable storage), `headers`, `source_kind`, `status`, `dataset_sha256`, `row_count` | status/metadata updates only |
| `validation_results` | per-issue output, grouped by `attempt` | insert-only |
| `raw_rows` | ingested canonical rows `(upload_id, row_index, data jsonb)` | **append-only (trigger)** |
| `audit_runs` | one audit run: `test_codes`, `params`, resolved `roles`, `status`, verified `dataset_sha256` | status updates only |
| `audit_findings` | `test_code, severity, summary, row_refs, data` | insert-only |
| `engagements` | client, `period_start/end`, `balance_date`, `overall_materiality`, `performance_materiality`, `screening_params` (je_risk_screening overrides), `fs_grouping` (`{fs_line_set, fs_map}`, set only by the confirmed account map), `stage` (C1: acceptance → planning → risk → response → reporting → archived, set only via `PUT /stage`, logged `engagement.stage`), C5 `locked_at`, `locked_by`, `archive_path`, `archive_sha256`, `archive_size` (set once by `POST /lock`), C6 `report_date` (planned audit report date, nullable, via POST/PATCH) | editable until locked, every change logged `engagement.update` with before/after; no delete; **frozen once locked (trigger)** |
| `wp_entries` | working-paper entries `(engagement_id, kind, ref, data, author)`; latest per (engagement, kind, ref) is current; kinds incl. `checklist` (C1) and `risk` (C3, ref `R-n`, `{fs_line, assertion, description, inherent, control, significant, fraud, response_refs: [{kind: test|run|kkp, ref}]}`), and A3 `tickmark_legend` (ref = symbol, `{meaning, deleted}`; overlays the built-in ✓ Σ ↔ ⊗), `tickmark` (ref = target `kind:ref` of a working-paper item, `{symbols, note}`) and `xref` (ref `n`, `{from_ref, to_ref}`) (0018), and `je1` (JE-1, ref = fixed aspect `1`…`13` of `audit_engine.je1.ASPECTS`, `{description, evidence, interviewee, weakness, wp_ref}`) (0019); `memo` (ref `je0`) also holds the JE-0 data-source inputs `system, extraction, analytics_tool, approach` | **insert-only (trigger)**, history = versions |
| `evidence` | A4 attachments `(engagement_id, target_kind je_test\|topside\|finding\|fs_line, target_ref, filename, file_sha256, file_path, file_size, description, uploaded_by)`; unique per (engagement, target, sha256); never parsed into `raw_rows` | **insert-only (trigger)** |
| `users` | `email` (lowercase, unique), `name`, `role`, scrypt `password_hash`, `active` | admin edits, logged `user.*`; **no delete (trigger)** |
| `user_sessions` | sha256 of the bearer token, `expires_at`, `revoked_at` | revoke only |
| `engagement_members` | `(engagement_id, user_id, added_by, added_at, removed_at)`; current = `removed_at IS NULL` | removal sets `removed_at`; **no delete (trigger)** |
| `audit_log` | every import/mapping/validation/ingest/test: `action, actor, params, result` | **append-only (trigger)** |

## Integrity
- Original file: written once to `$UPLOAD_DIR/<upload_id>/<sha256>.<ext>` (read-only perms); `uploads.file_sha256`.
- Ingested dataset: `uploads.dataset_sha256 = hash_records(raw_rows.data in row_index order)`; the worker recomputes it before each run and stores the verified value on `audit_runs.dataset_sha256`.
- Archive bundle (C5): written once to `$UPLOAD_DIR/archives/<tenant_id>/<engagement_id>/<sha256>.zip` (0o444) at lock; re-hashed on every download.
- Lock triggers (0016): `engagements` update refused once `locked_at` is set (and a lock needs archive hash/path + stage archived); inserts into `wp_entries`, `evidence`, `audit_runs` and inserts/updates of `uploads` of a locked engagement are refused (SQLSTATE `AA001`).
- Evidence file: written once to `$UPLOAD_DIR/evidence/<tenant_id>/<sha256>.<ext>` (0o444), shared by every row with the same bytes; re-hashed on every download (mismatch → 409) and before it is reused for a new attachment.
- `raw_rows` / `audit_log`: `UPDATE`, `DELETE`, `TRUNCATE` raise an exception (`forbid_mutation()` trigger).
- `0002_write_once_guards.sql`: templates, template_fields, mapping_profiles, mapping_rules, validation_results, audit_findings reject UPDATE/DELETE; uploads keep original-file metadata immutable and `dataset_sha256`/`row_count` write-once; audit_runs keep test_codes/params/roles and the verified hash immutable; uploads/audit_runs cannot be deleted.
- `0005_upload_layout.sql`: `uploads.layout`; layout, headers and source_signature may change until `dataset_sha256` is set, then they and `mapping_profile_id` are write-once.
- `0003_engagements.sql`: `uploads.engagement_id` (immutable once set), `audit_runs.datasets` = `{name: {upload_id, dataset_sha256, template_code, roles}}` pinned at enqueue and immutable; the worker re-verifies every dataset hash (main + auxiliary) before running.
- Known gap: app and migrations use the same DB role (table owner), which could disable triggers. Production should run api/worker as a non-owner role with INSERT/SELECT (+ status UPDATE) only.

## Row format
See `API.md` → "Stored row format".

## Audit-log actions
`template.seed`, `template.create`, `upload.create`, `mapping.confirm`, `validation.run`, `ingest`, `audit.enqueue`, `audit.test`, `audit.run`, `engagement.create`, `engagement.update`, `engagement.stage`, `engagement.lock`, `report.export` (sha256 of the generated workbook), `workpaper.memo|je1|je_test|topside|finding|signoff|review_note|adjustment|materiality|checklist|risk|tickmark_legend|tickmark|xref`, `evidence.attach`, `auth.login|logout`, `engagement.members`, `user.seed|create|update|password`.
