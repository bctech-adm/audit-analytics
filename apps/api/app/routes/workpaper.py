"""Working paper per engagement: JE-0 memo, JE-4/JE-5 attribute tests, JE-6 findings, sign-offs,
review notes.

Insert-only versions (table wp_entries); every write is also logged in audit_log.
"""

from __future__ import annotations

import hashlib
import uuid
from datetime import UTC, date, datetime
from typing import Literal

import psycopg
from audit_engine.adjustments import adjusted_tb
from audit_engine.integrity.hashing import hash_records
from audit_engine.je1 import ASPECTS as JE1_ASPECTS
from audit_engine.lead_sheets import lead_sheets
from audit_engine.mapping.fs_lines import FS_LINE_SET, FS_LINES
from audit_engine.reports.analytical_review import build_analytical_review
from audit_engine.reports.lead_sheets import build_lead_sheets
from audit_engine.reports.sad import build_sad
from audit_engine.sad import summarise
from audit_engine.tests.tb_fluctuation import analyse
from audit_engine.tickmarks import backlinks, legend, parse_target
from fastapi import APIRouter, HTTPException, Response
from psycopg.types.json import Jsonb
from pydantic import BaseModel

from app import db, workpaper
from app.auth import Conn, CurrentTenant
from app.routes.engagements import latest_gl_run_id, load_engagement
from app.routes.templates import XLSX_MEDIA
from app.routes.uploads import latest_dataset

router = APIRouter()

DEFAULT_TRIVIAL_PCT = 5.0  # SAD clearly-trivial % until a C2 materiality calculation is saved

SNAPSHOT_KEYS = ("posting_date", "debit_accounts", "credit_accounts", "criteria", "criteria_count",
                 "created_by", "approved_by", "description")  # fmt: skip


class EntryIn(BaseModel):
    kind: Literal[
        "memo",
        "je1",
        "je_test",
        "topside",
        "finding",
        "signoff",
        "review_note",
        "adjustment",
        "tickmark_legend",
        "tickmark",
        "xref",
    ]
    ref: str | None = None
    data: dict
    author: str | None = None  # ignored for logged-in users (their name is used)


def load_entries(conn: psycopg.Connection, engagement_id) -> list[dict]:
    return conn.execute(
        "SELECT id, kind, ref, data, author, created_at FROM wp_entries"
        " WHERE engagement_id = %s ORDER BY id",
        (engagement_id,),
    ).fetchall()


EVIDENCE_COLS = (
    "id, engagement_id, target_kind, target_ref, filename, file_sha256, file_size, description,"
    " uploaded_by, created_at"
)


def list_evidence(conn: psycopg.Connection, engagement_id, kinds=None) -> list[dict]:
    """A4 attachments of the engagement, optionally only those linked to the given target kinds."""
    rows = conn.execute(
        f"SELECT {EVIDENCE_COLS} FROM evidence WHERE engagement_id = %s"
        " ORDER BY target_kind, target_ref, created_at",
        (engagement_id,),
    ).fetchall()
    return [r for r in rows if kinds is None or r["target_kind"] in kinds]


def journal_snapshot(conn: psycopg.Connection, run_id, journal_no: str) -> dict:
    """The journal as flagged by the run's screening (server-side copy, not client input)."""
    row = conn.execute(
        "SELECT data FROM audit_findings WHERE run_id = %s AND test_code = 'je_risk_screening'"
        " AND data->>'kind' = 'journal' AND data->>'journal_no' = %s LIMIT 1",
        (run_id, journal_no),
    ).fetchone()
    if not row:
        raise HTTPException(
            status_code=400,
            detail=f"jurnal {journal_no} tidak ada di hasil penyaringan run terakhir",
        )
    d = row["data"]
    return {
        "run_id": str(run_id),
        "value": d["debit_total"],
        **{k: d.get(k) for k in SNAPSHOT_KEYS},
    }


