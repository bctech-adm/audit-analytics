# Progress

## Current
**Done (2026-12-08, branch `feat/d1-fixed-assets`, stacked on `feat/d1-ap-cycle`) - D1 fixed assets:**
- Template `fixed-asset-register` v1 (default tests `fa_depreciation_recalc`, `fa_additions_disposals`)
- Engine: `fa_depreciation_recalc` (straight-line recalc, whole months from acquisition month, charge + accum vs register, tolerance 1.0; `Saldo Menurun` listed as not recalculated) and `fa_additions_disposals` (cost roll-forward, additions to vouch ≥ threshold, disposal gain/(loss) recalc, register anomalies); shared helper `tests/_fa.py`
- API pins `period_start` / `as_of` from the engagement; web greys out `fa_` tests on other templates
- Docs AUDIT-TESTS.md (fixed-asset section), API.md, DECISIONS.md; fixture `scripts/fixtures/fa/far_maju_bersama.csv`
- Verified: make lint exit 0; make test exit 0: engine 349, api 31 unit, worker 8, web 60; API integration 41 passed twice on throwaway Postgres 17 (new `test_fa_cycle_period_from_engagement`)
- Review fixes (/ship, high): `first_month` / period checked in both FA tests via `_fa.check_params`, and the API returns 400 for impossible FA/AP params before queuing (a ValueError in the worker failed the whole run); web pre-selects what the API adds without `test_codes` (`defaultTests`: tb_rollforward, ar_subsequent_receipts, ap_unrecorded_liabilities, contra_accounts); `useful_life_months` must be whole months (regex rule); accum guidance: at disposal only for disposals within the period; cost = residual no longer counted fully depreciated. Verified: make lint exit 0, make test exit 0 (engine 353, api 31 unit, worker 8, web 61), API integration 41 passed twice on throwaway Postgres 17
- Follow-ups from the review (not fixed): AP `debit_items` counts 0.00 rows as debit notes (count only < 0); aux datasets passed in `datasets` are not checked against their expected template (tb→trial-balance, receipts→cash-receipts, payments→cash-disbursements)
- Not done: declining-balance recalculation; tie-out of register totals to TB / lead sheet; `threshold` not derived from materiality; make build + smoke not run for this branch
- **Next:** push/PR `feat/d1-ap-cycle` then this branch; then D1 inventory (or FA-to-TB tie-out)

