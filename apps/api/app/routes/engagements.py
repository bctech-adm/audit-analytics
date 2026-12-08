"""Engagements: client + period + materiality + JE screening parameters (docs/API.md)."""

from __future__ import annotations

import uuid
from datetime import date, timedelta

import psycopg
from audit_engine.tests._contra import check_params as check_contra_params
from audit_engine.tests.je_risk_screening import DEFAULTS as SCREENING_DEFAULTS
from fastapi import APIRouter, HTTPException
from psycopg.types.json import Jsonb
from pydantic import BaseModel, Field

from app import db, workpaper
from app.auth import Conn, CurrentTenant, Tenant

router = APIRouter()

COLS = (
    "id, client_name, period_start, period_end, balance_date, overall_materiality,"
    " performance_materiality, screening_params, fs_grouping, stage, created_at, updated_at,"
    " locked_at, locked_by, archive_sha256, archive_size, report_date"
)
# K2 default window around period end, as in the sample KKP (28 Dec – 15 Jan for FY Dec 31).
WINDOW_BEFORE_DAYS = 3
WINDOW_AFTER_DAYS = 15
CONTRA_MAX_JOURNALS = 3  # K11 rarity, on by default inside an engagement


class EngagementIn(BaseModel):
    client_name: str = Field(min_length=1)
    period_start: date
    period_end: date
    balance_date: date | None = None  # defaults to period_end
    report_date: date | None = None  # planned audit report date (C6 portfolio)
    overall_materiality: float | None = Field(default=None, ge=0)
    performance_materiality: float | None = Field(default=None, ge=0)
    screening_params: dict = {}


class EngagementPatch(BaseModel):
    client_name: str | None = Field(default=None, min_length=1)
    period_start: date | None = None
    period_end: date | None = None
    balance_date: date | None = None
    report_date: date | None = None
    overall_materiality: float | None = Field(default=None, ge=0)
    performance_materiality: float | None = Field(default=None, ge=0)
    screening_params: dict | None = None


def check_screening_params(params: dict) -> None:
    unknown = sorted(set(params) - set(SCREENING_DEFAULTS))
    if unknown:
        raise HTTPException(status_code=400, detail=f"unknown screening params: {unknown}")
    try:
        check_contra_params(params)
    except ValueError as e:
        raise HTTPException(status_code=400, detail=str(e)) from e


# Set only by the confirmed account map (PUT /engagements/{id}/account-map, logged).
MAP_KEYS = ("contra_rule_set", "account_map", "disabled_rules")


def screening_params(eng: dict) -> dict:
    """je_risk_screening params derived from the engagement (explicit overrides win). Pure."""
    pe: date = eng["period_end"]
    pm = eng["performance_materiality"]
    sp = eng["screening_params"] or {}
    legacy = bool(sp.get("account_categories")) and not sp.get("account_map")
    base = {
        "window_start": (pe - timedelta(days=WINDOW_BEFORE_DAYS)).isoformat(),
        "window_end": (pe + timedelta(days=WINDOW_AFTER_DAYS)).isoformat(),
        "performance_materiality": float(pm) if pm is not None else None,
        "contra_max_journals": CONTRA_MAX_JOURNALS,
        # account map + Indonesian matrix (account_map.py); v1 prefixes until a map is confirmed
        "contra_rule_set": "v1" if legacy else "id-1",
    }
    return {**base, **sp}


def load_engagement(conn: psycopg.Connection, tenant: Tenant, engagement_id) -> dict:
    member, args = tenant.engagement_clause("id")
    row = conn.execute(
        f"SELECT {COLS} FROM engagements WHERE id = %s AND tenant_id = %s{member}",
        (engagement_id, tenant.id, *args),
    ).fetchone()
    if not row:
        raise HTTPException(status_code=404, detail="engagement not found")
    return row


def latest_gl_run_id(conn: psycopg.Connection, tenant_id, engagement_id):
    """Id of the latest finished general-ledger run of the engagement (or None)."""
    row = conn.execute(
        "SELECT r.id FROM audit_runs r JOIN uploads u ON u.id = r.upload_id"
        " JOIN templates t ON t.id = u.template_id"
        " WHERE u.engagement_id = %s AND r.tenant_id = %s AND t.code = 'general-ledger'"
        " AND r.status = 'done' ORDER BY r.created_at DESC, r.id LIMIT 1",
        (engagement_id, tenant_id),
    ).fetchone()
    return row["id"] if row else None


def _public(eng: dict) -> dict:
    return {**eng, "effective_screening_params": {**SCREENING_DEFAULTS, **screening_params(eng)}}