def tb_balances(conn: psycopg.Connection, upload_id) -> list[dict]:
    """Opening and closing balance per account of an ingested TB (Dr +, Cr -)."""
    roles = conn.execute(
        "SELECT t.roles_json AS roles FROM uploads u JOIN templates t ON t.id = u.template_id"
        " WHERE u.id = %s",
        (upload_id,),
    ).fetchone()["roles"]
    return conn.execute(
        "SELECT data->>%(account)s AS account, max(data->>%(name)s) AS name,"
        " coalesce(sum((data->>%(opening)s)::numeric), 0)::float AS opening,"
        " coalesce(sum((data->>%(closing)s)::numeric), 0)::float AS closing"
        " FROM raw_rows WHERE upload_id = %(upload)s AND data->>%(account)s IS NOT NULL"
        " GROUP BY 1 ORDER BY 1",
        {"account": roles["account"], "name": roles["account_name"],
         "opening": roles["opening"], "closing": roles["closing"], "upload": upload_id},
    ).fetchall()  # fmt: skip


def target_exists(cur: dict[str, list[dict]], target: str) -> bool:
    """A3: does the "kind:ref" target exist as a current working-paper item (or FS line)?"""
    kind, ref = parse_target(target)
    if kind == "fs_line":
        return ref in FS_LINES
    return any(e["ref"] == ref for e in cur[kind])


def build_workpaper(conn: psycopg.Connection, tenant_id, engagement_id) -> dict:
    entries = load_entries(conn, engagement_id)
    cur = workpaper.current(entries)
    run_id = latest_gl_run_id(conn, tenant_id, engagement_id)
    h = workpaper.state_hash(cur, run_id)
    for e in cur["je_test"] + cur["topside"]:
        e["result"] = workpaper.attribute_result(e["data"]["attributes"])
    for e in cur["signoff"]:
        e["stale"] = e["data"].get("state_hash") != h
    for e in cur["review_note"]:  # the thread: every version, oldest first
        e["thread"] = [
            dict(v) for v in entries if v["kind"] == "review_note" and v["ref"] == e["ref"]
        ]
    return {
        "entries": cur,
        "legend": legend(workpaper.latest(entries, "tickmark_legend"), cur["tickmark"]),
        "backlinks": backlinks(cur["xref"]),
        "summary": workpaper.summary(cur),
        "je1_aspects": JE1_ASPECTS,
        "state_hash": h,
        "latest_run_id": run_id,
    }


def tickmarks_for_export(conn: psycopg.Connection, tenant_id, engagement_id) -> dict:
    """A3 legend, marks and cross-refs in the shape audit_engine.reports.tickmarks expects."""
    wp = build_workpaper(conn, tenant_id, engagement_id)
    return {"legend": wp["legend"], "marks": wp["entries"]["tickmark"],
            "xrefs": wp["entries"]["xref"]}  # fmt: skip


@router.get("/engagements/{engagement_id}/workpaper")
def get_workpaper(engagement_id: uuid.UUID, conn: Conn, tenant: CurrentTenant) -> dict:
    load_engagement(conn, tenant, engagement_id)
    return build_workpaper(conn, tenant.id, engagement_id)


@router.get("/engagements/{engagement_id}/workpaper/history")
def get_history(
    engagement_id: uuid.UUID, kind: str, ref: str, conn: Conn, tenant: CurrentTenant
) -> list[dict]:
    load_engagement(conn, tenant, engagement_id)
    return conn.execute(
        "SELECT id, kind, ref, data, author, created_at FROM wp_entries"
        " WHERE engagement_id = %s AND kind = %s AND ref = %s ORDER BY id DESC",
        (engagement_id, kind, ref),
    ).fetchall()


