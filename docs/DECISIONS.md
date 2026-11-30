# Decisions

One line per decision. Claude reads this before asking questions and must not re-open these unless asked.

| Date | Decision | Reason |
|---|---|---|
| 2026-11-30 | Stack: mixed monorepo (Python engine/api/worker + Next.js web) | Reuse existing Python+Next.js skill; engine must be testable & reusable |
| 2026-11-30 | Engine is a pure library; audit runs are async via Redis/RQ | Audit over large data is slow → never block HTTP |
| 2026-11-30 | Source data read-only & append-only; store SHA-256 of file + dataset | Audit-grade integrity & repeatability |
| 2026-11-30 | Mapping = suggest + human confirm + log; reusable mapping profiles per client/source | Wrong mapping = wrong audit; recurring clients (e.g. per-bank formats) reuse profiles |
| 2026-11-30 | LLM only suggests mapping/anomalies, never transforms data | Transform path must be deterministic & auditable |
| 2026-11-30 | Audit tests are pure functions in a registry, one per file | Add tests without touching orchestration |
| 2026-11-30 | polars as primary compute (pandas allowed for simple tests) | Handles large datasets efficiently |