@router.post("/engagements", status_code=201)
def create_engagement(body: EngagementIn, conn: Conn, tenant: CurrentTenant) -> dict:
    if body.period_end < body.period_start:
        raise HTTPException(status_code=400, detail="period_end before period_start")
    check_screening_params(body.screening_params)
    eid = uuid.uuid4()
    values = body.model_dump()
    values["balance_date"] = values["balance_date"] or body.period_end
    with conn.transaction():
        conn.execute(
            "INSERT INTO engagements (id, tenant_id, client_name, period_start, period_end,"
            " balance_date, overall_materiality, performance_materiality, screening_params,"
            " report_date) VALUES (%s,%s,%s,%s,%s,%s,%s,%s,%s,%s)",
            (
                eid,
                tenant.id,
                values["client_name"],
                values["period_start"],
                values["period_end"],
                values["balance_date"],
                values["overall_materiality"],
                values["performance_materiality"],
                Jsonb(values["screening_params"]),
                values["report_date"],
            ),
        )
        db.log_action(
            conn,
            action="engagement.create",
            actor=tenant.actor,
            tenant_id=tenant.id,
            params=values,
            result={"engagement_id": str(eid)},
        )
        if tenant.user_id:  # the creator is the first team member
            conn.execute(
                "INSERT INTO engagement_members (engagement_id, user_id, added_by)"
                " VALUES (%s,%s,%s)",
                (eid, tenant.user_id, tenant.actor),
            )
    return _public(load_engagement(conn, tenant, eid))


MEMBER_MANAGERS = ("manager", "partner", "admin")


class MembersIn(BaseModel):
    user_ids: list[uuid.UUID]


def load_members(conn: psycopg.Connection, engagement_id) -> list[dict]:
    return conn.execute(
        "SELECT u.id, u.name, u.role, u.active, m.added_at, m.added_by"
        " FROM engagement_members m JOIN users u ON u.id = m.user_id"
        " WHERE m.engagement_id = %s AND m.removed_at IS NULL ORDER BY u.name",
        (engagement_id,),
    ).fetchall()


@router.get("/engagements/{engagement_id}/members")
def get_members(engagement_id: uuid.UUID, conn: Conn, tenant: CurrentTenant) -> list[dict]:
    load_engagement(conn, tenant, engagement_id)
    return load_members(conn, engagement_id)


@router.put("/engagements/{engagement_id}/members")
def put_members(
    engagement_id: uuid.UUID, body: MembersIn, conn: Conn, tenant: CurrentTenant
) -> list[dict]:
    """Replace the team. Allowed for admins / API key and for managers or partners on the team."""
    load_engagement(conn, tenant, engagement_id)
    if tenant.user_id and tenant.role not in MEMBER_MANAGERS:
        raise HTTPException(status_code=403, detail="hanya manajer, partner, atau admin")
    wanted = set(body.user_ids)
    valid = {
        r["id"]
        for r in conn.execute(
            "SELECT id FROM users WHERE tenant_id = %s AND active AND id = ANY(%s)",
            (tenant.id, list(wanted)),
        )
    }
    if wanted - valid:
        raise HTTPException(status_code=400, detail="unknown or inactive user")
    if tenant.user_id and not tenant.sees_all and tenant.user_id not in wanted:
        raise HTTPException(status_code=400, detail="tidak dapat mengeluarkan diri sendiri")
    with conn.transaction():
        conn.execute("SELECT 1 FROM engagements WHERE id = %s FOR UPDATE", (engagement_id,))
        current = {m["id"] for m in load_members(conn, engagement_id)}
        added, removed = wanted - current, current - wanted
        for uid in added:
            conn.execute(
                "INSERT INTO engagement_members (engagement_id, user_id, added_by)"
                " VALUES (%s,%s,%s)",
                (engagement_id, uid, tenant.actor),
            )
        if removed:
            conn.execute(
                "UPDATE engagement_members SET removed_at = now() WHERE engagement_id = %s"
                " AND user_id = ANY(%s) AND removed_at IS NULL",
                (engagement_id, list(removed)),
            )
        db.log_action(
            conn,
            action="engagement.members",
            actor=tenant.actor,
            tenant_id=tenant.id,
            params={"engagement_id": str(engagement_id)},
            result={"added": sorted(map(str, added)), "removed": sorted(map(str, removed))},
        )
    return load_members(conn, engagement_id)


@router.get("/engagements")
def list_engagements(conn: Conn, tenant: CurrentTenant) -> list[dict]:
    member, args = tenant.engagement_clause("id")
    return conn.execute(
        f"SELECT {COLS} FROM engagements WHERE tenant_id = %s{member} ORDER BY created_at DESC, id",
        (tenant.id, *args),
    ).fetchall()


