"""Uploads: store original, confirm mapping (-> validate -> ingest), rows, enqueue audit."""

from __future__ import annotations

import uuid
from dataclasses import asdict
from pathlib import Path
from typing import Annotated

import psycopg
from audit_engine.mapping.detector import suggest
from audit_engine.mapping.journal_options import journal_choice, journal_options
from audit_engine.mapping.layout import apply_layout, detect_layout
from audit_engine.mapping.reader import read_grids, read_table, source_signature
from audit_engine.templates.generator import read_marker
from audit_engine.tests._contra import DEFAULTS as CONTRA_DEFAULTS
from audit_engine.tests._contra import check_params as check_contra_params
from audit_engine.tests._fa import check_params as check_fa_params
from audit_engine.tests.ap_unrecorded_liabilities import check_params as check_ap_params
from audit_engine.tests.registry import all_tests, required_datasets, required_roles
from fastapi import APIRouter, File, Form, HTTPException, Query, UploadFile
from psycopg.types.json import Jsonb
from pydantic import BaseModel, Field

from app import db, ingest, queue, storage
from app.auth import Conn, CurrentTenant, Tenant
from app.routes.engagements import MAP_KEYS, load_engagement, screening_params
from app.routes.templates import load_template

router = APIRouter()

SAMPLE_ROWS = 20
PREVIEW_ROWS = 40  # raw file rows shown to pick the header row
EXCLUDED_CAP = 200
PUBLIC_COLS = (
    "id, filename, template_id, source_kind, status, file_sha256, file_size, dataset_sha256,"
    " row_count, error, created_at, updated_at, headers, engagement_id, layout"
)
AUDITABLE = {"ingested", "done", "failed"}


class MappingRule(BaseModel):
    source_column: str | None = None
    target_field: str
    transform: dict


class MappingIn(BaseModel):
    rules: list[MappingRule]
    confirmed_by: str | None = None  # ignored for logged-in users (their name is used)
    # the auditor read the warning that the chosen journal grouping balances clearly worse
    accept_poor_journal: bool = False


class LayoutIn(BaseModel):
    sheet: str
    header_row: int | None = Field(default=None, ge=1)  # None = detect
    skip: list[dict] | None = None  # None = suggest for this header
    fill_down: list[str] = []


class AuditIn(BaseModel):
    test_codes: list[str] | None = None
    params: dict[str, dict] = {}
    # auxiliary datasets by name -> upload id, e.g. {"tb": <trial-balance upload>}
    datasets: dict[str, uuid.UUID] = {}


def load_upload(conn: psycopg.Connection, tenant: Tenant, upload_id: uuid.UUID) -> dict:
    member, args = tenant.engagement_clause("engagement_id", allow_null=True)
    row = conn.execute(
        f"SELECT {PUBLIC_COLS}, tenant_id, file_path, source_signature, mapping_profile_id"
        f" FROM uploads WHERE id = %s AND tenant_id = %s{member}",
        (upload_id, tenant.id, *args),
    ).fetchone()
    if not row:
        raise HTTPException(status_code=404, detail="upload not found")
    return row


def load_profile(conn: psycopg.Connection, profile_id) -> dict:
    p = conn.execute(
        "SELECT id, confirmed_by, created_at FROM mapping_profiles WHERE id = %s", (profile_id,)
    ).fetchone()
    p["rules"] = conn.execute(
        "SELECT source_column, target_field, transform_json AS transform FROM mapping_rules"
        " WHERE profile_id = %s ORDER BY ord",
        (profile_id,),
    ).fetchall()
    return p


def latest_profile(conn: psycopg.Connection, tenant_id, template_id, signature) -> dict | None:
    # only mappings that passed validation: a failed attempt must not prefill the next upload
    row = conn.execute(
        "SELECT id FROM mapping_profiles p WHERE tenant_id = %s AND template_id = %s"
        " AND source_signature = %s AND EXISTS (SELECT 1 FROM uploads u"
        " WHERE u.mapping_profile_id = p.id AND u.dataset_sha256 IS NOT NULL)"
        " ORDER BY created_at DESC, id LIMIT 1",
        (tenant_id, template_id, signature),
    ).fetchone()
    return load_profile(conn, row["id"]) if row else None


