"""Audit runs, findings (+CSV export) and the audit-log listing (read-only)."""

from __future__ import annotations

import csv
import io
import json
import uuid
from typing import Annotated

import psycopg
from fastapi import APIRouter, HTTPException, Query, Response

from app.auth import Conn, CurrentTenant

router = APIRouter()


def load_run(conn: psycopg.Connection, tenant_id: uuid.UUID, run_id: uuid.UUID) -> dict:
    row = conn.execute(
        "SELECT id, upload_id, status, test_codes, params, roles, dataset_sha256, error,"
        " created_at, started_at, finished_at FROM audit_runs WHERE id = %s AND tenant_id = %s",
        (run_id, tenant_id),
    ).fetchone()
    if not row:
        raise HTTPException(status_code=404, detail="run not found")
    return row


def fetch_findings(conn: psycopg.Connection, run_id, test_code: str | None) -> list[dict]:
    sql = (
        "SELECT id, test_code, severity, summary, row_refs, data, created_at"
        " FROM audit_findings WHERE run_id = %s"
    )
    args: list = [run_id]
    if test_code:
        sql += " AND test_code = %s"
        args.append(test_code)
    return conn.execute(sql + " ORDER BY id", args).fetchall()


def findings_csv(findings: list[dict]) -> str:
    buf = io.StringIO()
    w = csv.writer(buf, lineterminator="\n")
    w.writerow(["id", "test_code", "severity", "summary", "row_refs", "data"])
    for f in findings:
        w.writerow(
            [
                f["id"],
                f["test_code"],
                f["severity"],
                f["summary"],
                ";".join(str(r) for r in f["row_refs"]),
                json.dumps(f["data"], ensure_ascii=False, sort_keys=True, default=str),
            ]
        )
    return buf.getvalue()


@router.get("/runs")
def list_runs(conn: Conn, tenant: CurrentTenant, upload_id: uuid.UUID | None = None) -> list[dict]:
    sql = (
        "SELECT r.id, r.upload_id, r.status, r.test_codes, r.created_at, r.finished_at,"
        " (SELECT count(*) FROM audit_findings f WHERE f.run_id = r.id)::int AS finding_count"
        " FROM audit_runs r WHERE r.tenant_id = %s"
    )
    args: list = [tenant.id]
    if upload_id:
        sql += " AND r.upload_id = %s"
        args.append(upload_id)
    return conn.execute(sql + " ORDER BY r.created_at DESC, r.id", args).fetchall()


@router.get("/runs/{run_id}")
def get_run(run_id: uuid.UUID, conn: Conn, tenant: CurrentTenant) -> dict:
    run = load_run(conn, tenant.id, run_id)
    summary: dict[str, dict] = {}
    for r in conn.execute(
        "SELECT test_code, severity, count(*)::int AS n FROM audit_findings WHERE run_id = %s"
        " GROUP BY test_code, severity ORDER BY test_code, severity",
        (run_id,),
    ):
        s = summary.setdefault(r["test_code"], {"test_code": r["test_code"], "count": 0})
        s["count"] += r["n"]
        s.setdefault("by_severity", {})[r["severity"]] = r["n"]
    run["summary"] = list(summary.values())
    return run


@router.get("/runs/{run_id}/findings")
def get_findings(
    run_id: uuid.UUID, conn: Conn, tenant: CurrentTenant, test_code: str | None = None
) -> list[dict]:
    load_run(conn, tenant.id, run_id)
    return fetch_findings(conn, run_id, test_code)


@router.get("/runs/{run_id}/findings.csv")
def get_findings_csv(run_id: uuid.UUID, conn: Conn, tenant: CurrentTenant) -> Response:
    load_run(conn, tenant.id, run_id)
    return Response(
        findings_csv(fetch_findings(conn, run_id, None)),
        media_type="text/csv; charset=utf-8",
        headers={"Content-Disposition": f'attachment; filename="findings-{run_id}.csv"'},
    )


@router.get("/audit-log")
def list_audit_log(
    conn: Conn,
    tenant: CurrentTenant,
    upload_id: uuid.UUID | None = None,
    run_id: uuid.UUID | None = None,
    limit: Annotated[int, Query(ge=1, le=1000)] = 200,
) -> list[dict]:
    sql = (
        "SELECT id, action, actor, upload_id, run_id, params, result, created_at"
        " FROM audit_log WHERE tenant_id = %s"
    )
    args: list = [tenant.id]
    if upload_id:
        sql += " AND upload_id = %s"
        args.append(upload_id)
    if run_id:
        sql += " AND run_id = %s"
        args.append(run_id)
    args.append(limit)
    return conn.execute(sql + " ORDER BY id LIMIT %s", args).fetchall()