@router.post("/engagements/{engagement_id}/workpaper", status_code=201)
def add_entry(engagement_id: uuid.UUID, body: EntryIn, conn: Conn, tenant: CurrentTenant) -> dict:
    body.author = tenant.person(body.author)
    load_engagement(conn, tenant, engagement_id)
    ref = body.ref.strip() if body.ref else None
    try:
        data = workpaper.validate_data(body.kind, ref, body.data)
    except ValueError as e:
        raise HTTPException(status_code=400, detail=str(e)) from e

    with conn.transaction():
        # serialise writers per engagement (finding numbers, sign-off hash)
        conn.execute("SELECT 1 FROM engagements WHERE id = %s FOR UPDATE", (engagement_id,))
        entries = load_entries(conn, engagement_id)
        if body.kind == "memo":
            ref = "je0"
        elif body.kind == "finding" and not ref:
            ref = workpaper.next_ref(entries, "finding")
        if body.kind == "review_note":
            if not tenant.user_id:
                raise HTTPException(
                    status_code=403, detail="catatan reviu hanya oleh pengguna login"
                )
            prev = workpaper.current(entries)["review_note"]
            prev = next((e for e in prev if e["ref"] == ref), None) if ref else None
            if ref and not prev:
                raise HTTPException(status_code=404, detail=f"catatan reviu {ref} tidak ada")
            err = workpaper.review_note_error(
                prev, data["status"], tenant.role, str(tenant.user_id)
            )
            if err:
                raise HTTPException(status_code=err[0], detail=err[1])
            if prev:  # a reply stays on the note's target and keeps who opened it
                data["target_ref"] = prev["data"]["target_ref"]
                data["opened_by"] = prev["data"]["opened_by"]
            else:
                ref = workpaper.next_ref(entries, "review_note")
                data["opened_by"] = str(tenant.user_id)
        if body.kind == "adjustment":
            prev = next((e for e in workpaper.current(entries)["adjustment"] if e["ref"] == ref),
                        None) if ref else None  # fmt: skip
            if ref and not prev:
                raise HTTPException(status_code=404, detail=f"penyesuaian {ref} tidak ada")
            if prev and prev["data"]["type"] != data["type"]:
                raise HTTPException(status_code=400, detail="tipe penyesuaian tidak bisa diubah")
            ref = ref or workpaper.next_adjustment_ref(entries, data["type"])
            tb_id = latest_dataset(conn, tenant.id, engagement_id, "trial-balance")
            if not tb_id:
                raise HTTPException(status_code=409, detail="belum ada neraca saldo (TB)")
            if not data["deleted"]:
                known = {a["account"] for a in tb_balances(conn, tb_id)}
                unknown = sorted({ln["account"] for ln in data["lines"]} - known)
                if unknown:
                    raise HTTPException(
                        status_code=400, detail=f"akun tidak ada di TB: {', '.join(unknown)}"
                    )
                finds = {e["ref"] for e in workpaper.current(entries)["finding"]}
                if data["finding_ref"] and data["finding_ref"] not in finds:
                    raise HTTPException(
                        status_code=400, detail=f"temuan {data['finding_ref']} tidak ada"
                    )
            data["tb_upload_id"] = str(tb_id)
        if body.kind in ("tickmark_legend", "tickmark", "xref"):
            ref = _check_tickmark(entries, body.kind, ref, data)
        if body.kind == "je_test":
            run_id = latest_gl_run_id(conn, tenant.id, engagement_id)
            if not run_id:
                raise HTTPException(status_code=409, detail="belum ada run uji jurnal yang selesai")
            data["snapshot"] = journal_snapshot(conn, run_id, ref)
        if body.kind == "signoff":
            if not tenant.user_id:
                raise HTTPException(status_code=403, detail="paraf hanya oleh pengguna yang login")
            cur = workpaper.current(entries)
            h = workpaper.state_hash(cur, latest_gl_run_id(conn, tenant.id, engagement_id))
            for e in cur["signoff"]:
                e["stale"] = e["data"].get("state_hash") != h
            err = workpaper.signoff_error(
                ref, tenant.role, str(tenant.user_id), cur["signoff"], workpaper.open_notes(cur)
            )
            if err:
                raise HTTPException(status_code=err[0], detail=err[1])
            data = {
                "name": tenant.user_name,
                "date": date.today().isoformat(),
                "level": workpaper.SIGNOFF_SLOTS[ref][0],
                "role": tenant.role,
                "user_id": str(tenant.user_id),
                "state_hash": h,
            }
        row = conn.execute(
            "INSERT INTO wp_entries (tenant_id, engagement_id, kind, ref, data, author)"
            " VALUES (%s,%s,%s,%s,%s,%s) RETURNING id, kind, ref, data, author, created_at",
            (tenant.id, engagement_id, body.kind, ref, Jsonb(data), body.author),
        ).fetchone()
        db.log_action(
            conn,
            action=f"workpaper.{body.kind}",
            actor=tenant.actor,
            tenant_id=tenant.id,
            params={"engagement_id": str(engagement_id), "ref": ref, "author": body.author},
            result={"entry_id": row["id"], "data": data},
        )
    return row


