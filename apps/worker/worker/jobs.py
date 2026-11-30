"""Job functions enqueued by the API. This is where persistence lives
(the engine stays pure). See docs/ENGINE.md + docs/WORKFLOW.md.
"""

from __future__ import annotations


def run_audit_job(upload_id: str, test_codes: list[str], params: dict | None = None) -> str:
    """Execute an audit run for an ingested upload and persist the results.

    Steps (implement following docs/WORKFLOW.md §6):
      1. Load the read-only dataset for `upload_id` into a polars DataFrame.
      2. Resolve field roles from the upload's template.
      3. audit_engine.run_audit(df, roles, test_codes, params).
      4. Persist audit_runs, audit_findings, and an audit_log entry per test.
      5. Return the run_id.

    Keep all DB writes here; never inside the engine.
    """
    raise NotImplementedError("wire ingestion/persistence — see docs/WORKFLOW.md")