@router.get("/engagements/{engagement_id}")
def get_engagement(engagement_id: uuid.UUID, conn: Conn, tenant: CurrentTenant) -> dict:
    return _public(load_engagement(conn, tenant, engagement_id))


@router.patch("/engagements/{engagement_id}")
def update_engagement(
    engagement_id: uuid.UUID, body: EngagementPatch, conn: Conn, tenant: CurrentTenant
) -> dict:
    changes = body.model_dump(exclude_unset=True)
    new_sp = changes.get("screening_params") or {}
    if "screening_params" in changes:
        check_screening_params(new_sp)
        changes["screening_params"] = Jsonb(changes["screening_params"] or {})
    load_engagement(conn, tenant, engagement_id)  # 404 unless visible to the caller
    with conn.transaction():
        before = conn.execute(
            f"SELECT {COLS} FROM engagements WHERE id = %s AND tenant_id = %s FOR UPDATE",
            (engagement_id, tenant.id),
        ).fetchone()
        if not before:
            raise HTTPException(status_code=404, detail="engagement not found")
        old_sp = before["screening_params"] or {}
        if "screening_params" in changes and any(old_sp.get(k) != new_sp.get(k) for k in MAP_KEYS):
            raise HTTPException(
                status_code=400,
                detail=f"{', '.join(MAP_KEYS)} change only via PUT /engagements/{{id}}/account-map",
            )
        if changes:
            sets = ", ".join(f"{k} = %s" for k in changes)
            try:
                conn.execute(
                    f"UPDATE engagements SET {sets}, updated_at = now() WHERE id = %s",
                    (*changes.values(), engagement_id),
                )
            except psycopg.errors.CheckViolation as e:
                raise HTTPException(status_code=400, detail="period_end before period_start") from e
        after = load_engagement(conn, tenant, engagement_id)
        db.log_action(
            conn,
            action="engagement.update",
            actor=tenant.actor,
            tenant_id=tenant.id,
            params={
                "engagement_id": str(engagement_id),
                "changes": body.model_dump(exclude_unset=True),
            },
            result={"before": before, "after": after},
        )
    return _public(after)


@router.get("/engagements/{engagement_id}/overview")
def engagement_overview(engagement_id: uuid.UUID, conn: Conn, tenant: CurrentTenant) -> dict:
    """Engagement + its uploads + the latest finished general-ledger run with the
    summary finding of each test (dashboard data, docs/API.md)."""
    eng = _public(load_engagement(conn, tenant, engagement_id))
    uploads = conn.execute(
        "SELECT u.id, u.filename, t.code AS template_code, t.name AS template_name, u.status,"
        " u.row_count, u.file_sha256, u.dataset_sha256, u.created_at"
        " FROM uploads u JOIN templates t ON t.id = u.template_id"
        " WHERE u.engagement_id = %s AND u.tenant_id = %s ORDER BY u.created_at DESC, u.id",
        (engagement_id, tenant.id),
    ).fetchall()
    runs = conn.execute(
        "SELECT r.id, r.upload_id, r.status, r.test_codes, r.params, r.datasets,"
        " r.dataset_sha256, r.error, r.created_at, r.finished_at"
        " FROM audit_runs r JOIN uploads u ON u.id = r.upload_id"
        " WHERE u.engagement_id = %s AND r.tenant_id = %s ORDER BY r.created_at DESC, r.id",
        (engagement_id, tenant.id),
    ).fetchall()
    latest_id = latest_gl_run_id(conn, tenant.id, engagement_id)
    latest = next((r for r in runs if r["id"] == latest_id), None)
    summaries: dict[str, dict] = {}
    if latest:
        for f in conn.execute(
            "SELECT test_code, severity, summary, data FROM audit_findings"
            " WHERE run_id = %s AND data->>'kind' = 'summary' ORDER BY id",
            (latest["id"],),
        ):
            summaries[f["test_code"]] = f
    risk_entries = conn.execute(
        "SELECT id, kind, ref, data FROM wp_entries WHERE engagement_id = %s AND kind = 'risk'",
        (engagement_id,),
    ).fetchall()
    risks = workpaper.current(risk_entries)["risk"]
    return {
        "engagement": eng,
        "uploads": uploads,
        "runs": runs,
        "latest_run": latest,
        "summaries": summaries,
        "risks": {"total": len(risks),
                  "unanswered": [e["ref"] for e in risks if not e["data"]["response_refs"]]},
    }  # fmt: skip
