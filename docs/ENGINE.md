# Audit engine (orchestration)

`audit_engine` is a pure Python library (no HTTP, no DB session inside tests). The worker calls it; the API only enqueues.

## Entry point
`engine.run_audit(dataset, template, test_codes, params) -> RunResult`
1. Load the ingested dataset (read-only) as a polars DataFrame.
2. Resolve **field roles** for this template (which column is amount/date/id/party — see AUDIT-TESTS.md).
3. For each `test_code`: look up in the **registry**, call `test(df, roles, params)`.
4. Collect `findings` per test; never mutate the input df.
5. Return findings + a log entry per test (code, params, counts, duration).

## Registry (`tests/registry.py`)
Maps `test_code → callable`. A test registers via a decorator:
```python
@register("duplicates")
def duplicates(df, roles, params) -> Findings: ...
```
Adding a test = new file in `tests/` + import so it registers. No orchestration change.

## Contract for a test (pure function)
- Input: `df` (polars), `roles` (dict field→column), `params` (dict).
- Output: `Findings` = list/df of `{severity, summary, row_refs}`.
- No I/O, no global state, deterministic.

## Persistence (worker side, not in engine)
Worker writes `audit_runs`, `audit_findings`, `audit_log`. Keeping persistence out of the engine keeps tests trivially unit-testable.
