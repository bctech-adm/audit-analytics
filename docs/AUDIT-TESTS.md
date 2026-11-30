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
  `gaps_dates` period=day|month, report_duplicates=false · `join_match` other_rows, other_id_key="id" (no `other_rows` -> no findings).
- Roles: `fuzzy_duplicates` uses only `party` (amount ignored); `summarization`/`aging` use `amount` if mapped; `join_match` needs `id` here, the second dataset comes via params.