def _check_tickmark(entries: list[dict], kind: str, ref: str | None, data: dict) -> str:
    """A3 server-side checks (targets exist, symbols in the legend, legend symbol not in use);
    returns the ref to store (xrefs are auto-numbered). Raises HTTPException."""
    cur = workpaper.current(entries)
    lg = legend(workpaper.latest(entries, "tickmark_legend"), cur["tickmark"])
    if kind == "tickmark_legend":
        sym = next((r for r in lg if r["symbol"] == ref), None)
        if data["deleted"] and not sym:
            raise HTTPException(status_code=404, detail=f"simbol {ref} tidak ada di legenda")
        if data["deleted"] and sym["used"]:
            raise HTTPException(
                status_code=409, detail=f"simbol {ref} masih dipakai pada {sym['used']} tanda"
            )
        return ref
    if kind == "tickmark":
        if not target_exists(cur, ref):
            raise HTTPException(status_code=400, detail=f"{ref} belum ada di KKP")
        if data["deleted"] and not any(e["ref"] == ref for e in cur["tickmark"]):
            raise HTTPException(status_code=404, detail=f"belum ada tanda pada {ref}")
        unknown = [s for s in data["symbols"] if s not in {r["symbol"] for r in lg}]
        if unknown:
            raise HTTPException(
                status_code=400, detail=f"simbol belum ada di legenda: {', '.join(unknown)}"
            )
        return ref
    # xref
    if ref and not any(e["ref"] == ref for e in cur["xref"]):
        raise HTTPException(status_code=404, detail=f"referensi silang {ref} tidak ada")
    if not data["deleted"]:
        for end in ("from_ref", "to_ref"):
            if not target_exists(cur, data[end]):
                raise HTTPException(status_code=400, detail=f"{data[end]} belum ada di KKP")
        pair = (data["from_ref"], data["to_ref"])
        if any((x["data"]["from_ref"], x["data"]["to_ref"]) == pair and x["ref"] != ref
               for x in cur["xref"]):  # fmt: skip
            raise HTTPException(status_code=409, detail="referensi silang ini sudah ada")
    return ref or workpaper.next_ref(entries, "xref")


@router.get("/engagements/{engagement_id}/adjusted-tb")
def get_adjusted_tb(engagement_id: uuid.UUID, conn: Conn, tenant: CurrentTenant) -> dict:
    """Adjusted TB computed on demand: latest ingested TB + current AJE/RJE (PAJE listed)."""
    load_engagement(conn, tenant, engagement_id)
    tb_id = latest_dataset(conn, tenant.id, engagement_id, "trial-balance")
    adj = workpaper.current(load_entries(conn, engagement_id))["adjustment"]
    tb = tb_balances(conn, tb_id) if tb_id else []
    rows = adjusted_tb(tb, [e["data"] for e in adj])
    sha = (
        tb_id
        and conn.execute("SELECT dataset_sha256 FROM uploads WHERE id = %s", (tb_id,)).fetchone()[
            "dataset_sha256"
        ]
    )
    keys = ("unadjusted", "aje", "rje", "adjusted", "paje")
    return {
        "tb_upload_id": str(tb_id) if tb_id else None,
        "tb_dataset_sha256": sha,
        "rows": rows,
        "totals": {k: round(sum(r[k] for r in rows), 2) for k in keys},
        # entries made against an older TB upload: re-check them against the current one
        "entries_on_other_tb": [
            e["ref"]
            for e in adj
            if e["data"].get("tb_upload_id") != (str(tb_id) if tb_id else None)
        ],
    }


