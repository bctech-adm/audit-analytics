# Audit tests catalogue

These mirror the core IDEA/ACL tests. Each is a pure function registered in the engine.

## Field roles
Tests are template-agnostic: a template maps its fields to **roles** the tests consume.
Common roles: `amount`, `date`, `id` (doc/invoice no.), `party` (name/account), `debit`, `credit`, `balance`, `category`.
A test declares the roles it needs; the engine refuses to run it if the template lacks them.

## Core tests (Phase 1 marked ★)
| code | needs roles | what it finds |
|---|---|---|
| ★ `duplicates` | id or (amount+date+party) | exact duplicate records |
| `fuzzy_duplicates` | party (+amount) | near-duplicate names/accounts (edit distance / token) |
| ★ `benford` | amount | digit-distribution anomalies (fraud indicator) |
| ★ `gaps` | id | missing sequence numbers (invoices/cheques) |
| `aging` | date (+amount) | buckets by age (e.g. receivables 0–30/31–60…) |
| `stratification` | amount | distribution across value bands |
| `summarization` | category (+amount) | totals/counts grouped by key |
| `outliers` | amount | statistical outliers (z-score / IQR) |
| `sampling_random` | — | random sample of N records |
| `sampling_mus` | amount | Monetary Unit Sampling (value-weighted) |
| `gaps_dates` | date | missing/duplicate periods |
| `join_match` | id across 2 datasets | unmatched records (e.g. payment↔invoice) |

## Journal-entry testing (KKP Uji Jurnal, SA 240)
Template `general-ledger` v1 (roles `id, date`=posting date`, account, account_name, debit, credit, description, created_by, approved_by, source`) + `trial-balance` v1 (roles `account, account_name, opening, closing`; Dr +, Cr −).

| code | needs | what it finds |
|---|---|---|
| `je_balance` | id, debit, credit (+date) | JE-2A: total Dr = Cr, unbalanced journals, posting range, monthly volume (`kind=summary` + `kind=unbalanced_journal`) |
| `je_risk_screening` | id, date, account, debit, credit (+description, created_by, approved_by, source) | JE-3: K1–K11 per line, journal hits a criterion if any line does (`kind=summary` with per-criterion counts/values + one `kind=journal` per flagged journal, warning when ≥ `priority_min_criteria`). K1/K3/K8 are `untestable` (reason, `used=false`) when their source/user column is entirely empty |
| `gl_running_balance` | account, debit, credit, balance (+account_name) | JE-2B: previous balance + Dr − Cr = balance per account: `ok`, `reordered` (complete chain, other order) or `break` (lines missing/changed); account number/name conflicts. Internal consistency only, not a TB rollforward. Dormant accounts and lines missing before the first line are not visible |
| `tb_rollforward` | account, debit, credit + **dataset `tb`** | JE-2B: TB opening + GL movements = TB closing per account; error when \|diff\| ≥ 1 or account missing in TB |
| `contra_accounts` | id, date, account, debit, credit (+account_name) | JE-3B: every (debit account, credit account) pair (`kind=summary` + one `kind=contra_pair` per pair, warning when anomalous, 20 largest journals each). Same logic as K11 (`tests/_contra.py`) |
| `tb_fluctuation` | account, closing (+account_name, opening) + **dataset `tb_py`** | B4 analytical review: current vs prior-year TB per confirmed FS line (`fs_map`, else per account); warning when \|change\| > max(PM × `k`, \|PY\| × `pct` %) (defaults k=1, pct=10); summary carries current ratio, GPM, DSO, DPO (current + PY, `days`=365). Same logic as `GET /engagements/{id}/analytical-review` (`analyse()`) |

