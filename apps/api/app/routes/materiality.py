"""C2 materiality calculator: benchmarks from the latest TB, OM / PM / clearly trivial with the
auditor's rationale. Saving stores a working-paper entry (kind materiality, ref c2) and writes
the engagement OM/PM in the same logged transaction (docs/API.md)."""

from __future__ import annotations

import uuid

import psycopg
from audit_engine.integrity.hashing import hash_records
from audit_engine.materiality import BENCHMARKS, PM_RANGE, TRIVIAL_RANGE, benchmarks, calculate
from fastapi import APIRouter, HTTPException
from psycopg.types.json import Jsonb

from app import db, workpaper
from app.auth import Conn, CurrentTenant
from app.routes.engagements import load_engagement
from app.routes.uploads import latest_dataset
from app.routes.workpaper import load_entries, tb_balances

router = APIRouter()

REF = "c2"


class MaterialityIn(workpaper.MaterialityData):
    author: str | None = None  # ignored for logged-in users (their name is used)


def _num(v) -> float | None:
    return None if v is None else float(v)


def _tb_benchmarks(conn: psycopg.Connection, tenant_id, eng: dict) -> dict | None:
    """Benchmarks of the latest TB + its provenance, or None without a TB."""
    tb_id = latest_dataset(conn, tenant_id, eng["id"], "trial-balance")
    if not tb_id:
        return None
    sha = conn.execute("SELECT dataset_sha256 FROM uploads WHERE id = %s", (tb_id,)).fetchone()[
        "dataset_sha256"
    ]
    fs_map = (eng["fs_grouping"] or {}).get("fs_map") or {}
    return {
        **benchmarks(tb_balances(conn, tb_id), fs_map),
        "fs_map_confirmed": bool(fs_map),
        "tb_upload_id": str(tb_id),
        "tb_dataset_sha256": sha,
    }


def current_entry(entries: list[dict]) -> dict | None:
    return next(iter(workpaper.current(entries)["materiality"]), None)


@router.get("/engagements/{engagement_id}/materiality")
def get_materiality(engagement_id: uuid.UUID, conn: Conn, tenant: CurrentTenant) -> dict:
    eng = load_engagement(conn, tenant, engagement_id)
    cur = current_entry(load_entries(conn, engagement_id))
    om, pm = _num(eng["overall_materiality"]), _num(eng["performance_materiality"])
    return {
        "tb": _tb_benchmarks(conn, tenant.id, eng),
        "benchmarks": [
            {"code": c, "name": n, "typical": list(r)} for c, (n, r) in BENCHMARKS.items()
        ],
        "pm_range": list(PM_RANGE),
        "trivial_range": list(TRIVIAL_RANGE),
        "engagement": {"om": om, "pm": pm},
        "current": cur,
        # False when OM/PM were edited on the engagement after the calculation was saved
        "in_sync": None if cur is None else (cur["data"]["om"], cur["data"]["pm"]) == (om, pm),
    }


@router.put("/engagements/{engagement_id}/materiality")
def put_materiality(
    engagement_id: uuid.UUID, body: MaterialityIn, conn: Conn, tenant: CurrentTenant
) -> dict:
    """Recompute from the (re-verified) latest TB, store the entry, set OM/PM, log before/after."""
    author = tenant.person(body.author)
    load_engagement(conn, tenant, engagement_id)  # 404 unless visible to the caller
    data = workpaper.validate_data("materiality", REF, body.model_dump(exclude={"author"}))
    with conn.transaction():
        conn.execute("SELECT 1 FROM engagements WHERE id = %s FOR UPDATE", (engagement_id,))
        eng = load_engagement(conn, tenant, engagement_id)
        tb = _tb_benchmarks(conn, tenant.id, eng)
        if tb is None:
            raise HTTPException(status_code=409, detail="belum ada neraca saldo (TB)")
        if not tb["fs_map_confirmed"]:
            raise HTTPException(status_code=409, detail="baris LK belum dikonfirmasi")
        rows = conn.execute(
            "SELECT data FROM raw_rows WHERE upload_id = %s ORDER BY row_index",
            (tb["tb_upload_id"],),
        ).fetchall()
        if hash_records([r["data"] for r in rows]) != tb["tb_dataset_sha256"]:
            raise HTTPException(status_code=409, detail="integrity check failed: dataset changed")
        try:
            calc = calculate(tb["values"], data)
        except ValueError as e:
            raise HTTPException(status_code=400, detail=str(e)) from e
        data = {**data, **calc, "benchmarks": tb["values"],
                "unmapped_accounts": tb["unmapped_accounts"],
                "tb_upload_id": tb["tb_upload_id"],
                "tb_dataset_sha256": tb["tb_dataset_sha256"]}  # fmt: skip
        row = conn.execute(
            "INSERT INTO wp_entries (tenant_id, engagement_id, kind, ref, data, author)"
            " VALUES (%s,%s,'materiality',%s,%s,%s)"
            " RETURNING id, kind, ref, data, author, created_at",
            (tenant.id, engagement_id, REF, Jsonb(data), author),
        ).fetchone()
        conn.execute(
            "UPDATE engagements SET overall_materiality = %s, performance_materiality = %s,"
            " updated_at = now() WHERE id = %s",
            (calc["om"], calc["pm"], engagement_id),
        )
        db.log_action(
            conn,
            action="workpaper.materiality",
            actor=tenant.actor,
            tenant_id=tenant.id,
            upload_id=tb["tb_upload_id"],
            params={"engagement_id": str(engagement_id), "ref": REF, "author": author,
                    "input": body.model_dump(exclude={"author"})},
            result={"entry_id": row["id"], "data": data,
                    "before": {"om": _num(eng["overall_materiality"]),
                               "pm": _num(eng["performance_materiality"])},
                    "after": {"om": calc["om"], "pm": calc["pm"]}},
        )  # fmt: skip
    return get_materiality(engagement_id, conn, tenant)
