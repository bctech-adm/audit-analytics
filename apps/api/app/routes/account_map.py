"""Account categories of an engagement (K11 rule set id-1) and financial-statement lines (set
sak-1): suggested, confirmed by a human, stored on the engagement (screening_params /
fs_grouping) and logged (docs/MAPPING.md "Account categories")."""

from __future__ import annotations

import uuid

import psycopg
from audit_engine.mapping.accounts import suggest_category
from audit_engine.mapping.fs_lines import FS_LINE_SET, FS_LINES, check_fs_map, suggest_fs_line
from audit_engine.tests._contra import CATEGORIES as V1_CATEGORIES
from audit_engine.tests._contra import ID_CATEGORIES, ID_RULES, category_of
from audit_engine.tests._contra import check_params as check_contra_params
from fastapi import APIRouter, HTTPException
from psycopg.types.json import Jsonb
from pydantic import BaseModel

from app import db
from app.auth import Conn, CurrentTenant
from app.routes.engagements import load_engagement
from app.routes.uploads import latest_dataset

router = APIRouter()

# v1 prefix categories -> id-1 category, to prefill from an older K11 setup
V1_TO_ID = {"kas": "kas_bank", "piutang": "piutang_usaha", "persediaan": "persediaan",
            "aset_tetap": "aset_tetap", "utang_usaha": "utang_usaha", "ekuitas": "modal",
            "pendapatan": "pendapatan_usaha", "beban": "beban_usaha"}  # fmt: skip
assert set(V1_TO_ID) == set(V1_CATEGORIES)


class AccountMapIn(BaseModel):
    account_map: dict[str, str]
    disabled_rules: list[dict] = []
    fs_map: dict[str, str] | None = None  # None keeps the confirmed lines as they are
    confirmed_by: str | None = None  # ignored for logged-in users (their name is used)


def gl_accounts(conn: psycopg.Connection, upload_id) -> list[dict]:
    """Accounts of an ingested GL: number, most frequent name, journals, debit, credit."""
    roles = conn.execute(
        "SELECT t.roles_json AS roles FROM uploads u JOIN templates t ON t.id = u.template_id WHERE u.id = %s",
        (upload_id,),
    ).fetchone()["roles"]
    k = {r: roles.get(r) for r in ("account", "account_name", "id", "debit", "credit")}
    return conn.execute(
        "SELECT data->>%(account)s AS account,"
        " mode() WITHIN GROUP (ORDER BY data->>%(account_name)s) AS name,"
        " count(DISTINCT data->>%(id)s)::int AS journals,"
        " coalesce(sum((data->>%(debit)s)::numeric), 0)::float AS debit,"
        " coalesce(sum((data->>%(credit)s)::numeric), 0)::float AS credit"
        " FROM raw_rows WHERE upload_id = %(upload)s AND data->>%(account)s IS NOT NULL"
        " GROUP BY 1 ORDER BY 1",
        {**k, "account_name": k["account_name"] or "", "upload": upload_id},
    ).fetchall()


def tb_accounts(conn: psycopg.Connection, upload_id) -> list[dict]:
    """Accounts of an ingested TB: number and name (one row per account)."""
    roles = conn.execute(
        "SELECT t.roles_json AS roles FROM uploads u JOIN templates t ON t.id = u.template_id WHERE u.id = %s",
        (upload_id,),
    ).fetchone()["roles"]
    return conn.execute(
        "SELECT data->>%(account)s AS account, max(data->>%(account_name)s) AS name"
        " FROM raw_rows WHERE upload_id = %(upload)s AND data->>%(account)s IS NOT NULL"
        " GROUP BY 1 ORDER BY 1",
        {"account": roles["account"], "account_name": roles["account_name"], "upload": upload_id},
    ).fetchall()


def previous_engagement(conn: psycopg.Connection, tenant_id, eng: dict) -> dict | None:
    """Other engagement of the same client (name without case/space differences) with a
    confirmed account map: the latest earlier period, else the nearest later one."""
    return conn.execute(
        "SELECT id, client_name, period_end, screening_params->'account_map' AS account_map,"
        " coalesce(fs_grouping->'fs_map', '{}'::jsonb) AS fs_map"
        " FROM engagements WHERE tenant_id = %s AND id <> %s"
        " AND lower(btrim(client_name)) = lower(btrim(%s))"
        " AND screening_params->'account_map' <> '{}'::jsonb"
        " ORDER BY period_end < %s DESC, abs(period_end - %s), created_at DESC LIMIT 1",
        (tenant_id, eng["id"], eng["client_name"], eng["period_end"], eng["period_end"]),
    ).fetchone()


