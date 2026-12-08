"""Integration: a GL run with the TB as auxiliary dataset (tb_rollforward), hash-verified."""

from __future__ import annotations

import uuid

import pytest
from audit_engine.integrity.hashing import hash_records
from psycopg.types.json import Jsonb

from worker.jobs import run_audit_job

GL_FIELDS = [("journal_no", "text"), ("account_no", "text"), ("debit", "currency"),
             ("credit", "currency")]  # fmt: skip
GL_ROLES = {"id": "journal_no", "account": "account_no", "debit": "debit", "credit": "credit"}
GL = [
    {"journal_no": "J1", "account_no": "1101", "debit": 100.0, "credit": 0.0},
    {"journal_no": "J1", "account_no": "4101", "debit": 0.0, "credit": 100.0},
]
TB_FIELDS = [("account_no", "text"), ("opening_balance", "currency"),
             ("closing_balance", "currency")]  # fmt: skip
TB_ROLES = {"account": "account_no", "opening": "opening_balance", "closing": "closing_balance"}
TB = [
    {"account_no": "1101", "opening_balance": 50.0, "closing_balance": 150.0},
    {"account_no": "4101", "opening_balance": 0.0, "closing_balance": -90.0},  # 10 off
]


def _dataset(conn, tenant, fields, roles, records, code) -> uuid.UUID:
    template, upload = uuid.uuid4(), uuid.uuid4()
    conn.execute(
        "INSERT INTO templates (id, tenant_id, code, name, roles_json) VALUES (%s,%s,%s,'t',%s)",
        (template, tenant, f"{code}-{template}", Jsonb(roles)),
    )
    for i, (key, dtype) in enumerate(fields):
        conn.execute(
            "INSERT INTO template_fields (id, template_id, key, label, data_type, ord)"
            " VALUES (%s,%s,%s,%s,%s,%s)",
            (uuid.uuid4(), template, key, key, dtype, i),
        )
    conn.execute(
        "INSERT INTO uploads (id, tenant_id, template_id, filename, source_kind, status,"
        " file_sha256, file_path, file_size, source_signature, dataset_sha256, row_count)"
        " VALUES (%s,%s,%s,'f.csv','raw','processing','f','/x',1,'s',%s,%s)",
        (upload, tenant, template, hash_records(records), len(records)),
    )
    for i, rec in enumerate(records):
        conn.execute(
            "INSERT INTO raw_rows (upload_id, row_index, data) VALUES (%s,%s,%s)",
            (upload, i, Jsonb(rec)),
        )
    return upload


def _seed(conn, tb_sha256: str | None = None) -> uuid.UUID:
    tenant, run = uuid.uuid4(), uuid.uuid4()
    with conn.transaction():
        conn.execute(
            "INSERT INTO tenants (id, name, api_key_hash) VALUES (%s,'t',%s)",
            (tenant, uuid.uuid4().hex),
        )
        gl = _dataset(conn, tenant, GL_FIELDS, GL_ROLES, GL, "gl")
        tb = _dataset(conn, tenant, TB_FIELDS, TB_ROLES, TB, "tb")
        spec = {
            "upload_id": str(tb),
            "dataset_sha256": tb_sha256 or hash_records(TB),
            "roles": TB_ROLES,
        }
        conn.execute(
            "INSERT INTO audit_runs (id, tenant_id, upload_id, test_codes, params, roles,"
            " datasets, status) VALUES (%s,%s,%s,%s,'{}',%s,%s,'queued')",
            (run, tenant, gl, Jsonb(["tb_rollforward"]), Jsonb(GL_ROLES), Jsonb({"tb": spec})),
        )
    return run


def test_rollforward_with_verified_tb(conn):
    run_id = _seed(conn)
    run_audit_job(str(run_id))
    run = conn.execute("SELECT status FROM audit_runs WHERE id = %s", (run_id,)).fetchone()
    assert run["status"] == "done"
    errs = conn.execute(
        "SELECT data FROM audit_findings WHERE run_id = %s AND severity = 'error'"
        " AND data->>'kind' = 'rollforward'",
        (run_id,),
    ).fetchall()
    assert [(e["data"]["account"], e["data"]["difference"]) for e in errs] == [("4101", -10.0)]
    log = conn.execute(
        "SELECT params FROM audit_log WHERE run_id = %s AND action = 'audit.run'"
        " AND result->>'status' = 'done'",
        (run_id,),
    ).fetchone()
    assert log["params"]["datasets"]["tb"]["dataset_sha256"] == hash_records(TB)


def test_tampered_tb_hash_fails_run(conn):
    run_id = _seed(conn, tb_sha256="0" * 64)
    with pytest.raises(RuntimeError, match="integrity check failed"):
        run_audit_job(str(run_id))
    run = conn.execute("SELECT status, error FROM audit_runs WHERE id = %s", (run_id,)).fetchone()
    assert run["status"] == "failed" and run["error"] == "integrity check failed"
    assert (
        conn.execute(
            "SELECT count(*) AS n FROM audit_findings WHERE run_id = %s", (run_id,)
        ).fetchone()["n"]
        == 0
    )
