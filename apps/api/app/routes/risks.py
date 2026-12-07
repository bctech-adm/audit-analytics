"""C3 risk register: risks per FS line x assertion linked to their responses (audit tests, runs of
this engagement, KKP refs), with each response's result (docs/API.md).

Risks are working-paper entries (kind risk, ref R-n); every version is logged as `workpaper.risk`."""

from __future__ import annotations

import hashlib
import uuid
from datetime import UTC, datetime

import psycopg
from audit_engine.mapping.fs_lines import FS_LINES
from audit_engine.reports.risk_register import build_risk_register
from audit_engine.risks import ASSERTIONS, KKP_REFS, LEVEL_LABELS, register
from audit_engine.tests.registry import all_tests
from fastapi import APIRouter, HTTPException, Response
from psycopg.types.json import Jsonb

from app import db, workpaper
from app.auth import Conn, CurrentTenant
from app.routes.engagements import load_engagement
from app.routes.templates import XLSX_MEDIA
from app.routes.workpaper import load_entries

router = APIRouter()


class RiskIn(workpaper.RiskData):
    ref: str | None = None  # None = new risk; R-n = new version of that risk
    author: str | None = None  # ignored for logged-in users (their name is used)


def _runs(conn: psycopg.Connection, tenant, engagement_id) -> list[dict]:
    return conn.execute(
        "SELECT r.id, r.status, r.test_codes, r.created_at FROM audit_runs r"
        " JOIN uploads u ON u.id = r.upload_id WHERE u.engagement_id = %s AND r.tenant_id = %s"
        " ORDER BY r.created_at DESC, r.id",
        (engagement_id, tenant.id),
    ).fetchall()


def _result(conn: psycopg.Connection, run: dict, test: str | None) -> dict:
    f = conn.execute(
        "SELECT count(*) FILTER (WHERE data->>'kind' IS DISTINCT FROM 'summary')::int AS n,"
        " min(summary) FILTER (WHERE data->>'kind' = 'summary') AS s"
        " FROM audit_findings WHERE run_id = %s AND (%s::text IS NULL OR test_code = %s)",
        (run["id"], test, test),
    ).fetchone()
    return {"run_id": str(run["id"]), "status": run["status"], "findings": f["n"],
            "summary": f["s"] if test else None}  # fmt: skip


def _register(conn: psycopg.Connection, tenant, engagement_id) -> tuple[dict, list[dict]]:
    """(register() output, current risk entries). A test's result = the latest finished run of
    this engagement that ran it; a run's result = its status and finding count."""
    risks = workpaper.current(load_entries(conn, engagement_id))["risk"]
    runs = _runs(conn, tenant, engagement_id)
    by_id = {str(r["id"]): r for r in runs}
    results: dict[str, dict] = {}
    for e in risks:
        for x in e["data"]["response_refs"]:
            key = f"{x['kind']}:{x['ref']}"
            if key in results:
                continue
            if x["kind"] == "test":
                run = next((r for r in runs if r["status"] == "done"
                            and x["ref"] in r["test_codes"]), None)  # fmt: skip
                if run:
                    results[key] = _result(conn, run, x["ref"])
            elif x["kind"] == "run" and x["ref"] in by_id:
                results[key] = _result(conn, by_id[x["ref"]], None)
    reg = register([{**e["data"], "ref": e["ref"], "entry_id": e["id"],
                     "author": e["author"], "created_at": e["created_at"]} for e in risks],
                   results)  # fmt: skip
    return reg, risks


@router.get("/engagements/{engagement_id}/risks")
def get_risks(engagement_id: uuid.UUID, conn: Conn, tenant: CurrentTenant) -> dict:
    load_engagement(conn, tenant, engagement_id)
    reg, _ = _register(conn, tenant, engagement_id)
    runs = _runs(conn, tenant, engagement_id)
    return {
        **reg,
        "options": {
            "fs_lines": [{"code": k, "label": lb} for k, (lb, _) in FS_LINES.items()],
            "assertions": [{"code": k, "label": v} for k, v in ASSERTIONS.items()],
            "levels": [{"code": k, "label": v} for k, v in LEVEL_LABELS.items()],
            "kkp_refs": [{"code": k, "label": v} for k, v in KKP_REFS.items()],
            "tests": all_tests(),
            "runs": [{"id": str(r["id"]), "status": r["status"], "test_codes": r["test_codes"],
                      "created_at": r["created_at"]} for r in runs],
        },
    }  # fmt: skip