def build(conn: psycopg.Connection, tenant_id, eng: dict) -> dict:
    sp = eng["screening_params"] or {}
    confirmed: dict = sp.get("account_map") or {}
    prefixes: dict = sp.get("account_categories") or {}
    prev = previous_engagement(conn, tenant_id, eng)
    upload_id = latest_dataset(conn, tenant_id, eng["id"], "general-ledger")
    fs_confirmed: dict = (eng["fs_grouping"] or {}).get("fs_map") or {}
    tb_id = latest_dataset(conn, tenant_id, eng["id"], "trial-balance")
    accounts = gl_accounts(conn, upload_id) if upload_id else []
    known = {a["account"] for a in accounts}
    # TB accounts without GL activity still need a line; confirmed accounts not in this GL
    # stay part of the map
    for a in tb_accounts(conn, tb_id) if tb_id else []:
        if a["account"] not in known:
            accounts.append({**a, "journals": 0, "debit": 0.0, "credit": 0.0})
            known.add(a["account"])
    accounts += [{"account": a, "name": None, "journals": 0, "debit": 0.0, "credit": 0.0}
                 for a in sorted((set(confirmed) | set(fs_confirmed)) - known)]  # fmt: skip
    out = []
    for a in accounts:
        acct = a["account"]
        if acct in confirmed:
            s = {"category": confirmed[acct], "confidence": "tinggi", "source": "dikonfirmasi",
                 "reason": "dikonfirmasi auditor"}  # fmt: skip
        elif prev and acct in prev["account_map"]:
            s = {"category": prev["account_map"][acct], "confidence": "tinggi",
                 "source": "penugasan sebelumnya",
                 "reason": f"dikonfirmasi di penugasan periode {prev['period_end']}"}  # fmt: skip
        elif cat := category_of(acct, prefixes):
            s = {"category": V1_TO_ID[cat], "confidence": "sedang", "source": "awalan K11",
                 "reason": f"kategori awalan K11 sebelumnya: {cat}"}  # fmt: skip
        else:
            s = {**suggest_category(acct, a["name"]), "source": "kamus"}
        if acct in fs_confirmed:
            fs = {"fs_line": fs_confirmed[acct], "confidence": "tinggi", "source": "dikonfirmasi",
                  "reason": "dikonfirmasi auditor"}  # fmt: skip
        elif prev and acct in prev["fs_map"]:
            fs = {"fs_line": prev["fs_map"][acct], "confidence": "tinggi",
                  "source": "penugasan sebelumnya",
                  "reason": f"dikonfirmasi di penugasan periode {prev['period_end']}"}  # fmt: skip
        else:
            # a line is only as reliable as the category it derives from
            cat = confirmed.get(acct) or s["category"]
            conf = "tinggi" if acct in confirmed else s["confidence"]
            fs = {**suggest_fs_line(a["name"], cat), "source": "kamus", "confidence": conf}
        out.append({**a, "confirmed": confirmed.get(acct), "suggestion": s,
                    "fs_confirmed": fs_confirmed.get(acct), "fs_suggestion": fs})  # fmt: skip
    off = {(r["debit"], r["credit"]): r["reason"] for r in sp.get("disabled_rules") or []}
    return {
        "engagement_id": str(eng["id"]),
        "gl_upload_id": str(upload_id) if upload_id else None,
        "tb_upload_id": str(tb_id) if tb_id else None,
        "accounts": out,
        "categories": [{"key": k, "label": lb, "group": g} for k, (lb, g) in ID_CATEGORIES.items()],
        "fs_line_set": FS_LINE_SET,
        "fs_lines": [{"key": k, "label": lb, "section": sec} for k, (lb, sec) in FS_LINES.items()],
        "rules": [
            {
                "debit": d,
                "credit": c,
                "reason": why,
                "enabled": (d, c) not in off,
                "disabled_reason": off.get((d, c)),
            }
            for (d, c), why in ID_RULES.items()
        ],
        "previous_engagement": (
            {
                "id": str(prev["id"]),
                "client_name": prev["client_name"],
                "period_end": str(prev["period_end"]),
            }
            if prev
            else None
        ),
    }


@router.get("/engagements/{engagement_id}/account-map")
def get_account_map(engagement_id: uuid.UUID, conn: Conn, tenant: CurrentTenant) -> dict:
    return build(conn, tenant.id, load_engagement(conn, tenant, engagement_id))


