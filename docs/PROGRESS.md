# Progress

## Current
**Done:**
- Scaffold from standard kit, adapted for audit-analytics (monorepo, CI/CD, docs, engine skeleton)

**In progress:**
- —

**Next:**
1. Decide first audit template (candidate: bank-statement / cash audit) and its fields
2. Implement `templates/generator.py` (definition → guided Excel)
3. Implement `validation/validator.py` against a template definition
4. Implement first 2 audit tests end-to-end (duplicates, benford) + register them
5. Wire api upload → ingest (read-only + hash) → enqueue run → worker → findings

**Blockers / questions:**
- First template domain + expected data scale (rows/file, frequency) — drives polars vs pandas and partitioning

## History (last 3 sessions)
- 2026-11-30: project scaffolded & documented