def _lead_sheets(conn: psycopg.Connection, tenant, engagement_id) -> tuple[dict, dict]:
    """(engagement, lead sheets + provenance) from the latest TB, current AJE/RJE/PAJE and the
    confirmed FS lines."""
    eng = load_engagement(conn, tenant, engagement_id)
    tb_id = latest_dataset(conn, tenant.id, engagement_id, "trial-balance")
    if not tb_id:
        raise HTTPException(status_code=409, detail="belum ada TB yang diunggah")
    adj = workpaper.current(load_entries(conn, engagement_id))["adjustment"]
    grouping = eng["fs_grouping"] or {}
    sheets = lead_sheets(
        tb_balances(conn, tb_id),
        [{**e["data"], "ref": e["ref"]} for e in adj],
        grouping.get("fs_map") or {},
    )
    sha = conn.execute("SELECT dataset_sha256 FROM uploads WHERE id = %s", (tb_id,)).fetchone()
    return eng, {
        **sheets,
        "tb_upload_id": str(tb_id),
        "tb_dataset_sha256": sha["dataset_sha256"],
        "fs_line_set": grouping.get("fs_line_set") or FS_LINE_SET,
        "entry_refs": [e["ref"] for e in adj],
        "entries_on_other_tb": [
            e["ref"] for e in adj if e["data"].get("tb_upload_id") != str(tb_id)
        ],
    }


@router.get("/engagements/{engagement_id}/lead-sheets")
def get_lead_sheets(engagement_id: uuid.UUID, conn: Conn, tenant: CurrentTenant) -> dict:
    """Lead sheet per confirmed FS line, computed on demand (docs/API.md)."""
    return _lead_sheets(conn, tenant, engagement_id)[1]


@router.get("/engagements/{engagement_id}/lead-sheets.xlsx")
def get_lead_sheets_xlsx(engagement_id: uuid.UUID, conn: Conn, tenant: CurrentTenant) -> Response:
    """KKP lead sheets; the TB dataset is re-verified first and the export is logged."""
    eng, ls = _lead_sheets(conn, tenant, engagement_id)
    rows = conn.execute(
        "SELECT data FROM raw_rows WHERE upload_id = %s ORDER BY row_index", (ls["tb_upload_id"],)
    ).fetchall()
    if hash_records([r["data"] for r in rows]) != ls["tb_dataset_sha256"]:
        raise HTTPException(status_code=409, detail="integrity check failed: dataset changed")
    xlsx = build_lead_sheets(
        {"client_name": eng["client_name"], "period_start": eng["period_start"],
         "period_end": eng["period_end"]},
        ls,
        {**ls, "generated_at": datetime.now(UTC).isoformat(timespec="seconds")},
        list_evidence(conn, engagement_id, {"fs_line"}),
        tickmarks_for_export(conn, tenant.id, engagement_id),
    )  # fmt: skip
    with conn.transaction():
        db.log_action(
            conn,
            action="report.export",
            actor=tenant.actor,
            tenant_id=tenant.id,
            upload_id=ls["tb_upload_id"],
            params={"format": "lead_sheets.xlsx", "engagement_id": str(engagement_id),
                    "fs_line_set": ls["fs_line_set"], "entry_refs": ls["entry_refs"]},
            result={"bytes": len(xlsx), "sha256": hashlib.sha256(xlsx).hexdigest(),
                    "tb_dataset_sha256": ls["tb_dataset_sha256"]},
        )  # fmt: skip
    return Response(
        xlsx,
        media_type=XLSX_MEDIA,
        headers={
            "Content-Disposition": f'attachment; filename="Lead-Schedule-{engagement_id}.xlsx"'
        },
    )