def latest_validation(conn: psycopg.Connection, upload_id, cap: int | None = None) -> dict | None:
    log = conn.execute(
        "SELECT result FROM audit_log WHERE upload_id = %s AND action = 'validation.run'"
        " AND result ? 'attempt' ORDER BY id DESC LIMIT 1",  # failed attempts carry no counts
        (upload_id,),
    ).fetchone()
    if not log:
        return None
    log["result"].pop("excluded", None)  # audit-trail detail, not part of the summary
    attempt = log["result"]["attempt"]
    sql = (
        "SELECT row_index, field, severity, message FROM validation_results"
        " WHERE upload_id = %s AND attempt = %s ORDER BY id"
    )
    if cap is not None:
        sql += f" LIMIT {int(cap)}"
    issues = conn.execute(sql, (upload_id, attempt)).fetchall()
    return {**log["result"], "issues": issues}


def read_frame(upload: dict, grids: dict) -> tuple:
    """(df, excluded rows, sheet) of the stored file read with the upload's layout."""
    layout = upload["layout"]
    if layout is None:
        return read_table(Path(upload["file_path"])), [], next(iter(grids), "")
    read = apply_layout(grids[layout["sheet"]], layout)
    return read.df, read.excluded, layout["sheet"]


def build_upload(
    conn: psycopg.Connection, upload: dict, template: dict, grids: dict | None = None
) -> dict:
    """Full `Upload` response (docs/API.md GET /uploads/{id}). grids: read_grids() if at hand."""
    if grids is None:
        grids, _ = read_grids(upload["file_path"])
    df, excluded, sheet = read_frame(upload, grids)
    suggestions = suggest(upload["headers"], df.to_dicts(), template["fields"])
    out = {k: upload[k] for k in PUBLIC_COLS.replace(" ", "").split(",")}
    out["sample_rows"] = df.head(SAMPLE_ROWS).to_dicts()
    out["suggestions"] = [asdict(s) for s in suggestions]
    out["file_preview"] = {
        "sheets": list(grids),
        "rows": grids.get(sheet, [])[:PREVIEW_ROWS],
        "kept_rows": df.height,
        "excluded": {
            "count": len(excluded),
            "by_reason": ingest.excluded_summary(excluded)["by_reason"],
            "rows": excluded[:EXCLUDED_CAP],
        },
    }
    editable = upload["status"] in ("uploaded", "mapping")
    out["journal_options"] = journal_options(df, suggestions) if editable else []
    out["profile"] = latest_profile(
        conn, upload["tenant_id"], upload["template_id"], upload["source_signature"]
    )
    out["mapping"] = (
        load_profile(conn, upload["mapping_profile_id"]) if upload["mapping_profile_id"] else None
    )
    out["validation"] = latest_validation(conn, upload["id"], ingest.ISSUES_CAP)
    return out


