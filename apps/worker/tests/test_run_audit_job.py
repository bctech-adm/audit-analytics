"""Integration: run_audit_job against a real Postgres (skipped without TEST_DATABASE_URL)."""

from __future__ import annotations

import uuid

import pytest
from audit_engine.integrity.hashing import hash_records
from psycopg.types.json import Jsonb

from worker.jobs import STALE_AFTER_MINUTES, reap_stale_runs, run_audit_job

FIELDS = [
    ("doc_no", "text"),
    ("transaction_date", "date"),
    ("amount", "currency"),
    ("posted", "bool"),
]
# INV-003 is duplicated; INV-005 is missing from the sequence.
RECORDS = [
    {"doc_no": "INV-001", "transaction_date": "2024-01-02", "amount": 120.5, "posted": True},
    {"doc_no": "INV-002", "transaction_date": "2024-01-03", "amount": 75, "posted": True},
    {"doc_no": "INV-003", "transaction_date": "2024-01-04", "amount": 310.0, "posted": False},
    {"doc_no": "INV-003", "transaction_date": "2024-01-04", "amount": 310.0, "posted": False},
    {"doc_no": "INV-004", "transaction_date": "2024-01-05", "amount": 1999.99, "posted": None},
    {"doc_no": "INV-006", "transaction_date": None, "amount": 42, "posted": True},
]
TEST_CODES = ["duplicates", "benford", "gaps"]
ROLES = {"id": "doc_no", "amount": "amount", "date": "transaction_date"}


def _seed(conn, *, test_codes=TEST_CODES, dataset_sha256: str | None = None) -> uuid.UUID:
    """Insert tenant/template/fields/upload/raw_rows + a queued run. Returns run_id."""
    tenant, template, upload, run = (uuid.uuid4() for _ in range(4))
    with conn.transaction():
        conn.execute(
            "INSERT INTO tenants (id, name, api_key_hash) VALUES (%s, 't', %s)",
            (tenant, uuid.uuid4().hex),
        )
        conn.execute(
            "INSERT INTO templates (id, tenant_id, code, name, roles_json)"
            " VALUES (%s, %s, %s, 'Sales', %s)",
            (template, tenant, f"sales-{template}", Jsonb(ROLES)),
        )
        for i, (key, dtype) in enumerate(FIELDS):
            conn.execute(
                "INSERT INTO template_fields (id, template_id, key, label, data_type, ord)"
                " VALUES (%s, %s, %s, %s, %s, %s)",
                (uuid.uuid4(), template, key, key, dtype, i),
            )
        conn.execute(
            "INSERT INTO uploads (id, tenant_id, template_id, filename, source_kind, status,"
            " file_sha256, file_path, file_size, source_signature, dataset_sha256, row_count)"
            " VALUES (%s, %s, %s, 'sales.csv', 'template', 'processing', 'f', '/x', 1, 's', %s,"
            " %s)",
            (
                upload,
                tenant,
                template,
                dataset_sha256 or hash_records(RECORDS),
                len(RECORDS),
            ),
        )
        for i, rec in enumerate(RECORDS):
            conn.execute(
                "INSERT INTO raw_rows (upload_id, row_index, data) VALUES (%s, %s, %s)",
                (upload, i, Jsonb(rec)),
            )
        conn.execute(
            "INSERT INTO audit_runs (id, tenant_id, upload_id, test_codes, params, roles, status)"
            " VALUES (%s, %s, %s, %s, %s, %s, 'queued')",
            (run, tenant, upload, Jsonb(test_codes), Jsonb({}), Jsonb(ROLES)),
        )
    return run


def _run(conn, run_id):
    return conn.execute(
        "SELECT r.*, u.status AS upload_status, u.dataset_sha256 AS upload_sha"
        " FROM audit_runs r JOIN uploads u ON u.id = r.upload_id WHERE r.id = %s",
        (run_id,),
    ).fetchone()


def _logs(conn, run_id):
    return conn.execute(
        "SELECT action, actor, params, result FROM audit_log WHERE run_id = %s ORDER BY id",
        (run_id,),
    ).fetchall()