K1 manual→revenue prefix · K2 posting date in [window_start, window_end] · K3 maker in unusual_users · K4 weekend posting · K5 line value multiple of round_multiple · K6 blank description · K7 estimate-account prefix · K8 maker = approver · K9 line ≥ performance materiality · K10 auditor-defined Dr-prefix/Cr-prefix pairs (debit lines flagged) · K11 anomalous contra account (debit lines flagged). Disabled criteria (missing params/roles) report `used: false`. Line value = debit + credit (as in the KKP).
**Contra pairs (K11, `contra_accounts`)**: lines are aggregated per account and side; amount = dr × cr / max(total dr, total cr). Both sides with >1 account = *uncertain*, all combinations kept.
- Rare: in ≤ `contra_max_journals` journals AND ≤ `contra_max_share` (5%) of the journals of both accounts. Accounts with < 1/share (20) journals cannot be judged (`unjudged_pair_count`); if no pair can be judged and no rule can apply (categories empty or matching no accounts), K11 is `untestable`.
- Rules, set by `contra_rule_set`:
  - `id-1` (new runs in an engagement): `account_map` {account: category} (exact account, confirmed in the app) against `ID_RULES`, the Indonesian matrix in `tests/_contra.py`; `disabled_rules` (with reason) are skipped. Summary reports `unmapped_account_count` / `unmapped_value_share`. `id-1` is frozen: runs pin only the set name, so any change to the matrix or categories becomes `id-2`.
  - Engagements that still have `account_categories` and no confirmed map stay on `v1` until a map is confirmed.
  - `v1` (engine default, runs before 2026-12-07): `account_categories` prefixes against `RULES`, unchanged.
  - Either way: On uncertain pairs a rule is listed but does not trigger K11 (combined sales entries would all hit); rare uncertain pairs do.
- Off in the engine defaults (KKP exports of older runs recompute flags from their stored params); engagements default to `contra_max_journals` = 3.

## Cycle tests — AR (D1)
Template `ar-open-items` v1 (open invoices at the balance-sheet date; roles `party`=customer_code, `party_name`, `id`=invoice_no (unique), `date`=invoice_date, `due_date`, `amount`=open balance, credit notes negative; default tests `aging`, `ar_confirmation_sample`) + `cash-receipts` v1 (roles `date`, `id`=receipt_no, `party`, `invoice_id` (optional), `amount` ≥ 0).
With an engagement the API sets `as_of` = engagement balance date for `aging` and `ar_subsequent_receipts`, attaches the latest ingested `cash-receipts` upload as dataset `receipts`, and then adds `ar_subsequent_receipts` to the default codes.

| code | needs | what it finds |
|---|---|---|
| `aging` | date (+amount) | reused as is: age buckets of the open invoices at `as_of` |
| `ar_subsequent_receipts` | id, party, date, amount + **dataset `receipts`** | receipts dated in (`as_of`, `as_of` + `window_days` (60)] or `window_end` are allocated: named invoice of the same customer first, the rest to the customer's oldest open invoices (invoice date, invoice no). `kind=summary` (open/collected/coverage, credit items, receipts before/in/after window) + `kind=uncollected` WARNING per invoice not fully paid (`status` none/partial) + `kind=unapplied` per customer with leftover cash (WARNING when the customer has no open invoice: possible unrecorded receivable / cut-off, else INFO) |
| `ar_confirmation_sample` | party, amount (+party_name) | net balance per customer; every customer ≥ `key_threshold` (key item) + systematic MUS over the remaining debit balances (`n`=25, `seed`=42, customers ordered by code). Credit balances never sampled, listed in the summary. `kind=summary` + `kind=selected` per customer (row_refs = its open items, `reason` key/mus) |

Reference fixture: `scripts/fixtures/ar/*_maju_bersama.csv`.

