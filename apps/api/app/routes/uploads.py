"""Uploads: store original, confirm mapping (-> validate -> ingest), rows, enqueue audit."""

from __future__ import annotations

import uuid
from dataclasses import asdict
from pathlib import Path
from typing import Annotated

import polars as pl
import psycopg
from audit_engine.mapping.detector import suggest
from audit_engine.mapping.reader import read_table, source_signature
from audit_engine.templates.generator import read_marker
from audit_engine.tests.registry import all_tests, required_datasets, required_roles
from fastapi import APIRouter, File, Form, HTTPException, Query, UploadFile
from psycopg.types.json import Jsonb
from pydantic import BaseModel, Field

from app import db, ingest, queue, storage
from app.auth import Conn, CurrentTenant
from app.routes.engagements import load_engagement, screening_params
from app.routes.templates import load_template

router = APIRouter()

SAMPLE_ROWS = 20
PUBLIC_COLS = (
    "id, filename, template_id, source_kind, status, file_sha256, file_size, dataset_sha256,"
    " row_count, error, created_at, updated_at, headers, engagement_id"
)
AUDITABLE = {"ingested", "done", "failed"}


class MappingRule(BaseModel):
    source_column: str | None = None
    target_field: str
    transform: dict


class MappingIn(BaseModel):
    rules: list[MappingRule]
    confirmed_by: str = Field(min_length=1)


class AuditIn(BaseModel):
    test_codes: list[str] | None = None
    params: dict[str, dict] = {}
    # auxiliary datasets by name -> upload id, e.g. {"tb": <trial-balance upload>}
    datasets: dict[str, uuid.UUID] = {}