@router.post("/uploads", status_code=201)
def create_upload(
    conn: Conn,
    tenant: CurrentTenant,
    file: Annotated[UploadFile, File()],
    template_id: Annotated[uuid.UUID, Form()],
    engagement_id: Annotated[uuid.UUID | None, Form()] = None,
) -> dict:
    tpl = load_template(conn, tenant.id, template_id)
    if engagement_id:
        load_engagement(conn, tenant, engagement_id)  # 404 unless it is this tenant's
    upload_id = uuid.uuid4()
    try:
        ext = storage.file_ext(file.filename)
        path, file_sha256, size = storage.store_upload(file.file, upload_id, ext)
    except storage.StorageError as e:
        raise HTTPException(status_code=400, detail=str(e)) from e
    try:
        try:
            grids, delimiter = read_grids(path)
            layout = detect_layout(grids, delimiter, tpl["fields"], pdf=ext == ".pdf")
            read = apply_layout(grids[layout["sheet"]], layout)
        except ValueError as e:
            raise HTTPException(status_code=400, detail=f"unreadable file: {e}") from e
        headers = list(read.df.columns)
        marker = read_marker(path)
        source_kind = "template" if marker and marker[0] == tpl["code"] else "raw"
        with conn.transaction():
            conn.execute(
                "INSERT INTO uploads (id, tenant_id, template_id, filename, source_kind, status,"
                " file_sha256, file_path, file_size, headers, source_signature, engagement_id,"
                " layout) VALUES (%s,%s,%s,%s,%s,'uploaded',%s,%s,%s,%s,%s,%s,%s)",
                (
                    upload_id,
                    tenant.id,
                    tpl["id"],
                    file.filename,
                    source_kind,
                    file_sha256,
                    str(path),
                    size,
                    Jsonb(headers),
                    source_signature(headers),
                    engagement_id,
                    Jsonb(layout),
                ),
            )
            db.log_action(
                conn,
                action="upload.create",
                actor=tenant.actor,
                tenant_id=tenant.id,
                upload_id=upload_id,
                params={
                    "filename": file.filename,
                    "size": size,
                    "template_id": str(tpl["id"]),
                    "engagement_id": str(engagement_id) if engagement_id else None,
                },
                result={
                    "file_sha256": file_sha256,
                    "source_kind": source_kind,
                    "row_count_raw": read.df.height,
                    "headers": headers,
                    "layout": layout,
                },
            )
    except BaseException:
        storage.discard(path)
        raise
    return build_upload(conn, load_upload(conn, tenant, upload_id), tpl, grids)


@router.get("/uploads")
def list_uploads(
    conn: Conn, tenant: CurrentTenant, engagement_id: uuid.UUID | None = None
) -> list[dict]:
    sql = (
        "SELECT id, filename, template_id, source_kind, status, file_sha256, dataset_sha256,"
        " row_count, created_at, engagement_id FROM uploads WHERE tenant_id = %s"
    )
    member, member_args = tenant.engagement_clause("engagement_id", allow_null=True)
    sql += member
    args: list = [tenant.id, *member_args]
    if engagement_id:
        sql += " AND engagement_id = %s"
        args.append(engagement_id)
    return conn.execute(sql + " ORDER BY created_at DESC, id", args).fetchall()


@router.get("/uploads/{upload_id}")
def get_upload(upload_id: uuid.UUID, conn: Conn, tenant: CurrentTenant) -> dict:
    up = load_upload(conn, tenant, upload_id)
    return build_upload(conn, up, load_template(conn, tenant.id, up["template_id"]))


@router.post("/uploads/{upload_id}/layout")
def set_layout(upload_id: uuid.UUID, body: LayoutIn, conn: Conn, tenant: CurrentTenant) -> dict:
    """Correct the suggested layout before the mapping is confirmed. Resets the mapping."""
    up = load_upload(conn, tenant, upload_id)
    tpl = load_template(conn, tenant.id, up["template_id"])
    path = Path(up["file_path"])
    try:
        grids, delimiter = read_grids(path)
        pdf = path.suffix.lower() == ".pdf"
        layout = detect_layout(grids, delimiter, tpl["fields"], body.sheet, body.header_row, pdf)
        if body.skip is not None:
            layout["skip"] = body.skip
        layout["fill_down"] = body.fill_down
        headers = list(apply_layout(grids[layout["sheet"]], layout).df.columns)
    except ValueError as e:
        raise HTTPException(status_code=400, detail=str(e)) from e
    with conn.transaction():
        locked = conn.execute(
            "SELECT status, layout FROM uploads WHERE id = %s FOR UPDATE", (upload_id,)
        ).fetchone()
        if locked["status"] not in ("uploaded", "mapping"):
            raise HTTPException(status_code=409, detail=f"upload status is {locked['status']}")
        conn.execute(
            "UPDATE uploads SET layout = %s, headers = %s, source_signature = %s,"
            " mapping_profile_id = NULL, status = 'uploaded', error = NULL, updated_at = now()"
            " WHERE id = %s",
            (Jsonb(layout), Jsonb(headers), source_signature(headers), upload_id),
        )
        db.log_action(
            conn,
            action="layout.update",
            actor=tenant.actor,
            tenant_id=up["tenant_id"],
            upload_id=upload_id,
            params={"before": locked["layout"], "after": layout},
            result={"headers": headers},
        )
    return build_upload(conn, load_upload(conn, tenant, upload_id), tpl, grids)