@router.post("/engagements/{engagement_id}/risks", status_code=201)
def put_risk(engagement_id: uuid.UUID, body: RiskIn, conn: Conn, tenant: CurrentTenant) -> dict:
    """Add a risk (ref omitted) or a new version of R-n (also used to delete it)."""
    author = tenant.person(body.author)
    load_engagement(conn, tenant, engagement_id)
    ref = (body.ref or "").strip() or None
    try:
        data = workpaper.validate_data("risk", ref, body.model_dump(exclude={"ref", "author"}))
    except ValueError as e:
        raise HTTPException(status_code=400, detail=str(e)) from e
    with conn.transaction():
        conn.execute("SELECT 1 FROM engagements WHERE id = %s FOR UPDATE", (engagement_id,))
        entries = load_entries(conn, engagement_id)
        prev = next((e for e in workpaper.current(entries)["risk"] if e["ref"] == ref),
                    None) if ref else None  # fmt: skip
        if ref and not prev:
            raise HTTPException(status_code=404, detail=f"risiko {ref} tidak ada")
        if not data["deleted"]:
            run_ids = {str(r["id"]) for r in _runs(conn, tenant, engagement_id)}
            bad = [x["ref"] for x in data["response_refs"]
                   if x["kind"] == "run" and x["ref"] not in run_ids]  # fmt: skip
            if bad:
                raise HTTPException(
                    status_code=400, detail=f"run bukan milik perikatan ini: {', '.join(bad)}"
                )
        if not ref:
            nums = [int(n) for e in entries if e["kind"] == "risk"
                    for _, _, n in [e["ref"].partition("-")] if n.isdigit()]  # fmt: skip
            ref = f"R-{max(nums, default=0) + 1}"
        row = conn.execute(
            "INSERT INTO wp_entries (tenant_id, engagement_id, kind, ref, data, author)"
            " VALUES (%s,%s,'risk',%s,%s,%s) RETURNING id",
            (tenant.id, engagement_id, ref, Jsonb(data), author),
        ).fetchone()
        db.log_action(
            conn,
            action="workpaper.risk",
            actor=tenant.actor,
            tenant_id=tenant.id,
            params={"engagement_id": str(engagement_id), "ref": ref, "author": author},
            result={"entry_id": row["id"], "data": data,
                    "before": prev["data"] if prev else None},
        )  # fmt: skip
    return {"ref": ref, **get_risks(engagement_id, conn, tenant)}


@router.get("/engagements/{engagement_id}/risks.xlsx")
def get_risks_xlsx(engagement_id: uuid.UUID, conn: Conn, tenant: CurrentTenant) -> Response:
    """KKP risk register (RR-0/RR-1); the export is logged with the entry versions it used."""
    eng = load_engagement(conn, tenant, engagement_id)
    reg, risks = _register(conn, tenant, engagement_id)
    entry_ids = [e["id"] for e in risks]
    xlsx = build_risk_register(
        {"client_name": eng["client_name"], "period_start": eng["period_start"],
         "period_end": eng["period_end"]},
        reg,
        {"entry_ids": entry_ids, "generated_at": datetime.now(UTC).isoformat(timespec="seconds")},
    )  # fmt: skip
    with conn.transaction():
        db.log_action(
            conn,
            action="report.export",
            actor=tenant.actor,
            tenant_id=tenant.id,
            params={"format": "risks.xlsx", "engagement_id": str(engagement_id),
                    "entry_ids": entry_ids},
            result={"bytes": len(xlsx), "sha256": hashlib.sha256(xlsx).hexdigest(),
                    "risks": reg["total"], "unanswered": reg["unanswered"]},
        )  # fmt: skip
    return Response(
        xlsx,
        media_type=XLSX_MEDIA,
        headers={
            "Content-Disposition": f'attachment; filename="Risk-Register-{engagement_id}.xlsx"'
        },
    )