@pytest.mark.parametrize(
    "test_codes",
    [
        pytest.param(TEST_CODES, id="spec"),
        pytest.param(["duplicates", "gaps"]),
    ],
)
def test_run_audit_job_happy_path(conn, test_codes):
    run_id = _seed(conn, test_codes=test_codes)

    assert run_audit_job(str(run_id)) == str(run_id)

    run = _run(conn, run_id)
    assert run["status"] == "done"
    assert run["error"] is None
    assert run["started_at"] is not None and run["finished_at"] is not None
    assert run["dataset_sha256"] == run["upload_sha"] == hash_records(RECORDS)
    assert run["upload_status"] == "done"

    findings = conn.execute(
        "SELECT test_code, severity, summary, row_refs, data FROM audit_findings"
        " WHERE run_id = %s ORDER BY id",
        (run_id,),
    ).fetchall()
    dupes = [f for f in findings if f["test_code"] == "duplicates"]
    assert len(dupes) == 1
    assert dupes[0]["severity"] == "warning"
    assert sorted(dupes[0]["row_refs"]) == [2, 3]
    gaps = [f for f in findings if f["test_code"] == "gaps"]
    assert len(gaps) == 1
    assert gaps[0]["data"]["missing"] == [5]

    logs = _logs(conn, run_id)
    assert [entry["action"] for entry in logs] == (
        ["audit.run"] + ["audit.test"] * len(test_codes) + ["audit.run"]
    )
    assert all(entry["actor"] == "worker" for entry in logs)
    tests = {entry["params"]["test_code"]: entry["result"] for entry in logs[1:-1]}
    assert set(tests) == set(test_codes)
    assert tests["duplicates"]["finding_count"] == 1
    assert tests["duplicates"]["by_severity"] == {"warning": 1}
    assert tests["gaps"]["finding_count"] == 1
    assert all(isinstance(t["duration_ms"], int) for t in tests.values())
    final = logs[-1]["result"]
    assert final["status"] == "done"
    assert final["finding_count"] == len(findings)
    assert final["dataset_sha256"] == hash_records(RECORDS)
    assert final["row_count"] == len(RECORDS)


def test_run_audit_job_tampered_hash_fails(conn):
    run_id = _seed(conn, dataset_sha256="0" * 64)

    with pytest.raises(RuntimeError, match="integrity check failed"):
        run_audit_job(str(run_id))

    run = _run(conn, run_id)
    assert run["status"] == "failed"
    assert run["error"] == "integrity check failed"
    assert run["dataset_sha256"] is None
    assert run["upload_status"] == "failed"
    count = conn.execute(
        "SELECT count(*) AS n FROM audit_findings WHERE run_id = %s", (run_id,)
    ).fetchone()
    assert count["n"] == 0
    logs = _logs(conn, run_id)
    assert [entry["action"] for entry in logs] == ["audit.run", "audit.run"]
    assert logs[0]["result"]["status"] == "running"
    assert logs[-1]["result"]["status"] == "failed"
    assert logs[-1]["result"]["error"] == "integrity check failed"


def test_run_audit_job_not_queued_is_rejected(conn):
    run_id = _seed(conn, test_codes=["duplicates"])
    run_audit_job(str(run_id))

    with pytest.raises(LookupError):
        run_audit_job(str(run_id))
    assert _run(conn, run_id)["status"] == "done"


def _start(conn, run_id, minutes_ago: int) -> None:
    """Simulate a worker that claimed the run and then died."""
    conn.execute(
        "UPDATE audit_runs SET status = 'running', started_at = now() - make_interval(mins => %s)"
        " WHERE id = %s",
        (minutes_ago, run_id),
    )


def test_reaper_fails_stale_run_and_logs(conn):
    run_id = _seed(conn, test_codes=["duplicates"])
    _start(conn, run_id, STALE_AFTER_MINUTES + 5)

    assert run_id in reap_stale_runs()

    run = _run(conn, run_id)
    assert run["status"] == "failed"
    assert run["error"] == "worker lost (stale run)"
    assert run["finished_at"] is not None
    assert run["upload_status"] == "failed"
    last = _logs(conn, run_id)[-1]
    assert (last["action"], last["actor"]) == ("audit.run", "worker")
    assert last["result"]["status"] == "failed"
    assert last["result"]["error"] == "worker lost (stale run)"

    # a second pass (or a late error from the lost job) changes nothing and logs nothing
    n_logs = len(_logs(conn, run_id))
    assert run_id not in reap_stale_runs()
    assert len(_logs(conn, run_id)) == n_logs


def test_reaper_leaves_recent_running_and_finished_runs(conn):
    recent = _seed(conn, test_codes=["duplicates"])
    _start(conn, recent, STALE_AFTER_MINUTES - 5)
    done = _seed(conn, test_codes=["duplicates"])
    run_audit_job(str(done))
    conn.execute(
        "UPDATE audit_runs SET started_at = now() - interval '1 day' WHERE id = %s", (done,)
    )

    reaped = reap_stale_runs()

    assert recent not in reaped and done not in reaped
    assert _run(conn, recent)["status"] == "running"
    assert _run(conn, done)["status"] == "done"
