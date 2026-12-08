"""C5 lock & archive (docs/API.md). Locking is permanent: a partner locks an engagement in the
reporting stage once its checklist and partner sign-off are complete; the archive bundle (KKP
workbooks, run results, evidence, audit-log extract, manifest with every SHA-256) is built once,
stored write-once and its hash logged. DB triggers (0016_lock.sql) refuse later writes."""

from __future__ import annotations

import json
import re
import uuid
from datetime import UTC, datetime
from pathlib import Path

import psycopg
from audit_engine.archive import build_bundle, lock_blockers
from audit_engine.checklists import VERSION
from fastapi import APIRouter, HTTPException, Response

from app import db, storage
from app.auth import Conn, CurrentTenant
from app.routes.engagements import load_engagement
from app.routes.risks import get_risks_xlsx
from app.routes.runs import get_kkp_xlsx, get_results_xlsx
from app.routes.uploads import latest_dataset
from app.routes.workpaper import (
    build_workpaper,
    get_analytical_review_xlsx,
    get_lead_sheets_xlsx,
    get_sad_xlsx,
)
from app.routes.wp_index import get_index

router = APIRouter()


def _safe(name: str) -> str:
    return re.sub(r"[^\w.\- ]", "_", Path(name).name) or "file"


def _state(
    conn: psycopg.Connection, tenant, engagement_id
) -> tuple[dict, dict, list[dict], list[str]]:
    """(engagement, workpaper, runs, lock blockers)."""
    eng = load_engagement(conn, tenant, engagement_id)
    wp = build_workpaper(conn, tenant.id, engagement_id)
    runs = conn.execute(
        "SELECT r.id, r.upload_id, r.status, r.test_codes, r.dataset_sha256, r.finished_at"
        " FROM audit_runs r JOIN uploads u ON u.id = r.upload_id"
        " WHERE u.engagement_id = %s AND r.tenant_id = %s ORDER BY r.created_at, r.id",
        (engagement_id, tenant.id),
    ).fetchall()
    checklist = {e["ref"]: e["data"]["status"] for e in wp["entries"]["checklist"]}
    blockers = lock_blockers(
        eng["stage"],
        checklist,
        wp["entries"]["signoff"],
        sum(r["status"] in ("queued", "running") for r in runs),
        eng["locked_at"] is not None,
    )
    return eng, wp, runs, blockers


def _status(eng: dict, blockers: list[str]) -> dict:
    return {
        "locked": eng["locked_at"] is not None,
        "locked_at": eng["locked_at"],
        "locked_by": eng["locked_by"],
        "archive_sha256": eng["archive_sha256"],
        "archive_size": eng["archive_size"],
        "blockers": blockers,
    }


@router.get("/engagements/{engagement_id}/lock")
def get_lock(engagement_id: uuid.UUID, conn: Conn, tenant: CurrentTenant) -> dict:
    eng, _, _, blockers = _state(conn, tenant, engagement_id)
    return _status(eng, blockers)


def _bundle(
    conn: psycopg.Connection, tenant, eng: dict, wp: dict, runs: list[dict]
) -> tuple[bytes, dict]:
    """Gather every document of the engagement and zip it with its manifest. The KKP exports
    re-verify their datasets (409 on a mismatch) and are logged as `report.export`."""
    eid = eng["id"]
    files: dict[str, bytes] = {}
    done = [r for r in runs if r["status"] == "done"]
    for r in done:
        files[f"results/Hasil-Uji-{r['id']}.xlsx"] = get_results_xlsx(r["id"], conn, tenant).body
    je = [r for r in done if "je_risk_screening" in r["test_codes"]]
    if je:
        files["kkp/KKP-Uji-Jurnal.xlsx"] = get_kkp_xlsx(je[-1]["id"], conn, tenant).body
    if latest_dataset(conn, tenant.id, eid, "trial-balance"):
        files["kkp/Lead-Schedule.xlsx"] = get_lead_sheets_xlsx(eid, conn, tenant).body
        files["kkp/Analytical-Review.xlsx"] = get_analytical_review_xlsx(eid, conn, tenant).body
    files["kkp/SAD.xlsx"] = get_sad_xlsx(eid, conn, tenant).body
    files["kkp/Risk-Register.xlsx"] = get_risks_xlsx(eid, conn, tenant).body

    evidence = conn.execute(
        "SELECT id, target_kind, target_ref, filename, file_sha256, file_path, file_size,"
        " uploaded_by FROM evidence WHERE engagement_id = %s ORDER BY created_at, id",
        (eid,),
    ).fetchall()
    for e in evidence:
        path = (
            f"evidence/{e['target_kind']}-{_safe(e['target_ref'])}/{e['id']}-{_safe(e['filename'])}"
        )
        files[path] = storage.read_verified(Path(e["file_path"]), e["file_sha256"])

    uploads = conn.execute(
        "SELECT u.id, u.filename, t.code AS template_code, u.status, u.row_count, u.file_sha256,"
        " u.dataset_sha256, u.created_at FROM uploads u JOIN templates t ON t.id = u.template_id"
        " WHERE u.engagement_id = %s AND u.tenant_id = %s ORDER BY u.created_at, u.id",
        (eid, tenant.id),
    ).fetchall()
    log = conn.execute(
        "SELECT id, action, actor, upload_id, run_id, params, result, created_at FROM audit_log"
        " WHERE tenant_id = %(t)s AND (params->>'engagement_id' = %(e)s"
        " OR upload_id IN (SELECT id FROM uploads WHERE engagement_id = %(eid)s)"
        " OR run_id IN (SELECT r.id FROM audit_runs r JOIN uploads u ON u.id = r.upload_id"
        "               WHERE u.engagement_id = %(eid)s)) ORDER BY id",
        {"t": tenant.id, "e": str(eid), "eid": eid},
    ).fetchall()
    files["audit_log.json"] = json.dumps(log, indent=1, ensure_ascii=False, default=str).encode()
    entries = conn.execute(
        "SELECT id, kind, ref, author, created_at FROM wp_entries WHERE engagement_id = %s ORDER BY id",
        (eid,),
    ).fetchall()
    return build_bundle(files, {
        "generated_at": datetime.now(UTC).isoformat(timespec="seconds"),
        "locked_by": tenant.actor,
        "engagement": {k: eng[k] for k in ("id", "client_name", "period_start", "period_end",
                                           "balance_date", "overall_materiality",
                                           "performance_materiality")},
        "checklist_version": VERSION,
        "state_hash": wp["state_hash"],
        "signoffs": [{"slot": e["ref"], "entry_id": e["id"], "name": e["data"].get("name"),
                      "date": e["data"].get("date"), "stale": e["stale"]}
                     for e in wp["entries"]["signoff"]],
        "index": get_index(eid, conn, tenant)["rows"],
        "uploads": uploads,
        "runs": runs,
        "wp_entries": entries,
        "evidence": [{k: e[k] for k in ("id", "target_kind", "target_ref", "filename",
                                         "file_sha256", "file_size", "uploaded_by")}
                     for e in evidence],
        "audit_log_entries": len(log),
    })  # fmt: skip