def _analytical_review(
    conn: psycopg.Connection, tenant, engagement_id, k: float, pct: float
) -> tuple[dict, dict]:
    """(engagement, B4 review + provenance): audited balance (TB + AJE + RJE) per confirmed FS
    line vs prior year, flagged above max(PM x k, |PY| x pct %), plus key ratios."""
    eng = load_engagement(conn, tenant, engagement_id)
    tb_id = latest_dataset(conn, tenant.id, engagement_id, "trial-balance")
    if not tb_id:
        raise HTTPException(status_code=409, detail="belum ada TB yang diunggah")
    if k < 0 or not 0 <= pct <= 1000:
        raise HTTPException(status_code=400, detail="k >= 0 dan 0 <= pct <= 1000")
    tb = tb_balances(conn, tb_id)
    adj = workpaper.current(load_entries(conn, engagement_id))["adjustment"]
    opening = {r["account"]: r["opening"] for r in tb}
    current = [
        {"account": r["account"], "name": r["name"], "current": r["adjusted"],
         "opening": opening.get(r["account"], 0.0)}
        for r in adjusted_tb(tb, [{**e["data"], "ref": e["ref"]} for e in adj])
    ]  # fmt: skip
    py_id = latest_dataset(conn, tenant.id, engagement_id, "trial-balance-py")
    pm = eng["performance_materiality"]
    days = (eng["period_end"] - eng["period_start"]).days + 1
    out = analyse(
        current,
        tb_balances(conn, py_id) if py_id else None,
        (eng["fs_grouping"] or {}).get("fs_map") or {},
        {"pm": float(pm) if pm is not None else None, "k": k, "pct": pct, "days": days},
    )

    def sha(upload_id):
        return conn.execute(
            "SELECT dataset_sha256 FROM uploads WHERE id = %s", (upload_id,)
        ).fetchone()["dataset_sha256"]

    return eng, {
        **out,
        "tb_upload_id": str(tb_id),
        "tb_dataset_sha256": sha(tb_id),
        "py_upload_id": str(py_id) if py_id else None,
        "py_dataset_sha256": sha(py_id) if py_id else None,
        "entry_refs": [e["ref"] for e in adj],
    }


@router.get("/engagements/{engagement_id}/analytical-review")
def get_analytical_review(
    engagement_id: uuid.UUID,
    conn: Conn,
    tenant: CurrentTenant,
    k: float = 1.0,
    pct: float = 10.0,
) -> dict:
    """B4 analytical review, computed on demand (docs/API.md)."""
    return _analytical_review(conn, tenant, engagement_id, k, pct)[1]


@router.get("/engagements/{engagement_id}/analytical-review.xlsx")
def get_analytical_review_xlsx(
    engagement_id: uuid.UUID,
    conn: Conn,
    tenant: CurrentTenant,
    k: float = 1.0,
    pct: float = 10.0,
) -> Response:
    """KKP analytical review; TB and PY datasets are re-verified first and the export logged."""
    eng, ar = _analytical_review(conn, tenant, engagement_id, k, pct)
    for key in ("tb", "py"):
        if not ar[f"{key}_upload_id"]:
            continue
        rows = conn.execute(
            "SELECT data FROM raw_rows WHERE upload_id = %s ORDER BY row_index",
            (ar[f"{key}_upload_id"],),
        ).fetchall()
        if hash_records([r["data"] for r in rows]) != ar[f"{key}_dataset_sha256"]:
            raise HTTPException(status_code=409, detail="integrity check failed: dataset changed")
    xlsx = build_analytical_review(
        {"client_name": eng["client_name"], "period_start": eng["period_start"],
         "period_end": eng["period_end"]},
        ar,
        {**ar, "generated_at": datetime.now(UTC).isoformat(timespec="seconds")},
    )  # fmt: skip
    with conn.transaction():
        db.log_action(
            conn,
            action="report.export",
            actor=tenant.actor,
            tenant_id=tenant.id,
            upload_id=ar["tb_upload_id"],
            params={"format": "analytical_review.xlsx", "engagement_id": str(engagement_id),
                    "params": ar["params"], "entry_refs": ar["entry_refs"],
                    "py_upload_id": ar["py_upload_id"]},
            result={"bytes": len(xlsx), "sha256": hashlib.sha256(xlsx).hexdigest(),
                    "tb_dataset_sha256": ar["tb_dataset_sha256"],
                    "py_dataset_sha256": ar["py_dataset_sha256"],
                    "flagged_count": ar["flagged_count"]},
        )  # fmt: skip
    return Response(
        xlsx,
        media_type=XLSX_MEDIA,
        headers={
            "Content-Disposition": (
                f'attachment; filename="Analytical-Review-{engagement_id}.xlsx"'
            )
        },
    )


