"""C1 engagement stages & stage checklists (docs/API.md).

Item states are working-paper entries (kind checklist, ref = item code); the stage lives on the
engagement and changes only here, logged as `engagement.stage` with before/after."""

from __future__ import annotations

import uuid

from audit_engine.checklists import (
    GATED_STAGE,
    ITEM_CODES,
    ITEMS,
    STAGE_LABELS,
    STAGES,
    VERSION,
    open_required,
)
from fastapi import APIRouter, HTTPException
from psycopg.types.json import Jsonb
from pydantic import BaseModel

from app import db, workpaper
from app.auth import Conn, CurrentTenant
from app.routes.engagements import load_engagement
from app.routes.workpaper import load_entries

router = APIRouter()


class ChecklistIn(workpaper.ChecklistData):
    author: str | None = None  # ignored for logged-in users (their name is used)


class StageIn(BaseModel):
    stage: str
    override_reason: str = ""


def _statuses(entries: list[dict]) -> dict[str, dict]:
    return {e["ref"]: e for e in workpaper.current(entries)["checklist"]}


@router.get("/engagements/{engagement_id}/checklist")
def get_checklist(engagement_id: uuid.UUID, conn: Conn, tenant: CurrentTenant) -> dict:
    eng = load_engagement(conn, tenant, engagement_id)
    cur = _statuses(load_entries(conn, engagement_id))
    items = []
    for i in ITEMS:
        e = cur.get(i["code"])
        items.append({**i, "status": e["data"]["status"] if e else "open",
                      "note": e["data"]["note"] if e else "", "entry": e})  # fmt: skip
    return {
        "version": VERSION,
        "stage": eng["stage"],
        "stages": [{"code": s, "label": STAGE_LABELS[s]} for s in STAGES],
        "gated_stage": GATED_STAGE,
        "items": items,
        "open_required": open_required({i["code"]: i["status"] for i in items}, GATED_STAGE),
    }


@router.put("/engagements/{engagement_id}/checklist/{code}")
def put_checklist_item(
    engagement_id: uuid.UUID, code: str, body: ChecklistIn, conn: Conn, tenant: CurrentTenant
) -> dict:
    if code not in ITEM_CODES:
        raise HTTPException(status_code=404, detail=f"butir checklist {code} tidak ada")
    author = tenant.person(body.author)
    load_engagement(conn, tenant, engagement_id)
    try:
        data = workpaper.validate_data("checklist", code, body.model_dump(exclude={"author"}))
    except ValueError as e:
        raise HTTPException(status_code=400, detail=str(e)) from e
    data["version"] = VERSION
    with conn.transaction():
        conn.execute("SELECT 1 FROM engagements WHERE id = %s FOR UPDATE", (engagement_id,))
        prev = _statuses(load_entries(conn, engagement_id)).get(code)
        row = conn.execute(
            "INSERT INTO wp_entries (tenant_id, engagement_id, kind, ref, data, author)"
            " VALUES (%s,%s,'checklist',%s,%s,%s) RETURNING id",
            (tenant.id, engagement_id, code, Jsonb(data), author),
        ).fetchone()
        db.log_action(
            conn,
            action="workpaper.checklist",
            actor=tenant.actor,
            tenant_id=tenant.id,
            params={"engagement_id": str(engagement_id), "ref": code, "author": author},
            result={"entry_id": row["id"], "data": data,
                    "before": prev["data"] if prev else None},
        )  # fmt: skip
    return get_checklist(engagement_id, conn, tenant)


@router.put("/engagements/{engagement_id}/stage")
def put_stage(engagement_id: uuid.UUID, body: StageIn, conn: Conn, tenant: CurrentTenant) -> dict:
    """Move the engagement to another stage (forward or back). Moving to reporting with open
    required items is refused (409) unless an override reason is given; it is logged."""
    if body.stage not in STAGES:
        raise HTTPException(status_code=400, detail=f"stage harus salah satu dari {STAGES}")
    if body.stage == "archived":
        raise HTTPException(status_code=400, detail="arsip hanya lewat kunci & arsip (C5)")
    reason = body.override_reason.strip()
    load_engagement(conn, tenant, engagement_id)
    with conn.transaction():
        conn.execute("SELECT 1 FROM engagements WHERE id = %s FOR UPDATE", (engagement_id,))
        before = load_engagement(conn, tenant, engagement_id)["stage"]
        if before == "archived":
            raise HTTPException(status_code=409, detail="perikatan sudah diarsip")
        if body.stage == before:
            raise HTTPException(status_code=400, detail=f"perikatan sudah di tahap {before}")
        statuses = {k: e["data"]["status"]
                    for k, e in _statuses(load_entries(conn, engagement_id)).items()}  # fmt: skip
        blocking = open_required(statuses, body.stage)
        if blocking and not reason:
            raise HTTPException(
                status_code=409,
                detail=f"butir wajib belum selesai: {', '.join(blocking)}"
                " (isi alasan override untuk tetap lanjut)",
            )
        conn.execute(
            "UPDATE engagements SET stage = %s, updated_at = now() WHERE id = %s",
            (body.stage, engagement_id),
        )
        db.log_action(
            conn,
            action="engagement.stage",
            actor=tenant.actor,
            tenant_id=tenant.id,
            params={"engagement_id": str(engagement_id), "stage": body.stage,
                    "override_reason": reason or None},
            result={"before": before, "after": body.stage, "open_required": blocking,
                    "checklist_version": VERSION, "overridden": bool(blocking)},
        )  # fmt: skip
    return get_checklist(engagement_id, conn, tenant)