def _fingerprint(conn: psycopg.Connection, engagement_id) -> dict:
    """Everything the bundle is built from that can grow: entries, evidence, uploads, runs."""
    return conn.execute(
        "SELECT (SELECT max(id) FROM wp_entries WHERE engagement_id = %(e)s) AS entries,"
        " (SELECT count(*) FROM evidence WHERE engagement_id = %(e)s) AS evidence,"
        " (SELECT count(*) FROM uploads WHERE engagement_id = %(e)s) AS uploads,"
        " (SELECT count(*) FROM audit_runs r JOIN uploads u ON u.id = r.upload_id"
        "  WHERE u.engagement_id = %(e)s AND r.status = 'done') AS runs",
        {"e": engagement_id},
    ).fetchone()


@router.post("/engagements/{engagement_id}/lock")
def lock_engagement(engagement_id: uuid.UUID, conn: Conn, tenant: CurrentTenant) -> dict:
    """Lock (permanent) + archive. Partner only; 409 with the blockers when not ready."""
    if tenant.role != "partner":
        raise HTTPException(status_code=403, detail="hanya partner yang boleh mengunci perikatan")
    eng, wp, runs, blockers = _state(conn, tenant, engagement_id)
    if blockers:
        raise HTTPException(status_code=409, detail="; ".join(blockers))
    before = _fingerprint(conn, engagement_id)
    try:
        data, manifest = _bundle(conn, tenant, eng, wp, runs)
    except storage.IntegrityError as e:
        raise HTTPException(status_code=409, detail=str(e)) from e
    path, sha = storage.store_archive(data, tenant.id, engagement_id)
    try:
        with conn.transaction():
            # re-check under the row lock: nothing may have changed while the bundle was built
            conn.execute("SELECT 1 FROM engagements WHERE id = %s FOR UPDATE", (engagement_id,))
            _, _, _, blockers = _state(conn, tenant, engagement_id)
            if blockers or _fingerprint(conn, engagement_id) != before:
                raise HTTPException(
                    status_code=409, detail="perikatan berubah saat arsip dibuat; ulangi"
                )
            conn.execute(
                "UPDATE engagements SET stage = 'archived', locked_at = now(), locked_by = %s,"
                " archive_path = %s, archive_sha256 = %s, archive_size = %s, updated_at = now()"
                " WHERE id = %s",
                (tenant.actor, str(path), sha, len(data), engagement_id),
            )
            db.log_action(
                conn,
                action="engagement.lock",
                actor=tenant.actor,
                tenant_id=tenant.id,
                params={"engagement_id": str(engagement_id), "checklist_version": VERSION},
                result={"before": eng["stage"], "after": "archived", "archive_sha256": sha,
                        "archive_bytes": len(data), "state_hash": wp["state_hash"],
                        "files": manifest["files"],
                        "audit_log_entries": manifest["audit_log_entries"]},
            )  # fmt: skip
    except BaseException:
        storage.discard(path)  # never referenced by the DB
        raise
    return get_lock(engagement_id, conn, tenant)


@router.get("/engagements/{engagement_id}/archive.zip")
def get_archive(engagement_id: uuid.UUID, conn: Conn, tenant: CurrentTenant) -> Response:
    """The stored bundle, re-hashed before it is served (409 when it changed); logged."""
    eng = load_engagement(conn, tenant, engagement_id)
    if not eng["locked_at"]:
        raise HTTPException(status_code=404, detail="perikatan belum dikunci")
    path = conn.execute(
        "SELECT archive_path FROM engagements WHERE id = %s", (engagement_id,)
    ).fetchone()["archive_path"]
    try:
        data = storage.read_verified(Path(path), eng["archive_sha256"])
    except storage.IntegrityError as e:
        raise HTTPException(status_code=409, detail=str(e)) from e
    with conn.transaction():
        db.log_action(
            conn,
            action="report.export",
            actor=tenant.actor,
            tenant_id=tenant.id,
            params={"format": "archive.zip", "engagement_id": str(engagement_id)},
            result={"bytes": len(data), "sha256": eng["archive_sha256"]},
        )
    return Response(
        data,
        media_type="application/zip",
        headers={"Content-Disposition": f'attachment; filename="Arsip-{engagement_id}.zip"',
                 "X-Archive-Sha256": eng["archive_sha256"]},
    )  # fmt: skip
