# Workflow (end-to-end)

Upload status: `uploaded → mapping → validating → ingested → processing → done | failed`.

## 1. Template
App stores a **template definition** (fields + types + rules + guidance) in DB.
`audit_engine.templates.generator` builds a guided Excel from it (Excel data-validation + a "Petunjuk" sheet).

## 2. Client input (3 paths)
- **Filled template** (Excel) → straight to validation.
- **Raw data** (any Excel/CSV) → **mapping** first.
- **API** (JSON) → treated as structured, still validated.

## 3. Mapping (raw only)
`mapping.detector` suggests column mapping (fuzzy + type inference).
Client confirms → `mapping.transformer` converts to the canonical template.
The mapping is saved as a **mapping profile** and reused for same-format uploads.

## 4. Validation
`validation.validator` checks structure (columns/types) + business rules.
Output: per-row errors → feedback to client. Failure stops the pipeline before audit.

## 5. Ingestion
Valid data stored as **read-only** `raw_rows` + `integrity.hashing` (SHA-256 of file & dataset) + metadata.

## 6. Audit (async)
API enqueues a run → worker calls `audit_engine.engine.run_audit` → tests from the registry execute → writes `audit_findings` + `audit_log`.

## 7. Dashboard
web shows status, findings summary, drill-down to flagged rows, export.

```
raw/template/API ─► [mapping?] ─► validation ─► ingest(read-only+hash)
                                                     │
                                            queue ─► worker ─► findings + log ─► dashboard
```