@router.put("/engagements/{engagement_id}/account-map")
def put_account_map(
    engagement_id: uuid.UUID, body: AccountMapIn, conn: Conn, tenant: CurrentTenant
) -> dict:
    body.confirmed_by = tenant.person(body.confirmed_by)
    disabled = [
        {"debit": r.get("debit"), "credit": r.get("credit"), "reason": str(r.get("reason", "")).strip()}
        for r in body.disabled_rules
    ]  # fmt: skip
    new = {"contra_rule_set": "id-1", "account_map": body.account_map, "disabled_rules": disabled}
    try:
        check_contra_params(new)
        if body.fs_map is not None:
            check_fs_map(body.fs_map)
    except ValueError as e:
        raise HTTPException(status_code=400, detail=str(e)) from e
    with conn.transaction():
        conn.execute(
            "SELECT 1 FROM engagements WHERE id = %s AND tenant_id = %s FOR UPDATE",
            (engagement_id, tenant.id),
        )
        eng = load_engagement(conn, tenant, engagement_id)
        before = build(conn, tenant.id, eng)
        old = (eng["screening_params"] or {}).get("account_map") or {}
        sources: dict[str, int] = {}
        overridden = 0
        decisions = []  # accounts set or changed now, with the suggestion shown
        for a in before["accounts"]:
            cat = body.account_map.get(a["account"])
            if cat is None or old.get(a["account"]) == cat:
                continue
            sug = a["suggestion"]
            decisions.append({
                "account": a["account"], "name": a["name"], "old": old.get(a["account"]), "new": cat,
                "suggested": sug["category"], "source": sug["source"], "confidence": sug["confidence"],
            })  # fmt: skip
            if cat == sug["category"]:
                sources[sug["source"]] = sources.get(sug["source"], 0) + 1
            else:
                overridden += 1
        old_fs = (eng["fs_grouping"] or {}).get("fs_map") or {}
        new_fs = old_fs if body.fs_map is None else body.fs_map
        fs_decisions = [
            {"account": a["account"], "name": a["name"], "old": old_fs.get(a["account"]),
             "new": new_fs[a["account"]], "suggested": a["fs_suggestion"]["fs_line"],
             "source": a["fs_suggestion"]["source"],
             "confidence": a["fs_suggestion"]["confidence"]}
            for a in before["accounts"]
            if a["account"] in new_fs and old_fs.get(a["account"]) != new_fs[a["account"]]
        ]  # fmt: skip
        sha = {}
        for key in ("gl_upload_id", "tb_upload_id"):
            uid = before[key]
            row = uid and conn.execute("SELECT dataset_sha256 FROM uploads WHERE id = %s", (uid,))
            sha[key] = row.fetchone()["dataset_sha256"] if row else None
        gl = before["gl_upload_id"]
        conn.execute(
            "UPDATE engagements SET screening_params = %s, fs_grouping = %s, updated_at = now()"
            " WHERE id = %s",
            (
                Jsonb({**(eng["screening_params"] or {}), **new}),
                Jsonb({"fs_line_set": FS_LINE_SET, "fs_map": new_fs} if new_fs else {}),
                engagement_id,
            ),
        )
        db.log_action(
            conn,
            action="account_map.confirm",
            actor=tenant.actor,
            tenant_id=tenant.id,
            upload_id=gl,
            params={
                "engagement_id": str(engagement_id),
                "rule_set": "id-1",
                "gl_upload_id": gl,
                "gl_dataset_sha256": sha["gl_upload_id"],
                "tb_upload_id": before["tb_upload_id"],
                "tb_dataset_sha256": sha["tb_upload_id"],
                "previous_engagement_id": (before["previous_engagement"] or {}).get("id"),
                "confirmed_by": body.confirmed_by,
                "account_map": body.account_map,
                "disabled_rules": disabled,
                "fs_line_set": FS_LINE_SET,
                "fs_map": new_fs,
            },
            result={
                "added": sorted(set(body.account_map) - set(old)),
                "changed": sorted(
                    a for a in old if a in body.account_map and old[a] != body.account_map[a]
                ),
                "removed": sorted(set(old) - set(body.account_map)),
                "accepted_suggestions": sources,  # newly set accounts, by suggestion source
                "overridden_suggestions": overridden,
                "decisions": decisions,
                "fs": {
                    "added": sorted(set(new_fs) - set(old_fs)),
                    "changed": sorted(a for a in old_fs if a in new_fs and old_fs[a] != new_fs[a]),
                    "removed": sorted(set(old_fs) - set(new_fs)),
                    "overridden_suggestions": sum(d["new"] != d["suggested"] for d in fs_decisions),
                    "decisions": fs_decisions,
                },
            },
        )
        return build(conn, tenant.id, load_engagement(conn, tenant, engagement_id))