def _sad(conn: psycopg.Connection, tenant, engagement_id) -> tuple[dict, dict]:
    """(engagement, B5 summary of audit differences + provenance): current PAJE + uncorrected
    JE-6 misstatements vs OM / PM / clearly trivial (OM x trivial % of the C2 calculation,
    DEFAULT_TRIVIAL_PCT until one is saved)."""
    eng = load_engagement(conn, tenant, engagement_id)
    cur = workpaper.current(load_entries(conn, engagement_id))
    adj, findings = cur["adjustment"], cur["finding"]
    mat = next(iter(cur["materiality"]), None)
    trivial_pct = mat["data"]["trivial_pct"] if mat else DEFAULT_TRIVIAL_PCT
    om, pm = eng["overall_materiality"], eng["performance_materiality"]
    out = summarise(
        [{**e["data"], "ref": e["ref"]} for e in adj],
        [{**e["data"], "ref": e["ref"]} for e in findings],
        (eng["fs_grouping"] or {}).get("fs_map") or {},
        {"om": None if om is None else float(om), "pm": None if pm is None else float(pm),
         "trivial_pct": trivial_pct},
    )  # fmt: skip
    tb_id = latest_dataset(conn, tenant.id, engagement_id, "trial-balance")
    up = tb_id and conn.execute("SELECT dataset_sha256 FROM uploads WHERE id = %s", (tb_id,))
    sha = up.fetchone()["dataset_sha256"] if up else None
    return eng, {
        **out,
        "trivial_pct_source": "materiality" if mat else "default",
        "materiality_entry_id": mat["id"] if mat else None,
        "tb_upload_id": str(tb_id) if tb_id else None,
        "tb_dataset_sha256": sha,
        "entry_refs": [e["ref"] for e in adj],
        "finding_refs": [e["ref"] for e in findings],
    }


@router.get("/engagements/{engagement_id}/sad")
def get_sad(engagement_id: uuid.UUID, conn: Conn, tenant: CurrentTenant) -> dict:
    """B5 summary of audit differences, computed on demand (docs/API.md)."""
    return _sad(conn, tenant, engagement_id)[1]


@router.get("/engagements/{engagement_id}/sad.xlsx")
def get_sad_xlsx(engagement_id: uuid.UUID, conn: Conn, tenant: CurrentTenant) -> Response:
    """KKP SAD; the TB dataset (if any) is re-verified first and the export is logged."""
    eng, sad = _sad(conn, tenant, engagement_id)
    if sad["tb_upload_id"]:
        rows = conn.execute(
            "SELECT data FROM raw_rows WHERE upload_id = %s ORDER BY row_index",
            (sad["tb_upload_id"],),
        ).fetchall()
        if hash_records([r["data"] for r in rows]) != sad["tb_dataset_sha256"]:
            raise HTTPException(status_code=409, detail="integrity check failed: dataset changed")
    xlsx = build_sad(
        {"client_name": eng["client_name"], "period_start": eng["period_start"],
         "period_end": eng["period_end"]},
        sad,
        {**sad, "generated_at": datetime.now(UTC).isoformat(timespec="seconds")},
    )  # fmt: skip
    with conn.transaction():
        db.log_action(
            conn,
            action="report.export",
            actor=tenant.actor,
            tenant_id=tenant.id,
            upload_id=sad["tb_upload_id"],
            params={"format": "sad.xlsx", "engagement_id": str(engagement_id),
                    "params": sad["params"], "entry_refs": sad["entry_refs"],
                    "finding_refs": sad["finding_refs"],
                    "materiality_entry_id": sad["materiality_entry_id"]},
            result={"bytes": len(xlsx), "sha256": hashlib.sha256(xlsx).hexdigest(),
                    "tb_dataset_sha256": sad["tb_dataset_sha256"], "level": sad["level"],
                    "accumulated": sad["totals"]["accumulated"]},
        )  # fmt: skip
    return Response(
        xlsx,
        media_type=XLSX_MEDIA,
        headers={"Content-Disposition": f'attachment; filename="SAD-{engagement_id}.xlsx"'},
    )
