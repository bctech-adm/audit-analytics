# Progress

## Current
**Done (2026-12-03, branch `feat/je-testing`) — running balance of the client's GL (no TB available):**
- Test `gl_running_balance`, template `general-ledger` v2 (optional Saldo Akhir), KKP sheet JE-2B, dashboard section; labelled "bukan pengganti TB"
- Verified: lint, tests, API+worker integration; smoke + real PT AHB GL against api/worker/web run from source. Docker images built and running locally (`make build`, `make up`)
- PT AHB: 76 of 77 accounts consistent, 8001 only reordered, 3 account number/name conflicts (83 PPh 21 lines carry 2101 = Hutang Usaha)
- **Next:** re-upload the PT AHB GL with template v2; K11 limits still to be tuned (44 of 195 pairs flagged)

**Done (2026-12-03, branch `feat/je-testing`) — contra-account anomalies (K11):**
- `tests/_contra.py` + test `contra_accounts` + criterion K11; KKP sheet JE-3B; dashboard section with anomaly list and account explorer; params editor (limits, account categories)
- Web proxy now forwards PATCH (saving engagement params from the browser always returned 405 before)
- Verified: lint, unit tests, API+worker integration; `scripts/smoke.py` OK against api+worker run from source (throwaway Postgres+Redis); 50k-line GL with 2 planted pairs: exactly those 2 flagged (K11, JE-3B, Data_GL); dashboard and params save checked in Chrome. `make smoke` with Docker images: not completed (slow image build)
- KKP export of a 50k-line GL takes ~50 s (not profiled; one cell write per column per line)
- **Next:** run on the real PT AHB GL and tune the 3 journals / 5% limits (never calibrated on real data); fill the account categories per client

**Done (2026-12-03, branch `feat/je-testing`) — client files read as received + GL without No Jurnal:**
- `mapping/layout.py`: detects sheet, header row, non-data rows; correctable in the UI ("Susunan file"), migration 0005, logged
- `journal_key` transform + `journal_options`: auditor picks how journals are formed; `AUTO-…` numbers flagged in validation, dashboard, KKP
- Detector: mixed text/Excel dates, number format inferred from all rows, GL/TB synonyms, one date column for both dates; only successful mapping profiles are reused
- Verified: lint, tests, API+worker integration, smoke on an isolated stack, real 30k-line client GL without manual edits (87 opening-balance rows excluded, `group` leaves 142 unbalanced journals, `group_match` 2: one bond entry booked on two dates)

- Criteria without data shown as "tidak dapat diuji"; irrelevant tests disabled; missing TB stated as limitation (client gave GL only)

**Next (layout):** get sample files for two-row headers, per-account-heading ledgers, multi-sheet data, `.xls`; editing without JSON for transforms.

**Done (2026-11-30, branch `feat/je-testing`) — Phase 1 Journal Entry testing:**
- Templates `general-ledger` v1 + `trial-balance` v1; engagements (client, period, materiality, K1–K10 params)
- Tests `je_balance`, `je_risk_screening` (K1–K10), `tb_rollforward` (aux dataset `tb`, hash-pinned per run)
- KKP Uji Jurnal export `GET /runs/{id}/kkp.xlsx` (JE-0/2/3/4/5/6, Data_GL flags, Legenda)
- Web in Bahasa Indonesia: engagement list/create, engagement dashboard (KPI tiles, integrity/rollforward status, monthly SVG chart, K1–K10 bars filtering the risky-journal table with GL drill-down, rollforward table, params editor, run history)
- Fixtures `scripts/fixtures/je/*_maju_bersama.csv` reproduce the sample KKP numbers (13 journals, 7 ≥1 criterion, 6 ≥2); `scripts/gen_je_sample.py` also makes a 50k-line GL (engine: 0.1 s)
- Verified: `make lint`, `make test`, API/worker integration tests vs throwaway Postgres, `make smoke` (bank + JE flow)

**Done (2026-11-30) — Phase 2 working paper:** migration 0004 `wp_entries` (insert-only, versioned); API `/engagements/{id}/workpaper` (+history); page `/engagements/{id}/kertas-kerja` with tabs JE-4 (A–E ticks, auto result, "Buat temuan"), JE-5 (TB→FS recon + top-side tests), JE-6 findings register, JE-0 memo, sign-off bound to a state hash (stale after changes); dashboard progress card; KKP export fills all of it. Verified: make lint/test, API+worker integration (40/14), make smoke.

**Next (JE):** Phase 3 — fixed assets / AR / AP / inventory templates + tests; real user auth so sign-off names are authenticated (TODO #2).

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
4. `join_match`: switch to the new auxiliary-dataset mechanism (`datasets=["other"]`) instead of inline `other_rows`
5. CI: add a Postgres service + `TEST_DATABASE_URL` so API/worker integration tests run in CI (they skip today)
6. CLAUDE.md says tests return a "findings DataFrame"; implementation returns `list[Finding]` (per ENGINE.md) — align wording
7. Optional LLM mapping suggestion (Phase 2, suggest-only)

**Blockers / questions:**
- Expected data scale (rows/file) still unknown — validation of 100k rows takes ~1s

## History (last 3 sessions)
- 2026-12-03: file layout detection, derived journal numbers
- 2026-11-30: Phase 2 working paper (JE-4/5/6, memo, sign-off)
- 2026-11-30: JE testing (GL/TB, engagements, K1–K10, rollforward, KKP export, Indonesian dashboard)
- 2026-11-30: foundation → engine/api/worker/web in parallel → integration, smoke E2E, integrity fixes
- 2026-11-30: project scaffolded & documented
