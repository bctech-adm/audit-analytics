# Mapping engine (raw client data → canonical template)

Goal: let clients upload data in any shape and map it to the template, with suggestions but human confirmation.

## Steps
1. **Read** headers + sample rows from the raw file.
2. **Suggest** (`mapping/detector.py`):
   - fuzzy header match against field `key`/`label` + a synonym dictionary (e.g. Tgl/Tanggal/Date → `transaction_date`).
   - type inference from sample values (dates, currency with ID formatting, etc.).
   - returns `[{source_column, target_field, confidence}]` — suggestions only.
3. **Confirm**: client reviews/edits in the UI. Nothing transforms until confirmed.
4. **Transform** (`mapping/transformer.py`): apply per-column transforms → canonical columns.
5. **Save profile**: persist mapping as a `mapping_profile` keyed by a `source_signature` (hash of header set) → next upload with same shape auto-applies.
6. Output goes into the **normal validation layer** (mapping does not replace validation).

## Transform rules (ID-locale aware)
- number: strip thousand sep, `1.000.000,50 → 1000000.50`.
- date: parse declared/guessed format → ISO.
- sign/columns: split or merge Debit/Kredit ↔ signed amount.
- derived: e.g. running balance.
Transforms are declarative (`transform_json` on `mapping_rules`) so they are stored, replayable, and logged.

## LLM (optional, Phase 2)
May produce the initial suggestion from headers + samples. Output is still a *suggestion* → confirmed → deterministic transform. Never let the LLM emit transformed data.
