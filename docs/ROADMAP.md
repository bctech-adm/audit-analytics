# Roadmap — closing the gap with ATLAS / CaseWare WP / Auditra

Status: **approved 2026-12-07** (see `DECISIONS.md`). D3 deferred: no ATLAS workbook available.

## Positioning
- Competitors split into two camps: **working-paper / workflow** (ATLAS, CaseWare Working Papers, Auditra) and **data analytics** (IDEA, ACL). This app is analytics-first.
- Strategy: keep analytics as the moat, add the **minimum working-paper layer** an auditor needs to finish a cycle inside the app (review, TB/adjustments, lead sheets, evidence, archive), and **export to ATLAS** for the parts we don't build.
- Explicitly **out of scope**: proposals, contracts, invoices, receipts, timesheets/billing (Auditra's practice-admin layer). Revisit only on demand.

## Gap matrix

| Capability | ATLAS | CaseWare WP | Auditra | Us today | Plan |
|---|---|---|---|---|---|
| Users, roles, authenticated sign-off | per file | ✅ | ✅ | ❌ one API key / tenant, typed names | F1 |
| Multi-level sign-off (preparer → reviewer → partner) | status only | ✅ | ✅ | single sign-off on JE paper, hash-bound | A1 |
| Review notes / issues | ❌ | ✅ | ? | ❌ | A2 |
| Tick marks, cross-references | manual | ✅ | ? | criteria flags only | A3 |
| Evidence attachments | hyperlink | ✅ | ✅ | ❌ | A4 |
| TB → FS grouping, lead sheets | template | ✅ | ? | TB rollforward only | B1, B3 |
| Adjusting entries (AJE/RJE), adjusted TB | manual | ✅ | ? | JE-5 topside tests only | B2 |
| Analytical review (PY/budget fluctuation) | manual | ✅ | ? | ❌ | B4 |
| Summary of misstatements vs materiality | ✅ | ✅ | ? | JE-6 findings register | B5 |
| Engagement stages + checklists | ✅ | template | ✅ | ❌ | C1 |
| Materiality calculator with rationale | ✅ | ✅ | ? | manual OM/PM fields | C2 |
| Risk register (account × assertion) → response | ✅ | template | ? | ❌ | C3 |
| Working-paper index (document manager) | sheet list | ✅ | ✅ | JE paper only | C4 |
| Engagement lock + archive (SA 230) | ❌ | ✅ | ? | ❌ | C5 |
| Partner portfolio dashboard | ❌ | partial | ✅ | ❌ | C6 |
| Data analytics (JE testing, Benford, sampling, contra, running balance…) | ❌ | via IDEA | ❌ | ✅ **moat** | D1 |
| Import from local accounting software | ❌ | 60+ systems | ? | generic layout detector | D2 |
| Interop with ATLAS | — | — | — | ❌ | D3 |

`?` = not visible on auditra.id (JS-rendered site; only its title and search snippets were readable).

## Phase F — Foundations (blocks A and C)

**F1. Users & roles** (L) — existing TODO #2
- Tables `users (tenant_id, email, name, password_hash, role, active)`, `sessions` or signed JWT; roles `staff`, `senior`, `manager`, `partner`, `admin`.
- API: login/logout, `CurrentUser` dependency next to `CurrentTenant`; `audit_log.actor = user:<id>`; `wp_entries.author` = authenticated user (typed name dropped for new entries, old ones kept).
- Web: login page; proxy forwards the session instead of injecting the tenant key.
- Engagement team: `engagement_members (engagement_id, user_id, role)`; only members see/edit.
- Check: integration test — unauthenticated → 401, non-member → 404, sign-off actor = logged-in user; smoke still green.

**F2. Non-owner DB role** (S) — TODO #1. Check: as app role, `ALTER TABLE … DISABLE TRIGGER` fails; all tests pass.

**F3. Stale-run reaper** (S) — TODO #3. Check: run stuck in `running` > N min → `failed` + `audit.run` log.

## Phase A — Review & quality control (CaseWare core)

**A1. Multi-level sign-off** (M)
- Extend `wp_entries kind=signoff` with `level: prepared|reviewed|approved` and required role (`reviewed` ≥ senior, `approved` = partner/manager); keep the existing state-hash binding → stale after any change.
- Applies to every working-paper ref (JE paper today, lead sheets / risk register later).
- Check: preparer cannot approve; change after approval marks it stale; KKP export prints all three levels with names + timestamps.

**A2. Review notes** (M)
- New `wp_entries kind=review_note` `{target_ref, text, status: open|answered|closed}`; replies are new versions (insert-only already).
- Partner approval is refused while open notes exist on that ref.
- Web: notes panel on every KKP tab + engagement-wide "catatan terbuka" list.
- Check: approve with an open note → 409; closing it unblocks; history shows the thread.

**A3. Tick marks & cross-references** (S–M)
- Per-engagement tick-mark legend (`wp_entries kind=tickmark_legend`), marks attached to journal/GL line refs and KKP refs (`kind=tickmark`).
- Cross-ref = link `{from_ref, to_ref}` rendered as clickable refs (e.g. JE-4 row → JE-6 finding → lead sheet line).
- Check: KKP export shows the legend and marks; clicking a ref in the web opens the target.

**A4. Evidence attachments** (M)
- Upload PDF/image/Excel as **evidence** (not a dataset): write-once storage reused from `storage.py`, SHA-256, `evidence` table insert-only, linked to a ref (JE-4 row, finding, lead-sheet line).
- Never parsed into `raw_rows`; viewing is read-only; log `evidence.attach`.
- Check: re-upload of same bytes dedups by hash; tampered file on disk → integrity error on download; KKP lists evidence refs + hashes.

## Phase B — Trial-balance workflow (CaseWare TB / lead sheets)

**B1. TB → financial-statement grouping** (M)
- Extend the confirmed account map (`mapping/accounts.py`, `/account-map`) with `fs_line` (e.g. Kas dan setara kas, Piutang usaha, …) from a fixed Indonesian SAK chart, versioned like `contra_rule_set`.
- Same flow: keyword suggestion → auditor confirms → logged → reused next period.
- Check: unit test on suggestions; confirm endpoint logs per-account decisions; prior-period reuse works.

**B2. Adjusting entries (AJE/RJE)** (M)
- `wp_entries kind=adjustment {type: AJE|RJE|PAJE, lines:[{account, debit, credit}], reason, finding_ref}`; must balance.
- **Adjusted TB is computed** = ingested TB + posted adjustments; source TB never changes (rule #1).
- Check: unbalanced entry → 400; adjusted TB = TB + entries in a pure-function test; removing an entry = new version.

**B3. Lead sheets** (M)
- Per `fs_line`: unadjusted, AJE, RJE, audited, prior year, change, change %; drill-down to accounts → GL lines.
- New KKP workbook (or sheet set) generated on demand from pinned datasets + entries, logged `report.export` with sha256.
- Check: lead-sheet totals tie to TB totals; export reproducible (same hash for same inputs).

**B4. Analytical review** (S–M)
- Pure test `tb_fluctuation(tb, params)` comparing current vs prior-year TB (aux dataset `tb_py`) and/or budget: flags lines over `max(PM × k, x %)`; key ratios (current ratio, GPM, DSO, DPO).
- Check: fixture with planted fluctuation flagged; registered in the registry; documented in `AUDIT-TESTS.md`.

**B5. Summary of audit differences (SAD)** (S)
- From JE-6 findings + adjustments with `status=unadjusted`: totals vs OM/PM/clearly-trivial, per FS line; feeds the opinion memo.
- Check: unit test on the aggregation; shown on dashboard and in the KKP.

## Phase C — Engagement lifecycle (ATLAS / Auditra flow, light)

**C1. Stages & checklists** (M) — `engagements.stage` (`acceptance → planning → risk → response → reporting → archived`), stage checklist items as `wp_entries kind=checklist` (fixed SA-based list, versioned). Check: cannot move to `reporting` with open required items (warning, overridable with logged reason).

**C2. Materiality calculator** (S) — benchmark (revenue / total assets / profit before tax / equity) from TB, %, PM %, clearly-trivial %, rationale text; writes the existing OM/PM fields through the logged update. Check: values recomputed from TB match; change logged before/after.

**C3. Risk register → response** (M) — `wp_entries kind=risk {fs_line, assertion, inherent, control, significant, fraud, response_refs[]}`; response refs point to audit tests/runs/KKP refs, so each risk shows the analytics that answered it. Check: risk without response flagged on the dashboard; KKP sheet lists risk → procedure → result.

**C4. Working-paper index** (S) — one page listing every ref (JE-0…6, JE-2B/3B, lead sheets, risk register, checklists, evidence) with status, preparer, reviewer, open notes. Check: counts match underlying entries.

**C5. Lock & archive** (M) — `engagement.lock` (partner only): DB trigger rejects new `wp_entries`/uploads/runs for a locked engagement; archive bundle (zip: KKP workbooks, results.xlsx, evidence, `manifest.json` with every SHA-256 + audit-log extract). Check: write after lock → refused at DB level; manifest hashes verify.

**C6. Partner dashboard** (S) — portfolio: engagements by stage, sign-off progress, open notes, days to report date. Check: matches C4 data per engagement.

## Phase D — Analytics expansion (moat)

**D1. Cycle templates + tests** (L, iterative) — already planned "Phase 3": AR (aging, subsequent receipts, confirmation sample), AP (aging, unrecorded liabilities search), fixed assets (depreciation recalc, additions/disposals), inventory (slow-moving, NRV), sales cut-off, bank reconciliation. One test per file, one template per cycle.

**D2. Local software presets** (M) — layout + mapping profiles for exports of Accurate, Jurnal (Mekari), Zahir, MYOB, SAP B1. Pure data (profiles), no new parser. Check: one real sample export per system ingests with zero manual column fixes.

**D3. ATLAS export** (M) — fill ATLAS response sheets from our results (JE testing, sampling, lead sheets). **Needs the current ATLAS workbook** to map cells. Check: exported file opens in ATLAS with values in the right cells.

## Suggested order & size

| # | Item | Size | Why this order |
|---|---|---|---|
| 1 | F1, F2, F3 | L+S+S | review/sign-off is meaningless without real users |
| 2 | A1, A2 | M+M | the core of every WP product |
| 3 | B1, B2, B3 | M×3 | lead sheets + AJE = most-used CaseWare screen |
| 4 | A4, B5, C2 | M+S+S | evidence + SAD + materiality close the JE/TB cycle |
| 5 | C1, C3, C4, C5, C6 | M+M+S+M+S | lifecycle & archive |
| 6 | B4, A3 | S+S | polish |
| 7 | D1, D2, D3 | ongoing | moat; D3 once the ATLAS file is available |

Size: S ≈ 1–3 days, M ≈ 1 week, L ≈ 2 weeks (one developer with Claude).

## Design constraints (apply to every item)
- Reuse `wp_entries` (insert-only, versioned) for new paper kinds instead of new mutable tables; new tables only for users/evidence.
- Anything computed (adjusted TB, lead sheets, SAD, ratios) is derived on demand from pinned datasets + entries — never stored as an edit of source data.
- Every confirm/sign-off/lock writes `audit_log`; every export logs its sha256.
- Suggestions (FS-line grouping, risk hints) are deterministic dictionaries; an LLM may only suggest (rule #5).