def load_upload(conn: psycopg.Connection, tenant_id: uuid.UUID, upload_id: uuid.UUID) -> dict:
    row = conn.execute(
        f"SELECT {PUBLIC_COLS}, tenant_id, file_path, source_signature, mapping_profile_id"
        " FROM uploads WHERE id = %s AND tenant_id = %s",
        (upload_id, tenant_id),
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
    row = conn.execute(
        "SELECT id FROM mapping_profiles WHERE tenant_id = %s AND template_id = %s"
        " AND source_signature = %s ORDER BY created_at DESC, id LIMIT 1",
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
    attempt = log["result"]["attempt"]
    sql = (
        "SELECT row_index, field, severity, message FROM validation_results"
        " WHERE upload_id = %s AND attempt = %s ORDER BY id"
    )
    if cap is not None:
        sql += f" LIMIT {int(cap)}"
    issues = conn.execute(sql, (upload_id, attempt)).fetchall()
    return {**log["result"], "issues": issues}


def build_upload(
    conn: psycopg.Connection, upload: dict, template: dict, df: pl.DataFrame | None = None
) -> dict:
    """Full `Upload` response (docs/API.md GET /uploads/{id})."""
    if df is None:
        df = read_table(Path(upload["file_path"]))
    sample = df.head(SAMPLE_ROWS).to_dicts()
    out = {k: upload[k] for k in PUBLIC_COLS.replace(" ", "").split(",")}
    out["sample_rows"] = sample
    out["suggestions"] = [asdict(s) for s in suggest(upload["headers"], sample, template["fields"])]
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
        load_engagement(conn, tenant.id, engagement_id)  # 404 unless it is this tenant's
    upload_id = uuid.uuid4()
    try:
        ext = storage.file_ext(file.filename)
        path, file_sha256, size = storage.store_upload(file.file, upload_id, ext)
    except storage.StorageError as e:
        raise HTTPException(status_code=400, detail=str(e)) from e
    try:
        try:
            df = read_table(path)
        except ValueError as e:
            raise HTTPException(status_code=400, detail=f"unreadable file: {e}") from e
        headers = list(df.columns)
        marker = read_marker(path)
        source_kind = "template" if marker and marker[0] == tpl["code"] else "raw"
        with conn.transaction():
            conn.execute(
                "INSERT INTO uploads (id, tenant_id, template_id, filename, source_kind, status,"
                " file_sha256, file_path, file_size, headers, source_signature, engagement_id)"
                " VALUES (%s,%s,%s,%s,%s,'uploaded',%s,%s,%s,%s,%s,%s)",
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
                    "row_count_raw": df.height,
                    "headers": headers,
                },
            )
    except BaseException:
        storage.discard(path)
        raise
    return build_upload(conn, load_upload(conn, tenant.id, upload_id), tpl, df)


@router.get("/uploads")
def list_uploads(
    conn: Conn, tenant: CurrentTenant, engagement_id: uuid.UUID | None = None
) -> list[dict]:
    sql = (
        "SELECT id, filename, template_id, source_kind, status, file_sha256, dataset_sha256,"
        " row_count, created_at, engagement_id FROM uploads WHERE tenant_id = %s"
    )
    args: list = [tenant.id]
    if engagement_id:
        sql += " AND engagement_id = %s"
        args.append(engagement_id)
    return conn.execute(sql + " ORDER BY created_at DESC, id", args).fetchall()


@router.get("/uploads/{upload_id}")
def get_upload(upload_id: uuid.UUID, conn: Conn, tenant: CurrentTenant) -> dict:
    up = load_upload(conn, tenant.id, upload_id)
    return build_upload(conn, up, load_template(conn, tenant.id, up["template_id"]))


@router.post("/uploads/{upload_id}/mapping")
def confirm_mapping(
    upload_id: uuid.UUID, body: MappingIn, conn: Conn, tenant: CurrentTenant
) -> dict:
    up = load_upload(conn, tenant.id, upload_id)
    if up["status"] not in ("uploaded", "mapping"):
        raise HTTPException(status_code=409, detail=f"upload status is {up['status']}")
    tpl = load_template(conn, tenant.id, up["template_id"])
    rules = [r.model_dump() for r in body.rules]
    try:
        ingest.check_rules(rules, up["headers"], [f["key"] for f in tpl["fields"]])
    except ingest.BadRule as e:
        with conn.transaction():
            db.log_action(
                conn,
                action="mapping.confirm",
                actor=tenant.actor,
                tenant_id=up["tenant_id"],
                upload_id=up["id"],
                params={"rules": rules, "confirmed_by": body.confirmed_by},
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
        )
    except ingest.BadRule as e:
        raise HTTPException(status_code=400, detail=str(e)) from e
    except ingest.StatusConflict as e:
        raise HTTPException(status_code=409, detail=f"upload status is {e}") from e
    except RuntimeError as e:  # integrity failures; already logged by run_mapping
        raise HTTPException(status_code=500, detail=str(e)) from e


@router.get("/uploads/{upload_id}/validation")
def get_validation(upload_id: uuid.UUID, conn: Conn, tenant: CurrentTenant) -> dict:
    load_upload(conn, tenant.id, upload_id)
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
    load_upload(conn, tenant.id, upload_id)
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


def dataset_spec(conn: psycopg.Connection, tenant_id, upload_id) -> dict:
    """Pin an auxiliary dataset by its verified hash + the roles of its template."""
    aux = load_upload(conn, tenant_id, upload_id)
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
    up = load_upload(conn, tenant.id, upload_id)
    if up["status"] not in AUDITABLE or not up["dataset_sha256"]:
        raise HTTPException(status_code=409, detail=f"upload status is {up['status']}")
    tpl = load_template(conn, tenant.id, up["template_id"])
    eng = load_engagement(conn, tenant.id, up["engagement_id"]) if up["engagement_id"] else None
    aux_ids = dict(body.datasets)
    if eng and tpl["code"] == "general-ledger" and "tb" not in aux_ids:
        tb = latest_dataset(conn, tenant.id, eng["id"], "trial-balance")
        if tb:
            aux_ids["tb"] = tb
    codes = body.test_codes if body.test_codes is not None else list(tpl["default_tests"])
    if body.test_codes is None and "tb" in aux_ids and tpl["code"] == "general-ledger":
        codes.append("tb_rollforward")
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
    datasets = {n: dataset_spec(conn, tenant.id, aux_ids[n]) for n in sorted(needed)}
    params = dict(body.params)
    if eng and "je_risk_screening" in codes:
        params["je_risk_screening"] = {
            **screening_params(eng),
            **body.params.get("je_risk_screening", {}),
        }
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
