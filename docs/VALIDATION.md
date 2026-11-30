# Validation layer

Runs after mapping (or directly for filled templates / API). If validation fails, the pipeline stops before audit — bad data must never reach the audit tests.

## What it checks (`audit_engine/validation/validator.py`)
1. **Structure**: all required fields present; no unexpected required columns missing.
2. **Types**: each value coercible to the field `data_type`.
3. **Field rules** from `rules_json`: min/max, regex, allowed set (`in`), date format, non-negative, etc.
4. **Uniqueness**: fields marked `unique` have no duplicates.
5. **Cross-field / business rules** (optional per template): e.g. `debit` xor `credit`, `balance` continuity, `date` within period.

## Output
A list of `{row_index, field, severity (error|warning), message}` → stored in `validation_results`, returned to the client.
- `error` → upload cannot proceed.
- `warning` → proceeds but flagged.

## Principles
- Validation is **pure & deterministic** (same input → same result).
- Messages are specific and actionable (row + field + reason) so clients can fix and re-upload.
- Validation is logged to `audit_log` (counts per severity) for the audit trail.