@router.post("/uploads/{upload_id}/mapping")
def confirm_mapping(
    upload_id: uuid.UUID, body: MappingIn, conn: Conn, tenant: CurrentTenant
) -> dict:
    body.confirmed_by = tenant.person(body.confirmed_by)
    up = load_upload(conn, tenant, upload_id)
    if up["status"] not in ("uploaded", "mapping"):
        raise HTTPException(status_code=409, detail=f"upload status is {up['status']}")
    tpl = load_template(conn, tenant.id, up["template_id"])
    rules = [r.model_dump() for r in body.rules]
    journal = None
    try:
        ingest.check_rules(rules, up["headers"], [f["key"] for f in tpl["fields"]])
        if any(r["transform"].get("kind") == "journal_key" for r in rules):
            df = read_frame(up, read_grids(up["file_path"])[0])[0]
            options = journal_options(df, suggest(up["headers"], df.to_dicts(), tpl["fields"]))
            journal = journal_choice(rules, options)
            journal["accepted_poor"] = journal["poor"] and body.accept_poor_journal
            if journal["poor"] and not body.accept_poor_journal:
                raise ingest.BadRule(
                    f"journal_no: method {journal['method']!r} leaves {journal['unbalanced']}"
                    f" journals unbalanced against {journal['suggested_unbalanced']} for the"
                    " suggested option; set accept_poor_journal to keep it"
                )
    except ingest.BadRule as e:
        with conn.transaction():
            db.log_action(
                conn,
                action="mapping.confirm",
                actor=tenant.actor,
                tenant_id=up["tenant_id"],
                upload_id=up["id"],
                params={"rules": rules, "confirmed_by": body.confirmed_by, "journal": journal},
                result={"status": "rejected", "error": str(e)},
            )
        raise HTTPException(status_code=400, detail=str(e)) from e
    try:
        return ingest.run_mapping(
            conn,
            upload=up,
            template=tpl,
            rules=rules,
            confirmed_by=body.confirmed_by,
            actor=tenant.actor,
            journal=journal,
        )
    except ingest.BadRule as e:
        raise HTTPException(status_code=400, detail=str(e)) from e
    except ingest.StatusConflict as e:
        raise HTTPException(status_code=409, detail=f"upload status is {e}") from e
    except RuntimeError as e:  # integrity failures; already logged by run_mapping
        raise HTTPException(status_code=500, detail=str(e)) from e


@router.get("/uploads/{upload_id}/validation")
def get_validation(upload_id: uuid.UUID, conn: Conn, tenant: CurrentTenant) -> dict:
    load_upload(conn, tenant, upload_id)
    v = latest_validation(conn, upload_id)
    if v is None:
        raise HTTPException(status_code=404, detail="upload has not been validated")
    return v


@router.get("/uploads/{upload_id}/rows")
def get_rows(
    upload_id: uuid.UUID,
    conn: Conn,
    tenant: CurrentTenant,
    offset: Annotated[int, Query(ge=0)] = 0,
    limit: Annotated[int, Query(ge=1, le=1000)] = 100,
    row_index: str | None = None,
) -> dict:
    load_upload(conn, tenant, upload_id)
    total = conn.execute(
        "SELECT count(*)::int AS n FROM raw_rows WHERE upload_id = %s", (upload_id,)
    ).fetchone()["n"]
    if row_index:
        try:
            idx = [int(x) for x in row_index.split(",") if x.strip()]
        except ValueError as e:
            raise HTTPException(status_code=400, detail="row_index must be integers") from e
        rows = conn.execute(
            "SELECT row_index, data FROM raw_rows WHERE upload_id = %s AND row_index = ANY(%s)"
            " ORDER BY row_index",
            (upload_id, idx),
        ).fetchall()
    else:
        rows = conn.execute(
            "SELECT row_index, data FROM raw_rows WHERE upload_id = %s ORDER BY row_index"
            " OFFSET %s LIMIT %s",
            (upload_id, offset, limit),
        ).fetchall()
    return {"total": total, "rows": rows}