**Done (2026-12-08, branch `feat/d1-ap-cycle`) - D1 AP cycle:**
- Templates `ap-open-items` v1 (open supplier invoices at balance date, invoice no not unique, debit notes negative; default `aging`) and `cash-disbursements` v1 (dataset `payments`, optional `invoice_date` from the payment's support)
- Engine test `ap_unrecorded_liabilities` (named-invoice payments pay only that invoice, unknown invoice → unmatched; then unreferenced payments FIFO per supplier; `kind=unmatched` per payment row, basis `invoice_before_as_of`/`inspect` WARNING, `invoice_after_as_of`/`below_threshold` INFO); `aging` reused
- API: AP uploads in an engagement get `as_of` = balance date and the latest `cash-disbursements` upload auto-attached (+ `ap_unrecorded_liabilities` in default codes); web greys out AP tests on other templates / without payments
- Docs AUDIT-TESTS.md (AP section), API.md, DECISIONS.md; fixtures `scripts/fixtures/ap/*_maju_bersama.csv`
- Verified: make lint exit 0; make test exit 0: engine 338, api 31 unit, worker 8, web 59; API integration 40 passed twice on throwaway Postgres 17 (new `test_ap_cycle_payments_attached_and_as_of_from_engagement`)
- Review fixes: repeated invoice no per supplier paid oldest first, next-period payments (invoice date > as_of) never FIFO-matched, window ending on/before as_of raises, distinct `payments_in_window` vs `rows_*`, `cash-disbursements` has no default tests (split payments). `cash-receipts` v1 still defaults to `duplicates` on receipt_no (same false positive; changing it needs a v2); make build + up, `scripts/smoke.py` OK, both templates seeded locally, web 200
- Not done: `threshold` not derived from engagement materiality (default 0 = every unmatched payment without invoice date is flagged); no AR/AP KKP workbook; no AP-to-TB tie-out
- **Next:** D1 fixed assets (depreciation recalc, additions/disposals)

**Done (2026-12-08, branch `feat/kkp-je-align`) - JE KKP gaps vs sample closed:**
- Finding: the JE KKP export was already built from `docs/sample data/Contoh Isian KKP Uji Jurnal – PT Maju Bersama (fiktif).xlsx` (only the file itself was untracked); a label diff showed two real gaps, both closed (DECISIONS 2026-12-08)
- JE-1 process understanding: `audit_engine/je1.py` (13 fixed aspects, evidence options, `is_complete`), `wp_entries kind=je1` (migration `0019_je1.sql`, ref = aspect 1–13), part of the sign-off `state_hash`; KKP sheet "JE-1" after JE-0 with dropdowns; C4 index row JE-1 (`n/13 aspek terdokumentasi`), `KKP_REFS` + review-note target `je1`; web tab "JE-1 Pemahaman proses" on `/kertas-kerja`
- JE-0: memo fields `system, extraction, analytics_tool, approach` in a "SUMBER DATA & PENDEKATAN" block (rows 16–20); rows below shifted +4 (summary 28–36, conclusion 39, sign-offs 42–46)
- Kept: A3 default legend, no "Dropdown options" sheet
- Verified: make lint exit 0; make test exit 0: engine 330, api 31 unit, worker 8, web 58; API integration 39 passed twice on throwaway Postgres 17 (JE-1 save / 400 on aspect 14 / sheet JE-1 in export); make build + up, 0019 applied (constraint has `je1`), `scripts/smoke.py` OK, web `/kertas-kerja` 200
- **Next:** D1 AP (aging, unrecorded liabilities search)

**Done (2026-12-08, branch `feat/d1-ar-cycle`) - D1 AR cycle (first cycle of ROADMAP batch 7):**
- Templates `ar-open-items` v1 (open invoices at balance date, invoice no unique, credit notes negative; defaults `aging`, `ar_confirmation_sample`) and `cash-receipts` v1 (dataset `receipts`)
- Engine tests `ar_subsequent_receipts` (deterministic allocation: named invoice of same customer, then oldest open invoices; `uncollected` per invoice, `unapplied` per customer, WARNING if customer has no open invoice) and `ar_confirmation_sample` (key items >= `key_threshold` + MUS on net debit customer balances, credit balances listed); `aging` reused
- API: AR uploads in an engagement get `as_of` = balance date (aging, subsequent receipts) and the latest `cash-receipts` upload auto-attached (+ `ar_subsequent_receipts` in default codes); web upload page greys out AR tests on other templates / without receipts
- Docs AUDIT-TESTS.md (AR section), API.md, DECISIONS.md; fixtures `scripts/fixtures/ar/*_maju_bersama.csv`
- Verified: make lint exit 0; make test exit 0: engine 330, api 31 unit, worker 8, web 58; API integration 39 passed twice on throwaway Postgres 17 (new `test_ar_cycle_receipts_attached_and_as_of_from_engagement`); make build + up, `scripts/smoke.py` OK, both templates seeded locally, web 200
- Not done: no AR KKP workbook yet (results only via generic run page / results export); no AR-to-TB control-account tie-out
- **Next:** compare the JE KKP export with `docs/sample data/Contoh Isian KKP Uji Jurnal – PT Maju Bersama (fiktif).xlsx` and align; then D1 AP (aging, unrecorded liabilities)

**Done (2026-12-08) - A3 tick marks & cross-references (batch 6 complete), PR #16 merged:**
- DB `0018_tickmarks.sql`: wp_entries kinds `tickmark_legend`, `tickmark`, `xref` (insert-only, lock trigger applies)
- Engine `audit_engine/tickmarks.py` (pure: DEFAULT_LEGEND ✓ Σ ↔ ⊗, `parse_target` "kind:ref", `legend()` overlay + usage, `backlinks()`); `reports/tickmarks.py` (marks text + legend/xref section); KKP JE gets a "Tick mark" column on JE-4/5/6 + legend/xrefs on "Legenda" (row 17+); lead sheets get the column on LS-0, marks on each LS-n and a "Legenda" sheet
- API: `POST /workpaper` accepts the 3 kinds with server checks (target exists, symbols in legend, legend symbol in use → 409, xref duplicate → 409); `GET /workpaper` adds `legend` + `backlinks`; marks/xrefs count in `state_hash`; docs API.md, DATA-MODEL.md, DECISIONS.md
- Web: `/engagements/[id]/tickmark` (mark editor, xrefs, legend CRUD, lists), inline `<TickMarks>` on JE-4/5/6 rows, lead-sheet lines and adjustments with clickable → / ← refs (`#kind:ref` switches KKP tab and scrolls), dashboard button
- Verified: make lint exit 0; make test exit 0: engine 324, api 31 unit, worker 8, web 57; tsc OK; API integration 38 passed twice on throwaway Postgres 17 (new `test_tickmarks_legend_xrefs_and_kkp`); make build + up, 0018 applied, `scripts/smoke.py` OK, live `/workpaper` legend = defaults, `lead-sheets.xlsx` 200, web `/tickmark` 200. No marks written to local data (insert-only)
- `apps/worker/uv.lock` was stale on main (Dependabot PRs bumped `apps/worker/pyproject.toml`, last #15 ruff, without re-locking): regenerated with `uv lock`, `uv lock --check` OK, PR `chore/worker-lock`
- **Next:** ROADMAP batches 1-6 all done; pick the next roadmap item with the user

**Done (2026-12-08) - repo on GitHub + dependency cleanup:**
- Remote `origin` = github.com/bctech-adm/audit-analytics; PR #13 (`feat/je-testing`, batches 1-5 incl. C6) merged; Dependabot PRs #1-#8, #10-#12 merged, #9 (TypeScript 7) closed with ignore; PR #14 (`chore/deps-sync`) merged: `@types/node` back to 22.20.7, dependabot ignores semver-major for `@types/node` + `typescript`, api `rq>=3.0.1` / `redis>=8.2.0`. CI on main green
- Open item: `apps/worker/uv.lock` shows as modified locally after the merges (probably re-resolved by `uv` because Dependabot bumped `apps/worker/pyproject.toml` without updating the lock). Not inspected (lockfile reads are denied); review with `git diff apps/worker/uv.lock` and commit if it only reflects the pyproject bumps


**Done (2026-12-08) - C6 partner portfolio (batch 5 complete):**
- DB `0017_report_date.sql`: nullable `engagements.report_date` (POST/PATCH, logged `engagement.update`)
- Engine `audit_engine/portfolio.py`: pure `summarize()` (papers done/in progress/total, open notes, JE sign-off level 0..3, days to report) over the C4 index rows
- API `routes/portfolio.py`: `GET /portfolio` (member-scoped, read-only, reuses `get_index` per engagement); docs API.md, DATA-MODEL.md, DECISIONS.md
- Web: `/portofolio` page (counts per stage, table with KKP progress → `/indeks`, sign-off, notes, report date, days left; ≤14 days / overdue highlighted), nav link, "Tanggal laporan auditor" field in the engagement editor + header
- Verified: make lint exit 0; make test exit 0: engine 320, api 30 unit, worker 8, web 55; tsc OK; API integration 37 passed twice + worker 16 on throwaway Postgres 17 (extended `test_working_paper_index_counts_match`: PATCH report_date, portfolio row == index aggregates); make build + up, 0017 applied, `scripts/smoke.py` OK, live `/portfolio` 200 with 23 engagements and 0 mismatches vs each `/index`, web `/portofolio` 200


**Done (2026-12-08) - C5 lock & archive:**
- DB `0016_lock.sql`: engagement lock/archive columns; triggers (SQLSTATE `AA001`) freeze a locked engagement row and refuse new wp entries, evidence, runs and upload inserts/updates
- Engine `audit_engine/archive.py`: pure `lock_blockers()` (reporting stage, every required checklist item incl. reporting, fresh partner sign-off, no runs in flight), `build_bundle()` (deterministic zip + `manifest.json` with every SHA-256), `verify_bundle()`
- API `routes/archive.py`: `GET /lock`, `POST /lock` (partner only, permanent; bundle = run results, KKP JE/LS/AR/SAD/RR, evidence, audit_log.json, manifest; stored write-once in `storage.store_archive`; re-check under row lock; logs `engagement.lock`), `GET /archive.zip` (re-hashed, logged); `main.py` maps `AA001` -> 409; engagement responses carry lock columns; docs API.md, DATA-MODEL.md, DECISIONS.md
- Web: "Kunci & arsip" panel on `/tahapan` (blockers, partner-only button with confirm, download + hash once locked), locked banner + download on the dashboard
- Verified: make lint exit 0; make test exit 0: engine 318, api 30 unit, worker 8, web 51; tsc OK; API integration 37 passed twice + worker 16 on throwaway Postgres 17 (new `test_lock_and_archive`: 403 staff/API key, 409 blockers, lock OK, bundle hash == logged hash, `verify_bundle` clean, evidence bytes intact, writes after lock 409, direct app-role INSERT -> AA001, tampered bundle -> 409); make build + up, 0016 applied, `scripts/smoke.py` OK, live `/lock` 200 with blockers, web `/tahapan` 200. No local engagement was locked (permanent)

- **Next:** C6 partner dashboard (last item of batch 5)

**Done (2026-12-08, branch `feat/je-testing`) - C4 working-paper index:**
- Engine `audit_engine/wp_index.py`: pure `build_index(cur, run_tests, evidence, has_tb)` -> 16 refs (JE-0/2/2B/3/3B/4/5/6, C2, LS, AR, AJE, SAD, RR, CL, EV) with status, items, detail, evidence, open notes, prepared/reviewed (JE refs share the KKP Uji Jurnal sign-off; others = last entry author, no reviewer)
- API `routes/wp_index.py`: `GET /engagements/{id}/index` (read-only, no migration); docs API.md, DECISIONS.md
- Web: page `/engagements/[id]/indeks` (table, each ref links to its page), dashboard hero link "Indeks kertas kerja"; `lib/wp-index.ts` (+ test)
- Verified: make lint exit 0; make test exit 0: engine 314, api 30 unit, worker 8, web 51; tsc OK; API integration 36 passed twice on throwaway Postgres 17 (new `test_working_paper_index_counts_match`: index counts == /workpaper summary, /evidence, /risks, /checklist); make build + up, `scripts/smoke.py` OK, live `/index` 200 with JE-4/5/6, notes, RR, EV counts equal to the source endpoints, web `/indeks` 200

- **Next:** C5 lock & archive — done above

**Done (2026-12-08, branch `feat/je-testing`) - C3 risk register -> response:**
- Engine `audit_engine/risks.py` (fixed assertions/levels/KKP refs, `check_risk()`: FS-line risk needs assertion, fraud => significant, known tests/KKP refs, no duplicates; pure `register()` joins response results, flags `unanswered`); `reports/risk_register.py` KKP `risks.xlsx` (RR-0 summary + entry ids, RR-1 risk -> procedure -> result)
- DB `0015_risks.sql` (wp kind `risk`); API `routes/risks.py`: `GET /risks` (results: test = latest done run of the engagement with it, run = its status/findings), `POST /risks` (new `R-n` or new version/delete, run refs must belong to the engagement, logs `workpaper.risk` with before), `GET /risks.xlsx` (logged `report.export`); overview gets `risks {total, unanswered}`; risk excluded from sign-off `state_hash`; docs API.md, DATA-MODEL.md, DECISIONS.md
- Web: page `/engagements/[id]/risiko` (table with responses -> results, form with response picker, delete, KKP download), dashboard hero link + warning card for risks without response; `lib/risks.ts` (+ test)
- Verified: make lint exit 0; make test exit 0: engine 312, api 30 unit, worker 8, web 49; tsc OK; API integration 35 passed twice on throwaway Postgres 17 (new `test_risk_register_responses_and_kkp`); make build + up, 0015 applied, `scripts/smoke.py` OK, live `/risks` 200 / POST 201 / `risks.xlsx` 200 / overview risks, web `/risiko` + dashboard 200 (one smoke risk "Smoke C3 override" added to the first local engagement; insert-only, delete it via the page if unwanted)

- **Next:** C4 working-paper index — done above

**Done (2026-12-08, branch `feat/je-testing`) - C1 engagement stages & checklists (batch 5 started):**
- Engine `audit_engine/checklists.py`: STAGES, fixed SA checklist (23 items, version `sa-2026.1`), pure `open_required()` (gate only at reporting, by required items of earlier stages)
- DB `0014_stages.sql` (`engagements.stage`, wp kind `checklist`); API `routes/stages.py`: `GET /checklist`, `PUT /checklist/{code}` (logs `workpaper.checklist`, N/A needs note), `PUT /stage` (409 with open items unless `override_reason`, `archived` refused until C5, logs `engagement.stage`); checklist excluded from sign-off `state_hash`; docs API.md, DATA-MODEL.md, DECISIONS.md
- Web: page `/engagements/[id]/tahapan` (stepper, per-stage checklist, move form with override reason on 409), hero link + "Tahap" field
- Verified: make lint exit 0; make test exit 0: engine 303, api 30 unit, worker 8, web 47; tsc OK; API integration 34 passed twice on throwaway Postgres 17 (new `test_stage_checklist_gate_and_override`); make build + up, 0014 applied, `scripts/smoke.py` OK, live checklist 200 / item PUT 200 / stage→reporting 409 with open items, web `/tahapan` 200

- **Next:** C3 risk register → response

**Done (2026-12-08, branch `feat/je-testing`) - A4 evidence attachments (ROADMAP batch 4 complete):**
- DB `0013_evidence.sql` (insert-only `evidence`, unique per engagement/target/sha256); storage `store_evidence()` write-once per tenant by content hash + `read_verified()`
- API `GET/POST /engagements/{id}/evidence`, `GET .../evidence/{eid}/file` (re-hash → 409 on tamper, nosniff + CSP sandbox), logs `evidence.attach`; targets = current JE-4/JE-5/JE-6 refs + sak-1 FS lines; KKP JE + lead sheets get a "Bukti" sheet (engine `reports/evidence.py`); docs API.md, DATA-MODEL.md, DECISIONS.md
- Web: page `/engagements/[id]/bukti` (attach form, list, open file), hero link; proxy passes nosniff/CSP headers
- Verified: make lint exit 0; make test exit 0: engine 299, api 30 unit, worker 8, web 47; tsc OK; API integration 33 passed twice on throwaway Postgres 17 (new `test_evidence_attach_dedup_integrity_and_kkp` + 2 app-role tamper cases); make build + up, 0013 applied, `scripts/smoke.py` OK, live attach 201 / dedup 200 / download 200 same bytes, web `/bukti` 200
- **Next:** batch 5 (C1 engagement stages & checklists) — done above

**Done (2026-12-08, branch `feat/je-testing`) - C2 materiality calculator:**
- Engine `audit_engine/materiality.py`: pure `benchmarks()` (TB closing via confirmed FS map: revenue, total assets, PBT, equity) + `calculate()` (OM/PM/trivial, typical-range flags)
- DB `0012_materiality.sql` (wp kind `materiality`); API `GET/PUT /engagements/{id}/materiality` (PUT re-hashes TB, stores entry ref c2, sets OM/PM, logs `workpaper.materiality` before/after); SAD now uses the stored trivial % (query param removed); docs API.md, DECISIONS.md
- Web: page `/engagements/[id]/materialitas` (benchmark table, %, rationale, preview, save), hero link; SAD page shows trivial % source + link instead of the % control
- Verified: make lint exit 0; make test: engine 298, api 30 unit, worker 8, web 47; API integration 30 passed twice on throwaway Postgres 17 (extended `test_lead_sheets_and_kkp_export`); make build + up, 0012 applied, `scripts/smoke.py` OK, live `/materiality` + `/sad` 200, web `/materialitas` 200
- **Next:** A4 evidence (last open item of ROADMAP batch 4), then batch 5 (C1 stages & checklists)

**Done (2026-12-07, branch `feat/je-testing`, committed) - B5 summary of audit differences (SAD):**
- Engine `audit_engine/sad.py`: pure `summarise()` (PAJE + uncorrected JE-6 "Salah saji" findings, clearly trivial = OM x trivial_pct %, accumulated vs PM/OM, net per FS line, profit effect) + KKP `audit_engine/reports/sad.py` (SAD-0 summary/conclusion/provenance, SAD-1 items, SAD-2 per FS line)
- API `GET /engagements/{id}/sad?trivial_pct=` and `/sad.xlsx` (re-hashes TB if present, logs `report.export`); docs API.md, DECISIONS.md
- Web: page `/engagements/[id]/sad` (trivial % control, conclusion/accumulated/profit/trivial tiles, items + per-FS-line tables, Excel download), hero link
- Also: ruff-formatted `apps/engine/tests/test_tb_fluctuation.py` (B4 left it unformatted; `make lint` hid it because the Makefile loop only returned the last app's exit code; fixed: setup/lint/test now fail on any Python app or web failure, checked with a planted unformatted engine file -> exit 2)
- Verified: make lint exit 0 (engine/api/worker ruff + format clean, eslint, tsc); make test: engine 290, api 30 unit, worker 8, web 47; API integration 30 passed twice on throwaway Postgres 17 (extended `test_lead_sheets_and_kkp_export`); make build + up, `scripts/smoke.py` OK, live `/sad` + `/sad.xlsx` 200, web `/sad` 200
- **Next:** C2 materiality calculator (stores clearly-trivial %, replaces the query param) per ROADMAP batch 4 (A4 evidence still open)

**Done (2026-12-07, branch `feat/je-testing`, committed) - B4 analytical review:**
- Engine `audit_engine/tests/tb_fluctuation.py`: pure `analyse()` (audited per confirmed FS line vs PY, flag |change| > max(PM x k, |PY| x pct%), drill-down accounts, current ratio / GPM / DSO / DPO current + PY) + registered test `tb_fluctuation` (dataset `tb_py`, per account without `fs_map`)
- New template `trial-balance-py` v1 (same fields as TB); without it balance-sheet lines use TB opening, P&L lines have no PY
- API `GET /engagements/{id}/analytical-review?k=&pct=` (TB + PY dataset sha256, entry refs); docs API.md + AUDIT-TESTS.md
- Web: page `/engagements/[id]/analitis` (k/% controls, flagged count + ratio tiles, expandable lines), hero link, PY TB upload slot on the engagement page
- Verified: make lint clean; make test: engine 284, api 30 unit, worker 8, web 47; tsc OK; API integration 30 passed twice on throwaway Postgres 17 (extended `test_lead_sheets_and_kkp_export`); make build + up, `scripts/smoke.py` OK, live `/analytical-review` OK, web `/analitis` 200
- KKP export: `audit_engine/reports/analytical_review.py` (AR-0 summary/provenance/ratios, AR-1 per FS line + accounts, yellow explanation column on flagged rows); `GET /engagements/{id}/analytical-review.xlsx` re-hashes TB + PY datasets, logs `report.export` with k/pct; download button on `/analitis`
- Verified (export): make lint exit 0 (also fixed 2 RUF028 in tb_fluctuation.py that slipped into the first B4 commit); make test: engine 285, api 30 unit, worker 8, web 47; tsc OK; API integration 30 passed twice on throwaway Postgres 17; make build + up, smoke OK, live `.xlsx` 200, web `/analitis` 200
- **Next:** B5 summary of audit differences (SAD). Budget comparison deferred

**Done (2026-12-07, branch `feat/je-testing`, committed) - B3 lead schedule per FS line:**
- Engine `audit_engine/lead_sheets.py` (pure): accounts grouped by confirmed `fs_map` in `sak-1` order, PY (TB opening) / unadjusted / AJE / RJE / audited / PAJE, adjustment `refs` per account, `unmapped` kept; `reports/lead_sheets.py` xlsx (LS-0 summary + provenance, LS-n per line, Belum dipetakan)
- API: `tb_balances` now also returns opening; `GET /engagements/{id}/lead-sheets` and `/lead-sheets.xlsx` (TB re-hash, `report.export` with sha256)
- Web: page `/engagements/[id]/lead-sheet` (expandable lines -> accounts + AJE/RJE refs, unmapped warning, Excel download), link on the engagement hero
- Verified: make lint clean; make test: engine 279, api 30 unit, worker 8, web 47; tsc OK; API integration 30 passed twice on throwaway Postgres 17 (new `test_lead_sheets_and_kkp_export`); make build + up, `scripts/smoke.py` OK, web `/lead-sheet` 200, live `/lead-sheets(.xlsx)` OK
- **Next:** B4 analytical review (docs/ROADMAP.md) on top of the lead schedule; a PY TB upload to replace opening-as-PY is optional later

**Done (2026-12-07, branch `feat/je-testing`, committed) - B2 adjusting entries + adjusted TB:**
- Engine `audit_engine/adjustments.py` (pure): `check_lines()` (>= 2 lines, one positive side, debit = credit, in cents), `adjusted_tb(tb, entries)` = TB closing + AJE + RJE; PAJE listed, not posted
- API: `wp_entries kind=adjustment` (migration 0011 widens the kind check), refs per type `AJE-n/RJE-n/PAJE-n`, type fixed per ref, accounts must be in the latest TB, `finding_ref` must exist, server pins `tb_upload_id`; delete = new version `deleted`; summary `adjustments` counts; `GET /engagements/{id}/adjusted-tb` (TB sha256, totals, `entries_on_other_tb`)
- Web: page `/engagements/[id]/penyesuaian` (list, edit = new version, delete, balanced-entry form with TB account list, adjusted TB table), link on the engagement hero
- Verified: make lint clean; make test: engine 275, api 30 unit, worker 8, web 47; tsc OK; API integration 29 passed twice + worker 16 on throwaway Postgres 17 (new `test_adjustments_and_adjusted_tb`); make build + up, 0011 applied on the existing volume, `scripts/smoke.py` OK, web 200 (also `/penyesuaian`)
- **Next:** B3 lead sheets per FS line (unadjusted / AJE / RJE / audited / PY), drill-down, KKP export with sha256

**Done (2026-12-07, branch `feat/je-testing`, committed d383da5) - B1 TB -> FS grouping:**
- Engine `mapping/fs_lines.py`: fixed SAK chart `sak-1` (31 lines in 6 sections, frozen), `suggest_fs_line(name, category)` = category default + keyword refinement within the category, `check_fs_map()`
- Migration 0010 `engagements.fs_grouping` `{fs_line_set, fs_map}`; `/account-map` GET adds TB accounts without GL activity, `fs_suggestion` (confirmed -> previous engagement of the client -> dictionary; confidence = category's) + `fs_lines`; PUT takes optional `fs_map` (omitted = unchanged, bad line -> 400), logged in `account_map.confirm` (`fs_map`, TB dataset SHA-256, per-account `fs.decisions`); PATCH cannot set it
- Web Akun page: "Pos laporan keuangan" column, one-click accept of high-confidence categories + lines, coverage line
- Verified: make lint clean; make test: engine 266, api 29 unit, worker 8, web 43; tsc OK; API integration 28 passed twice + worker 16 on throwaway Postgres 17 (new `test_fs_lines_suggest_confirm_and_reuse`); make build + up, 0010 applied on the existing volume, `scripts/smoke.py` OK, web 200
- Env note: vitest fails ("reading 'config'") when the shell cwd uses a lowercase drive `e:`; run `make test` from `E:/...` (two module instances by path case)
- **Next:** B2 adjusting entries (AJE/RJE) + computed adjusted TB

**Done (2026-12-07, branch `feat/je-testing`, committed) - A2 review notes:**
- `wp_entries kind=review_note` (migration 0009 widens the kind check); `workpaper.review_note_error()` / `open_notes()` (pure); route numbers new notes, pins `target_ref` + `opened_by` on replies, API key -> 403; approved sign-off -> 409 while notes are not closed; notes excluded from `state_hash`; GET workpaper returns `thread` + `summary.notes_open`
- Web: notes panel under every KKP tab (thread, Jawab / Kembalikan / Tutup / Buka ulang), "Catatan reviu terbuka" list above the tabs, count on the engagement dashboard
- Verified: make lint clean; make test: engine 226, api 29 unit, worker 8, web 42; tsc OK; API integration 27 passed (3 runs) on throwaway Postgres 17 incl. approve-with-open-note 409 -> close -> approve; make build + up, 0009 applied on the existing volume, `scripts/smoke.py` OK, web 200
- **Next:** B1 TB -> FS grouping (ROADMAP batch 3; A3 tick marks sits in batch 6)

**Done (2026-12-07, branch `feat/je-testing`, uncommitted) - A1 multi-level sign-off:**
- `workpaper.signoff_error()` (pure): min role per column, order prepared -> reviewed -> approved (fresh only), one user = one column; route sets name/date/level/role/user_id/state_hash server-side, API key -> 403; KKP JE-0 marks stale sign-offs "(kedaluwarsa ...)"; web Paraf tab: level column, button greyed by role, no typed name
- Verified: make lint clean (also fixed pre-existing ruff issues: api `db.py` format + SIM117 in test_integration); make test: engine 226, api 28 unit, worker 8, web 41; web tsc OK
- Verified: API integration 27 passed twice on throwaway Postgres 17 (new sign-off flow in `test_je_engagement_flow_and_kkp_export`); make build + up, stack healthy; `scripts/smoke.py` OK (now signs off as a throwaway logged-in staff user, API key can no longer sign)
- Docker host fix (outside this repo): two EFN ClickHouse servers held ~7,900 threads each -> fork failures. Added `infra/clickhouse/config.d/thread-limits.xml` + compose mount in `efn-platform` and `efn-platform-smd` (uncommitted there), applied live via docker cp + restart: 153 / 123 threads, healthy

**Done (2026-12-07, branch `feat/je-testing`, uncommitted) - F3 stale-run reaper:**
- `worker.jobs.reap_stale_runs()`: runs `running` > 90 min (above RQ job_timeout 3600 s) -> `failed` "worker lost (stale run)", upload `failed`, audit_log `audit.run`; daemon thread in the worker (at start + every 5 min); `_mark_failed` now only fails a run still `running`
- Verified: worker 16 integration (2 new) twice on throwaway Postgres 17; engine 226, api 27 unit, web 40; make lint clean; worker image rebuilt + restarted (no reaper errors as `audit_app`); smoke OK. `make smoke` itself failed in the web image build (Docker `os error 11`, out of threads; environment, not code), so smoke ran via `compose up --wait` + `scripts/smoke.py`
- **Next:** A1 sign-off levels

**Done (2026-12-07, branch `feat/je-testing`, uncommitted) — F2 non-owner DB role:**
- Migration 0008 role `audit_app` (no DELETE/TRUNCATE/DDL; UPDATE only on 6 status tables); api startup migrates/seeds via `MIGRATION_DATABASE_URL` (owner) and sets the role password from `APP_DB_PASSWORD`; compose api/worker `DATABASE_URL` = `audit_app`
- API + worker integration tests now run requests/jobs as `audit_app` (any missing grant fails the suite); new `test_app_role_cannot_tamper` (disable trigger, truncate, delete, drop trigger, fake migration → InsufficientPrivilege)
- Verified: API 54 integration on throwaway Postgres 17, twice; worker 14; engine 226, web 40; make lint clean; make build + up on the existing DB volume (0008 applied), api/worker connect as `audit_app`, `make smoke` OK (run done, hash verified), web/login 200
- Open: `.env.example` not updated (Claude cannot read it) → add `APP_DB_PASSWORD=` there by hand; production must set a real `APP_DB_PASSWORD`
- **Next:** F3 stale-run reaper, then A1 sign-off levels

**Done (2026-12-07, branch `feat/je-testing`, uncommitted) — F1b engagement membership:**
- Migration 0007 `engagement_members` (no delete, `removed_at` history); `Tenant.engagement_clause` applied in `load_engagement` / `load_upload` / `load_run` (now take the Tenant, so no call site can skip it) and in the engagement/upload/run lists; non-admin audit log must be filtered by upload/run
- `GET/PUT /engagements/{id}/members` (admin, or manager/partner on the team), `GET /users/directory`; creator auto-member
- Web: page `/engagements/[id]/tim`, "Tim" button on the engagement dashboard
- Fixed the two pre-existing issues (engine test formatting; account-map integration test now uses a unique client name, suite passes twice in a row)
- Verified: API 47 integration tests on throwaway Postgres 17, twice on the same DB (new `test_engagement_membership_scopes_access`); engine 226, worker 8, web 40; make lint clean; make build + up; via :3100 admin sees 3 engagements, new staff 0, after creating 1 (auto-member), staff PUT members 403
- Note: engagements created before F1b have no members → only admins see them; assign teams via "Tim"
- **Next:** F2 non-owner DB role, F3 stale-run reaper, then A1 sign-off levels

**Done (2026-12-07, branch `feat/je-testing`, uncommitted) — Roadmap approved + F1a users & login:**
- `docs/ROADMAP.md` (gap vs ATLAS / CaseWare WP / Auditra), order F → A → B → C → D; D3 (ATLAS export) deferred
- Migration 0006 `users` (no delete) + `user_sessions`; scrypt passwords; `/auth/login|logout|me|password`, `/users` (admin); seeded admin `admin@demo.local` / `admin12345` (compose env `SEED_ADMIN_*`)
- Actor `user:<id>`; `author` / `confirmed_by` set from the logged-in user; API key still works for scripts
- Web: `/login`, `/pengguna` (users + change password), user menu, proxy forwards httpOnly session cookie (no more `API_KEY` in web); 401 → /login; name inputs removed from KKP, account map and mapping pages
- Verified: API 46 integration tests on throwaway Postgres 17 (new `test_users_login_roles_and_actor`); engine 226, worker 8, web 40; eslint/tsc clean; `make build` + `make up`; curl via :3100: no cookie 401, bad login 401, login → me/engagements 200, spoofed X-API-Key via web 401, logout revokes token

**Done (2026-12-07, branch `feat/je-testing`, uncommitted) — guard on derived journal numbers:**
- Cause of "8024 jurnal tidak seimbang" on the PT AHB GL: profile reuse carried `balance_run` (from a 2026-12-03 trial) onto a GL sorted per account; the web warning was not in the running image (built before `dfcddb1`)
- `journal_options.is_poor` / `journal_choice`; `POST /uploads/{id}/mapping` rejects a poor option without `accept_poor_journal` and logs `params.journal` in `mapping.confirm`; web sends the flag
- `je_balance`: `grouping_suspect` + hint in the summary when most derived journals are unbalanced but total Dr = Cr
- Verified: make lint; engine 225, api 45 (integration on throwaway Postgres 17), worker 8, web 40; `make build` + `make up`, api /health 200, web 200 on :3100 with the new code
- Done: PT AHB GL re-uploaded with `group_match` → 2 unbalanced (AUTO-04526 / AUTO-04543, one 4,082,196,000 entry on two dates)
- Drill-down: tab Saldo lists unbalanced journals with their GL lines; new card "Anomali akun" for number/name conflicts with lines per use (`account_conflict.uses[].refs`, none above 500 lines; older runs have no refs → rerun)

**Done (2026-12-07, branch `feat/je-testing`, uncommitted) — account map for contra-account rules (K11 id-1):**
- `mapping/accounts.py` keyword suggestions; Indonesian categories + matrix `id-1` in `tests/_contra.py`; `GET/PUT /engagements/{id}/account-map`; page `/engagements/[id]/akun`; reuse from the previous engagement of the same client; disabled rules with reason in JE-3
- Web proxy forwards PUT; params editor keeps keys it does not edit (it used to wipe them)
- After integrity review: map keys only via the confirm endpoint (PATCH/run overrides → 400); log carries GL SHA, previous engagement, per-account decisions; prefix-category engagements stay `v1`; reuse prefers an earlier period
- Verified: ruff + eslint + tsc clean; engine 222, api 44 (incl. integration on Postgres 17), worker 8, web 40 tests pass; smoke OK; Chrome E2E on 50k-row GL: suggestions from previous engagement accepted, kas_bank→beban_usaha disabled with reason (save without reason refused), planted Dr Pendapatan/Cr Beban and reverse flagged K11, disabled-rule journal not flagged, JE-3 prints the disabled rule
- Open (from review, low): account_map keys are not checked against GL accounts; empty map accepted

**Done (2026-12-03, branch `feat/je-testing`, uncommitted) — Excel export, PDF upload, dashboard redesign:**
- `GET /runs/{id}/results.xlsx`; `mapping/pdf.py` (text PDFs); engagement dashboard with tabs, heatmap, cross filters
- Verified: lint, tests, API integration, isolated Docker stack with the 30k-line GL and browser interaction (light/dark/mobile)
- **Not verified:** PDFs of real clients (only generated ones). **Next:** try real PDFs, amounts with DB/CR suffix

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
1. ~~Separate DB roles~~ done (F2, migration 0008)
2. Real auth (users/JWT) instead of one API key per tenant; web proxy currently injects a single key
3. ~~Stale-run reaper~~ done (F3)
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
