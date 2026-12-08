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
from audit_engine.reports.results import build_results_xlsx
from fastapi import APIRouter, HTTPException, Query, Response

from app import db
from app.auth import Conn, CurrentTenant, Tenant
from app.routes.templates import XLSX_MEDIA
from app.routes.uploads import load_upload
from app.routes.workpaper import build_workpaper, list_evidence, tickmarks_for_export

router = APIRouter()


def load_run(conn: psycopg.Connection, tenant: Tenant, run_id: uuid.UUID) -> dict:
    member, args = tenant.engagement_clause("u.engagement_id", allow_null=True)
    row = conn.execute(
        "SELECT r.id, r.upload_id, r.status, r.test_codes, r.params, r.roles, r.datasets,"
        " r.dataset_sha256, r.error, r.created_at, r.started_at, r.finished_at"
        " FROM audit_runs r JOIN uploads u ON u.id = r.upload_id"
        f" WHERE r.id = %s AND r.tenant_id = %s{member}",
        (run_id, tenant.id, *args),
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
        " FROM audit_runs r JOIN uploads u ON u.id = r.upload_id WHERE r.tenant_id = %s"
    )
    member, member_args = tenant.engagement_clause("u.engagement_id", allow_null=True)
    sql += member
    args: list = [tenant.id, *member_args]
    if upload_id:
        sql += " AND r.upload_id = %s"
        args.append(upload_id)
    return conn.execute(sql + " ORDER BY r.created_at DESC, r.id", args).fetchall()


@router.get("/runs/{run_id}")
def get_run(run_id: uuid.UUID, conn: Conn, tenant: CurrentTenant) -> dict:
    run = load_run(conn, tenant, run_id)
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
    load_run(conn, tenant, run_id)
    return fetch_findings(conn, run_id, test_code)


@router.get("/runs/{run_id}/findings.csv")
def get_findings_csv(run_id: uuid.UUID, conn: Conn, tenant: CurrentTenant) -> Response:
    load_run(conn, tenant, run_id)
    return Response(
        findings_csv(fetch_findings(conn, run_id, None)),
        media_type="text/csv; charset=utf-8",
        headers={"Content-Disposition": f'attachment; filename="findings-{run_id}.csv"'},
    )


@router.get("/runs/{run_id}/kkp.xlsx")
def get_kkp_xlsx(run_id: uuid.UUID, conn: Conn, tenant: CurrentTenant) -> Response:
    """KKP Uji Jurnal workbook for a finished JE run (docs/API.md)."""
    run = load_run(conn, tenant, run_id)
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
    wp = (
        build_workpaper(conn, tenant.id, up["engagement_id"])["entries"]
        if up["engagement_id"]
        else {}
    )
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
        evidence=list_evidence(conn, up["engagement_id"], {"je_test", "topside", "finding"})
        if up["engagement_id"]
        else None,
        tickmarks=tickmarks_for_export(conn, tenant.id, up["engagement_id"])
        if up["engagement_id"]
        else None,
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


@router.get("/runs/{run_id}/results.xlsx")
def get_results_xlsx(run_id: uuid.UUID, conn: Conn, tenant: CurrentTenant) -> Response:
    """All findings of a finished run as flat Excel tables (docs/API.md)."""
    run = load_run(conn, tenant, run_id)
    if run["status"] != "done":
        raise HTTPException(status_code=409, detail="needs a finished run")
    up = conn.execute(
        "SELECT u.filename, u.file_sha256, e.client_name, e.period_start, e.period_end"
        " FROM uploads u LEFT JOIN engagements e ON e.id = u.engagement_id WHERE u.id = %s",
        (run["upload_id"],),
    ).fetchone()
    rows = conn.execute(
        "SELECT row_index, data FROM raw_rows WHERE upload_id = %s ORDER BY row_index",
        (run["upload_id"],),
    ).fetchall()
    if hash_records([r["data"] for r in rows]) != run["dataset_sha256"]:
        raise HTTPException(status_code=409, detail="integrity check failed: dataset changed")
    xlsx = build_results_xlsx(
        meta=[
            ("Klien", up["client_name"]),
            (
                "Periode",
                f"{up['period_start']} s.d. {up['period_end']}" if up["client_name"] else None,
            ),
            ("File data", up["filename"]),
            ("Jumlah baris data", len(rows)),
            ("SHA-256 file asli", up["file_sha256"]),
            ("SHA-256 dataset (diverifikasi)", run["dataset_sha256"]),
            ("ID audit run", str(run_id)),
            ("Run selesai", str(run["finished_at"])),
            ("Diekspor", datetime.now(UTC).isoformat(timespec="seconds")),
        ],
        findings=fetch_findings(conn, run_id, None),
        rows=rows,
        id_field=run["roles"].get("id"),
    )
    with conn.transaction():
        db.log_action(
            conn,
            action="report.export",
            actor=tenant.actor,
            tenant_id=tenant.id,
            upload_id=run["upload_id"],
            run_id=run_id,
            params={"format": "results.xlsx"},
            result={"bytes": len(xlsx), "sha256": hashlib.sha256(xlsx).hexdigest()},
        )
    return Response(
        xlsx,
        media_type=XLSX_MEDIA,
        headers={"Content-Disposition": f'attachment; filename="Hasil-Uji-{run_id}.xlsx"'},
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
    if not tenant.sees_all:
        # members read the log of an upload/run they can open; the tenant-wide log is admin-only
        if not (upload_id or run_id):
            raise HTTPException(status_code=403, detail="filter by upload_id or run_id")
        if upload_id:
            load_upload(conn, tenant, upload_id)
        if run_id:
            load_run(conn, tenant, run_id)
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