def latest_dataset(conn: psycopg.Connection, tenant_id, engagement_id, template_code: str):
    """Most recent ingested upload of a template in an engagement (id or None)."""
    row = conn.execute(
        "SELECT u.id FROM uploads u JOIN templates t ON t.id = u.template_id"
        " WHERE u.tenant_id = %s AND u.engagement_id = %s AND t.code = %s"
        " AND u.dataset_sha256 IS NOT NULL ORDER BY u.created_at DESC, u.id LIMIT 1",
        (tenant_id, engagement_id, template_code),
    ).fetchone()
    return row["id"] if row else None


def dataset_spec(conn: psycopg.Connection, tenant: Tenant, upload_id) -> dict:
    """Pin an auxiliary dataset by its verified hash + the roles of its template."""
    aux = load_upload(conn, tenant, upload_id)
    tenant_id = tenant.id
    if not aux["dataset_sha256"]:
        raise HTTPException(status_code=409, detail=f"dataset {upload_id} is not ingested")
    tpl = load_template(conn, tenant_id, aux["template_id"])
    return {
        "upload_id": str(aux["id"]),
        "dataset_sha256": aux["dataset_sha256"],
        "template_code": tpl["code"],
        "roles": tpl["roles"],
    }


@router.post("/uploads/{upload_id}/audit", status_code=202)
def enqueue_audit(
    upload_id: uuid.UUID, conn: Conn, tenant: CurrentTenant, body: AuditIn | None = None
) -> dict:
    body = body or AuditIn()
    up = load_upload(conn, tenant, upload_id)
    if up["status"] not in AUDITABLE or not up["dataset_sha256"]:
        raise HTTPException(status_code=409, detail=f"upload status is {up['status']}")
    tpl = load_template(conn, tenant.id, up["template_id"])
    eng = load_engagement(conn, tenant, up["engagement_id"]) if up["engagement_id"] else None
    aux_ids = dict(body.datasets)
    if eng and tpl["code"] == "general-ledger" and "tb" not in aux_ids:
        tb = latest_dataset(conn, tenant.id, eng["id"], "trial-balance")
        if tb:
            aux_ids["tb"] = tb
    if eng and tpl["code"] == "ar-open-items" and "receipts" not in aux_ids:
        receipts = latest_dataset(conn, tenant.id, eng["id"], "cash-receipts")
        if receipts:
            aux_ids["receipts"] = receipts
    if eng and tpl["code"] == "ap-open-items" and "payments" not in aux_ids:
        payments = latest_dataset(conn, tenant.id, eng["id"], "cash-disbursements")
        if payments:
            aux_ids["payments"] = payments
    codes = body.test_codes if body.test_codes is not None else list(tpl["default_tests"])
    if body.test_codes is None and "tb" in aux_ids and tpl["code"] == "general-ledger":
        codes.append("tb_rollforward")
    if body.test_codes is None and "receipts" in aux_ids and tpl["code"] == "ar-open-items":
        codes.append("ar_subsequent_receipts")
    if body.test_codes is None and "payments" in aux_ids and tpl["code"] == "ap-open-items":
        codes.append("ap_unrecorded_liabilities")
    if body.test_codes is None and eng and tpl["code"] == "general-ledger":
        codes.append("contra_accounts")
    if not codes:
        raise HTTPException(status_code=400, detail="no test codes")
    known = set(all_tests())
    for code in codes:
        if code not in known:
            raise HTTPException(status_code=400, detail=f"unknown test code: {code}")
        missing = [r for r in required_roles(code) if r not in tpl["roles"]]
        if missing:
            raise HTTPException(
                status_code=400, detail=f"test {code} needs roles missing in template: {missing}"
            )
        absent = [n for n in required_datasets(code) if n not in aux_ids]
        if absent:
            raise HTTPException(status_code=400, detail=f"test {code} needs datasets: {absent}")
    needed = {n for c in codes for n in required_datasets(c)}
    datasets = {n: dataset_spec(conn, tenant, aux_ids[n]) for n in sorted(needed)}
    for code in ("je_risk_screening", "contra_accounts"):
        if set(MAP_KEYS) & set(body.params.get(code, {})):
            raise HTTPException(
                status_code=400,
                detail=f"{code}: {', '.join(MAP_KEYS)} come from the engagement's confirmed account map",
            )
    params = dict(body.params)
    if eng and tpl["code"] in ("ar-open-items", "ap-open-items"):  # from the balance-sheet date
        for code in ("aging", "ar_subsequent_receipts", "ap_unrecorded_liabilities"):
            if code in codes:
                params[code] = {"as_of": eng["balance_date"].isoformat(), **params.get(code, {})}
    if eng and tpl["code"] == "fixed-asset-register":  # the engagement's period
        period = {
            "period_start": eng["period_start"].isoformat(),
            "as_of": eng["balance_date"].isoformat(),
        }
        for code in ("fa_depreciation_recalc", "fa_additions_disposals"):
            if code in codes:
                params[code] = {**period, **params.get(code, {})}
    if eng and "je_risk_screening" in codes:
        params["je_risk_screening"] = {
            **screening_params(eng),
            **body.params.get("je_risk_screening", {}),
        }
    if eng and "contra_accounts" in codes:  # same settings as K11 of the same run
        resolved = params.get("je_risk_screening") or screening_params(eng)
        params["contra_accounts"] = {
            **{k: resolved[k] for k in CONTRA_DEFAULTS if k in resolved},
            **body.params.get("contra_accounts", {}),
        }
    try:
        for code in ("je_risk_screening", "contra_accounts"):
            check_contra_params(params.get(code, {}))
        for code in ("fa_depreciation_recalc", "fa_additions_disposals"):
            check_fa_params(params.get(code, {}))
        check_ap_params(params.get("ap_unrecorded_liabilities", {}))
    except ValueError as e:
        raise HTTPException(status_code=400, detail=str(e)) from e
    run_id = uuid.uuid4()
    with conn.transaction():
        locked = conn.execute(
            "SELECT status FROM uploads WHERE id = %s FOR UPDATE", (upload_id,)
        ).fetchone()
        if locked["status"] not in AUDITABLE:
            raise HTTPException(status_code=409, detail=f"upload status is {locked['status']}")
        conn.execute(
            "INSERT INTO audit_runs (id, tenant_id, upload_id, test_codes, params, roles,"
            " datasets, status) VALUES (%s,%s,%s,%s,%s,%s,%s,'queued')",
            (
                run_id,
                tenant.id,
                upload_id,
                Jsonb(codes),
                Jsonb(params),
                Jsonb(tpl["roles"]),
                Jsonb(datasets),
            ),
        )
        conn.execute(
            "UPDATE uploads SET status = 'processing', error = NULL, updated_at = now()"
            " WHERE id = %s",
            (upload_id,),
        )
        db.log_action(
            conn,
            action="audit.enqueue",
            actor=tenant.actor,
            tenant_id=tenant.id,
            upload_id=upload_id,
            run_id=run_id,
            params={
                "test_codes": codes,
                "params": params,
                "roles": tpl["roles"],
                "datasets": datasets,
            },
            result={"run_id": str(run_id), "status": "queued"},
        )
    # Enqueue only after commit so the worker always finds the run row.
    try:
        queue.enqueue_audit(str(run_id))
    except Exception as e:
        error = f"enqueue failed: {e}"
        with conn.transaction():
            conn.execute(
                "UPDATE audit_runs SET status = 'failed', error = %s, finished_at = now()"
                " WHERE id = %s",
                (error, run_id),
            )
            conn.execute(
                "UPDATE uploads SET status = 'failed', error = %s, updated_at = now()"
                " WHERE id = %s",
                (error, upload_id),
            )
            db.log_action(
                conn,
                action="audit.run",
                actor=tenant.actor,
                tenant_id=tenant.id,
                upload_id=upload_id,
                run_id=run_id,
                result={"status": "failed", "error": error},
            )
        raise HTTPException(status_code=503, detail="audit queue unavailable") from e
    return {"run_id": run_id, "status": "queued"}
