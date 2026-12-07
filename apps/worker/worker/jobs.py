"""Job functions enqueued by the API. This is where persistence lives
(the engine stays pure). Contract: docs/API.md "Worker job (RQ)".
"""

from __future__ import annotations

import json
import math
import os
from collections import Counter

import polars as pl
from audit_engine import run_audit
from audit_engine._types import Finding, RunResult, Severity
from audit_engine.frames import build_frame
from audit_engine.integrity.hashing import hash_records
from psycopg.types.json import Jsonb

from worker import db


class IntegrityCheckError(RuntimeError):
    """raw_rows no longer hash to uploads.dataset_sha256."""


class StaleRunError(RuntimeError):
    """A run stayed 'running' past the reaper threshold: its worker died mid-job."""


# Must exceed the RQ job_timeout (3600 s, apps/api/app/queue.py): a live job is killed and
# marked failed by RQ before the reaper would ever touch it.
STALE_AFTER_MINUTES = 90


def _finite(obj):
    """NaN/Inf -> None: Postgres jsonb rejects non-finite numbers."""
    if isinstance(obj, float):
        return obj if math.isfinite(obj) else None
    if isinstance(obj, dict):
        return {k: _finite(v) for k, v in obj.items()}
    if isinstance(obj, (list, tuple)):
        return [_finite(v) for v in obj]
    return obj


def _dumps(obj) -> str:
    return json.dumps(_finite(obj), default=str, allow_nan=False)


def finding_row(test_code: str, f: Finding) -> tuple:
    """(test_code, severity, summary, row_refs, data) ready for INSERT. Pure."""
    return (
        test_code,
        Severity(f.severity).value,
        f.summary,
        Jsonb([int(r) for r in f.row_refs], dumps=_dumps),
        Jsonb(f.data or {}, dumps=_dumps),
    )


def severity_counts(findings: list[Finding]) -> dict[str, int]:
    return dict(Counter(Severity(f.severity).value for f in findings))


def run_audit_job(run_id: str) -> str:
    """Execute a queued audit run and persist findings + audit trail. Returns run_id.

    On failure the run/upload are marked failed and logged in a fresh transaction, then
    the exception is re-raised so RQ also records the job as failed.
    """
    with db.connect() as conn:
        with conn.transaction():
            run = conn.execute(
                "UPDATE audit_runs SET status = 'running', started_at = now()"
                " WHERE id = %s AND status = 'queued' RETURNING *",
                (run_id,),
            ).fetchone()
            if run is not None:
                db.log_action(
                    conn,
                    action="audit.run",
                    tenant_id=run["tenant_id"],
                    upload_id=run["upload_id"],
                    run_id=run["id"],
                    params={"test_codes": run["test_codes"]},
                    result={"status": "running", "worker_pid": os.getpid()},
                )
        if run is None:
            # Unknown or already claimed (e.g. RQ retry): don't touch someone else's run.
            raise LookupError(f"audit run {run_id} not found or not queued")
        try:
            return _execute(conn, run)
        except Exception as e:
            _mark_failed(run, e)
            raise


def _load_verified(conn, upload_id, expected_sha256: str) -> tuple[pl.DataFrame, int, str]:
    """Typed frame of an upload's raw_rows after re-verifying the dataset hash."""
    upload = conn.execute(
        "SELECT template_id, dataset_sha256 FROM uploads WHERE id = %s", (upload_id,)
    ).fetchone()
    fields = conn.execute(
        "SELECT key, data_type FROM template_fields WHERE template_id = %s ORDER BY ord",
        (upload["template_id"],),
    ).fetchall()
    # Read-only access to the source data (audit-grade rule #1).
    rows = conn.execute(
        "SELECT row_index, data FROM raw_rows WHERE upload_id = %s ORDER BY row_index",
        (upload_id,),
    ).fetchall()
    actual = hash_records([r["data"] for r in rows])
    if actual != expected_sha256 or actual != upload["dataset_sha256"]:
        raise IntegrityCheckError(
            f"integrity check failed for upload {upload_id}: expected {expected_sha256}, "
            f"got {actual}"
        )
    return build_frame(rows, fields), len(rows), actual