## Cycle tests — AP (D1)
Template `ap-open-items` v1 (open supplier invoices at the balance-sheet date; roles as AR with `party`=supplier_code, `id`=invoice_no (not unique: supplier invoice numbers repeat across suppliers), debit notes / advances negative; default test `aging`) + `cash-disbursements` v1 (roles `date`, `id`=payment_no, `party`, `invoice_id` (optional), `invoice_date` (optional: invoice / goods-received date from the payment's support), `amount` ≥ 0; no default tests: `payment_no` repeats on split payments, so `duplicates` on `id` would flag them).
With an engagement the API sets `as_of` = engagement balance date for `aging` and `ap_unrecorded_liabilities`, attaches the latest ingested `cash-disbursements` upload as dataset `payments`, and then adds `ap_unrecorded_liabilities` to the default codes.

| code | needs | what it finds |
|---|---|---|
| `aging` | date (+amount) | reused as is: age buckets of the open supplier invoices at `as_of` |
| `ap_unrecorded_liabilities` | id, party, date, amount + **dataset `payments`** | payments dated in (`as_of`, `as_of` + `window_days` (60)] or `window_end` are matched to the open AP: first every payment naming an invoice pays only that invoice of the same supplier (its rows oldest first when the number repeats; an unknown invoice is never re-allocated), then payments without an invoice pay the supplier's oldest open invoices, except payments whose `invoice_date` is after `as_of` (next period). A window ending on/before `as_of` is an error. `kind=summary` (open/paid/unpaid, debit items, distinct `payments_in_window` + payment `rows_` before/in/after window, unmatched + flagged totals) + `kind=unmatched` per payment row with an unmatched part, `basis`: `invoice_before_as_of` WARNING (likely unrecorded liability), `invoice_after_as_of` INFO (next period), `inspect` WARNING (no invoice date, part ≥ `threshold`, default 0), `below_threshold` INFO |

Reference fixture: `scripts/fixtures/ap/*_maju_bersama.csv`.

## Cycle tests — fixed assets (D1)
Template `fixed-asset-register` v1: one row per asset held at period start, acquired or disposed in the period. Roles `id`=asset_no (unique), `date`=acquisition_date, `amount`=cost, optional `life_months` (whole months; empty/0 = not depreciated, e.g. land), `residual`, `method` (`Garis Lurus` (default) / `Saldo Menurun`), `depreciation` (charge for the period), `accum` (accumulated depreciation at the balance date, or at disposal), `disposal_date`, `proceeds`, `gain_loss`; default tests `fa_depreciation_recalc` + `fa_additions_disposals`.
With an engagement the API sets `period_start` = engagement period start and `as_of` = balance date for both tests. Without: `as_of` = latest acquisition/disposal date, `period_start` = 1 January of that year; `period_start` after `as_of` or an unknown `first_month` is an error (the API answers 400 before queuing).
Depreciation convention: straight line, whole months, from the acquisition month (`first_month="next"`: the month after) up to the month before the disposal month, capped at life and residual.

| code | needs | what it finds |
|---|---|---|
| `fa_depreciation_recalc` | id, date, amount, life_months | per straight-line asset held in the period: expected accum at `as_of` and expected charge (accum at `as_of` − accum at the day before `period_start`) vs the register's `depreciation` / `accum`; `kind=difference` WARNING when either differs by more than `tolerance` (1.0); `kind=not_recalculated` INFO for other methods; `kind=summary` totals (client vs expected charge/accum, fully depreciated count) |
| `fa_additions_disposals` | id, date, amount | `kind=summary` cost roll-forward opening + additions − disposals = closing; `kind=addition` per acquisition in the period, `basis` `vouch` WARNING (cost ≥ `threshold`, default 0) or `below_threshold` INFO; `kind=disposal` per disposal in the period: gain/(loss) = proceeds − (cost − accum at disposal: the register's, else straight-line recalculated), WARNING when the register's `gain_loss` differs by more than `tolerance`; `kind=anomaly` WARNING `acquired_after_as_of`, `disposal_before_acquisition`, `disposed_after_as_of`, `proceeds_without_disposal`; INFO `disposed_before_period` |

Reference fixture: `scripts/fixtures/fa/far_maju_bersama.csv`.

Auxiliary datasets: `@register(..., datasets=["tb"])`; the engine passes `params["_datasets"][name] = (df, roles)` (never persisted). Reference fixture: `scripts/fixtures/je/*_maju_bersama.csv` reproduces the sample KKP numbers.

## Adding a test
1. New file `tests/<code>.py` with the pure-function contract (see ENGINE.md).
2. `@register("<code>")` and declare `REQUIRED_ROLES`.
3. Add a unit test with a tiny fixture DataFrame (expected findings).
4. Add a row to the table above.

## Notes
- `benford`: first-digit (and optionally first-two-digit) test; report expected vs observed + chi-square/MAD.
- `fuzzy_duplicates`: start with normalized-string + rapidfuzz token ratio; threshold is a param.
- `sampling_mus`: classic audit sampling — document interval & seed in the log for repeatability.
- Params (all optional, defaults make every test runnable with `{}`):
  `fuzzy_duplicates` threshold=90, max_names=2000 · `aging` as_of (default max date), buckets=[30,60,90] ·
  `stratification` bands or n_bands=5 · `summarization` max_groups=500 · `outliers` method=iqr|zscore, k=1.5, z=3 ·
  `sampling_random` n=25, seed=42 · `sampling_mus` n=25 or interval, seed=42 ·
  `gaps_dates` period=day|month, report_duplicates=false · `join_match` other_rows, other_id_key="id" (no `other_rows` -> no findings) ·
  `je_balance` tolerance=0.01 · `tb_rollforward` tolerance=1 · `je_risk_screening` see `DEFAULTS` in the module (with an engagement the API derives window = period_end −3/+15 days and PM, then applies `engagements.screening_params`).
- Roles: `fuzzy_duplicates` uses only `party` (amount ignored); `summarization`/`aging` use `amount` if mapped; `join_match` needs `id` here, the second dataset comes via params.
