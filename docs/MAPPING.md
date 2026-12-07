# Mapping engine (raw client data → canonical template)

Goal: let clients upload data in any shape and map it to the template, with suggestions but human confirmation.

## Steps
1. **Read** the raw file as received, per a *layout* (`mapping/layout.py`, see below).
2. **Suggest** (`mapping/detector.py`):
   - fuzzy header match against field `key`/`label` + a synonym dictionary (e.g. Tgl/Tanggal/Date → `transaction_date`).
   - type inference from sample values (dates, currency with ID formatting, etc.).
   - returns `[{source_column, target_field, confidence}]` — suggestions only.
3. **Confirm**: client reviews/edits in the UI. Nothing transforms until confirmed.
4. **Transform** (`mapping/transformer.py`): apply per-column transforms → canonical columns.
5. **Save profile**: persist mapping as a `mapping_profile` keyed by a `source_signature` (hash of header set) → next upload with same shape auto-applies.
6. Output goes into the **normal validation layer** (mapping does not replace validation).

## File layout (client files are never edited by hand)
`detect_layout` scores the first 60 rows of every visible sheet against the template fields + synonyms and
suggests `{sheet, delimiter, header_row, skip, fill_down}`; stored in `uploads.layout`.
- `skip` rules exclude non-data rows: `repeated_header`, `blank` (date + money columns all blank: opening
  balances, account headings), `total` (date/account blank and a cell starts with Total/Jumlah/Saldo …).
- `fill_down` (off by default): blank cells take the value above (number/date only on the first journal line).
- The human can correct it (`POST /uploads/{id}/layout`, logged `layout.update`) until ingestion. The layout is in
  the `mapping.confirm` and `ingest` log entries; excluded file row numbers are in `validation.run` and `ingest`.
- `layout = NULL` (older uploads): header = first non-blank row, nothing excluded.

Not supported yet: two-row headers, one account per heading without an account column, data spread over several
sheets, `.xls`, scanned PDF.

## PDF sources (`mapping/pdf.py`)
Text PDFs only (no OCR, no LLM; scans are rejected, max 300 pages). Tables drawn with lines are read cell by cell;
otherwise columns are the x ranges separated by empty vertical strips, and a wrapped text line is joined to the row
above. The grid then follows the same layout / mapping / validation steps; `text_only` skips page titles and footers.
A PDF has no real cells: validation always adds a warning with the row count and extracted totals to agree to the
document. Amounts with a suffix ("1.000,00 DB") are not supported yet.

## GL without journal numbers (`journal_key` transform)
`mapping/journal_options.py` offers rules for `journal_no` with how well the resulting journals balance:
- `group`: same date + same description = one journal; works for account-ordered ledgers.
- `group_match`: like `group`, then unbalanced groups of one date that offset each other are merged: a unique pair
  of opposite amounts, else all the rest of that date if it nets to zero (at most one group left out). For ledgers
  that word the debit and credit side differently (payroll, loan instalments). Merged journals are `AUTO-Mnnnnn`:
  an inference from amounts, to be reviewed. Never merges across dates.
- `balance_run`: consecutive lines of one date until debit = credit; balanced by construction, so weak evidence.
Client-supplied numbers are kept. Derived ones are `AUTO-nnnnn`, raise a validation warning, and are counted in
`je_balance` (`derived_journal_count`), the dashboard and KKP JE-0.

## Transform rules (ID-locale aware)
- number: strip thousand sep, `1.000.000,50 → 1000000.50`.
- date: parse declared/guessed format → ISO; ISO values (native Excel dates) in the same column are accepted too.
- sign/columns: split or merge Debit/Kredit ↔ signed amount.
- derived: e.g. running balance.
Transforms are declarative (`transform_json` on `mapping_rules`) so they are stored, replayable, and logged.

## Account categories for contra-account rules (`mapping/accounts.py`)
Every GL account gets a category of the Indonesian chart (`ID_CATEGORIES`) for K11 rule set `id-1`.
- Suggestion, in this order: confirmed earlier in this engagement → confirmed in the latest engagement of the same client (name without case/space differences) → old K11 prefix categories → keyword dictionary on the account name → leading digit of the account number (`rendah`).
- Name and number disagreeing → `sedang`. No hint → no category; such accounts are reported as unmapped, never guessed.
- Nothing is used until the auditor saves it (`PUT /engagements/{id}/account-map`, logged `account_map.confirm` with who, what changed and which suggestions were accepted). The form starts from confirmed categories only; high-confidence suggestions are taken with one click, the rest per account.

## Financial-statement lines (`mapping/fs_lines.py`, set `sak-1`)
Every GL/TB account also gets a line of a fixed Indonesian SAK chart (`FS_LINES`, frozen: a change is a new set) for lead sheets (B3).
- Suggestion: confirmed earlier in this engagement → confirmed in the latest engagement of the same client → default line of the account's category (confirmed, else suggested), refined by a keyword on the name within that category (e.g. `beban_usaha` + "iklan" → Beban penjualan). Its confidence is that of the category. Accumulated depreciation sits in "Aset tetap - neto".
- Saved with the categories in the same `PUT .../account-map` (`fs_map`), stored in `engagements.fs_grouping`, logged in the same `account_map.confirm` (per account old/new line vs suggestion, TB dataset SHA-256). Omitting `fs_map` keeps the confirmed lines.

## LLM (optional, Phase 2)
May produce the initial suggestion from headers + samples. Output is still a *suggestion* → confirmed → deterministic transform. Never let the LLM emit transformed data.