def _execute(conn, run: dict) -> str:
    upload = conn.execute(
        "SELECT id, tenant_id, template_id, dataset_sha256 FROM uploads WHERE id = %s",
        (run["upload_id"],),
    ).fetchone()
    df, row_count, actual = _load_verified(conn, upload["id"], upload["dataset_sha256"])
    # Auxiliary datasets (e.g. the TB for tb_rollforward), pinned by hash at enqueue time.
    datasets = {
        name: (_load_verified(conn, spec["upload_id"], spec["dataset_sha256"])[0], spec["roles"])
        for name, spec in (run.get("datasets") or {}).items()
    }
    result: RunResult = run_audit(df, run["roles"], run["test_codes"], run["params"], datasets)
    _persist(conn, run, upload, actual, row_count, result)
    return str(run["id"])


def _persist(conn, run, upload, dataset_sha256, row_count, result: RunResult) -> None:
    ids = {"tenant_id": run["tenant_id"], "upload_id": upload["id"], "run_id": run["id"]}
    all_findings: list[Finding] = []
    with conn.transaction():
        with conn.cursor() as cur:
            for tr in result.results:
                cur.executemany(
                    "INSERT INTO audit_findings (run_id, test_code, severity, summary,"
                    " row_refs, data) VALUES (%s,%s,%s,%s,%s,%s)",
                    [(run["id"], *finding_row(tr.test_code, f)) for f in tr.findings],
                )
                db.log_action(
                    conn,
                    action="audit.test",
                    params={"test_code": tr.test_code, "params": tr.params},
                    result={
                        "finding_count": len(tr.findings),
                        "by_severity": severity_counts(tr.findings),
                        "duration_ms": tr.duration_ms,
                    },
                    **ids,
                )
                all_findings.extend(tr.findings)
        conn.execute(
            "UPDATE audit_runs SET status = 'done', finished_at = now(), dataset_sha256 = %s"
            " WHERE id = %s",
            (dataset_sha256, run["id"]),
        )
        conn.execute(
            "UPDATE uploads SET status = 'done', updated_at = now() WHERE id = %s",
            (upload["id"],),
        )
        db.log_action(
            conn,
            action="audit.run",
            params={
                "test_codes": run["test_codes"],
                "roles": run["roles"],
                "params": run["params"],
                "datasets": run.get("datasets") or {},
            },
            result={
                "status": "done",
                "test_count": len(result.results),
                "finding_count": len(all_findings),
                "by_severity": severity_counts(all_findings),
                "row_count": row_count,
                "dataset_sha256": dataset_sha256,
            },
            **ids,
        )


def reap_stale_runs(older_than_minutes: int = STALE_AFTER_MINUTES) -> list:
    """Fail runs stuck in 'running' longer than the threshold (worker crashed or was
    OOM-killed, so no except-block ever ran). Same failure path + audit_log as a job error.
    Returns the reaped run ids."""
    with db.connect() as conn:
        stale = conn.execute(
            "SELECT * FROM audit_runs WHERE status = 'running'"
            " AND started_at < now() - make_interval(mins => %s) ORDER BY started_at",
            (older_than_minutes,),
        ).fetchall()
    reaped = []
    for run in stale:
        exc = StaleRunError(
            f"run started at {run['started_at'].isoformat()} still running after"
            f" {older_than_minutes} min; worker lost"
        )
        if _mark_failed(run, exc):
            reaped.append(run["id"])
    return reaped


def _mark_failed(run: dict, exc: Exception) -> bool:
    """Record the failure on a fresh connection (the job's one may be broken).

    Only a run still 'running' is failed, so the reaper and a late job error never
    overwrite each other or a finished run. Returns whether this call failed the run."""
    if isinstance(exc, IntegrityCheckError):
        error, detail = "integrity check failed", str(exc)
    elif isinstance(exc, StaleRunError):
        error, detail = "worker lost (stale run)", str(exc)
    else:
        error = detail = f"{type(exc).__name__}: {exc}"
    with db.connect() as conn, conn.transaction():
        if (
            conn.execute(
                "UPDATE audit_runs SET status = 'failed', error = %s, finished_at = now()"
                " WHERE id = %s AND status = 'running' RETURNING id",
                (error, run["id"]),
            ).fetchone()
            is None
        ):
            return False
        conn.execute(
            "UPDATE uploads SET status = 'failed', error = %s, updated_at = now() WHERE id = %s",
            (error, run["upload_id"]),
        )
        db.log_action(
            conn,
            action="audit.run",
            params={
                "test_codes": run["test_codes"],
                "roles": run["roles"],
                "params": run["params"],
            },
            result={"status": "failed", "error": error, "detail": detail},
            tenant_id=run["tenant_id"],
            upload_id=run["upload_id"],
            run_id=run["id"],
        )
    return True
