"""Audit runs, findings (+CSV export) and the audit-log listing (read-only)."""

from __future__ import annotations

import csv
import hashlib
import io
import json
import uuid
from datetime import UTC, datetime
from typing import Annotated

import psycopg
from audit_engine.frames import build_frame
from audit_engine.integrity.hashing import hash_records
from audit_engine.reports.kkp_je import build_kkp_je
from fastapi import APIRouter, HTTPException, Query, Response

from app import db, workpaper
from app.auth import Conn, CurrentTenant
from app.routes.templates import XLSX_MEDIA
from app.routes.workpaper import load_entries

router = APIRouter()


def load_run(conn: psycopg.Connection, tenant_id: uuid.UUID, run_id: uuid.UUID) -> dict:
    row = conn.execute(
        "SELECT id, upload_id, status, test_codes, params, roles, datasets, dataset_sha256, error,"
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


@router.get("/runs/{run_id}/kkp.xlsx")
def get_kkp_xlsx(run_id: uuid.UUID, conn: Conn, tenant: CurrentTenant) -> Response:
    """KKP Uji Jurnal workbook for a finished JE run (docs/API.md)."""
    run = load_run(conn, tenant.id, run_id)
    if run["status"] != "done" or "je_risk_screening" not in run["test_codes"]:
        raise HTTPException(status_code=409, detail="needs a finished run with je_risk_screening")
    up = conn.execute(
        "SELECT u.filename, u.file_sha256, u.template_id, u.engagement_id, e.client_name,"
        " e.period_start, e.period_end, e.balance_date, e.overall_materiality,"
        " e.performance_materiality FROM uploads u LEFT JOIN engagements e"
        " ON e.id = u.engagement_id WHERE u.id = %s",
        (run["upload_id"],),
    ).fetchone()
    fields = conn.execute(
        "SELECT key, data_type FROM template_fields WHERE template_id = %s ORDER BY ord",
        (up["template_id"],),
    ).fetchall()
    rows = conn.execute(
        "SELECT row_index, data FROM raw_rows WHERE upload_id = %s ORDER BY row_index",
        (run["upload_id"],),
    ).fetchall()
    if hash_records([r["data"] for r in rows]) != run["dataset_sha256"]:
        raise HTTPException(status_code=409, detail="integrity check failed: dataset changed")
    findings: dict[str, list[dict]] = {}
    for f in fetch_findings(conn, run_id, None):
        findings.setdefault(f["test_code"], []).append(f)
    wp = workpaper.current(load_entries(conn, up["engagement_id"])) if up["engagement_id"] else {}
    generated_at = datetime.now(UTC).isoformat(timespec="seconds")
    xlsx = build_kkp_je(
        engagement={
            "client_name": up["client_name"] or "—",
            "period_start": up["period_start"],
            "period_end": up["period_end"],
            "balance_date": up["balance_date"],
            "overall_materiality": _num(up["overall_materiality"]),
            "performance_materiality": _num(up["performance_materiality"]),
        },
        gl=build_frame(rows, fields),
        gl_roles=run["roles"],
        findings=findings,
        screening_params=run["params"].get("je_risk_screening", {}),
        provenance={
            "run_id": str(run_id),
            "filename": up["filename"],
            "file_sha256": up["file_sha256"],
            "dataset_sha256": run["dataset_sha256"],
            "tb_dataset_sha256": (run["datasets"].get("tb") or {}).get("dataset_sha256"),
            "generated_at": generated_at,
        },
        workpaper=wp,
    )
    with conn.transaction():
        db.log_action(
            conn,
            action="report.export",
            actor=tenant.actor,
            tenant_id=tenant.id,
            upload_id=run["upload_id"],
            run_id=run_id,
            params={"format": "kkp_je.xlsx"},
            result={"bytes": len(xlsx), "sha256": hashlib.sha256(xlsx).hexdigest()},
        )
    return Response(
        xlsx,
        media_type=XLSX_MEDIA,
        headers={"Content-Disposition": f'attachment; filename="KKP-Uji-Jurnal-{run_id}.xlsx"'},
    )


def _num(v):
    return float(v) if v is not None else None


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
