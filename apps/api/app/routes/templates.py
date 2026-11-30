"""Templates + test catalogue (docs/API.md)."""

from __future__ import annotations

import tempfile
import uuid
from pathlib import Path

import polars as pl
import psycopg
from audit_engine.templates.generator import generate_xlsx
from audit_engine.tests.registry import all_tests, required_roles
from audit_engine.validation.validator import FieldDef, validate
from fastapi import APIRouter, HTTPException, Response
from pydantic import BaseModel, Field

from app import db
from app.auth import Conn, CurrentTenant

router = APIRouter()

DATA_TYPES = {"date", "number", "currency", "text", "bool"}
XLSX_MEDIA = "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet"


class FieldIn(BaseModel):
    key: str = Field(min_length=1)
    label: str = ""
    data_type: str
    required: bool = False
    unique: bool = False
    rules: dict = {}
    guidance: str = ""
    example: str = ""


class TemplateIn(BaseModel):
    code: str = Field(min_length=1)
    version: int = Field(default=1, ge=1)
    name: str = Field(min_length=1)
    description: str = ""
    roles: dict[str, str] = {}
    default_tests: list[str] = []
    cross_rules: list[dict] = []
    fields: list[FieldIn] = Field(min_length=1)


def check_template(tpl: TemplateIn) -> None:
    """Contract checks for POST /templates -> ValueError (400)."""
    keys = [f.key for f in tpl.fields]
    if len(set(keys)) != len(keys):
        raise ValueError("field keys must be unique")
    for f in tpl.fields:
        if f.data_type not in DATA_TYPES:
            raise ValueError(f"invalid data_type for {f.key!r}: {f.data_type!r}")
    for role, key in tpl.roles.items():
        if key not in keys:
            raise ValueError(f"role {role!r} points to unknown field {key!r}")
    # Reuse the validator's definition checks (unknown rule keys / cross-rule kinds raise).
    validate(
        pl.DataFrame(),
        [FieldDef(f.key, f.data_type, f.required, f.unique, f.rules) for f in tpl.fields],
        tpl.cross_rules,
    )
    known = set(all_tests())
    for code in tpl.default_tests:
        if code not in known:
            raise ValueError(f"unknown test code: {code!r}")


def load_template(conn: psycopg.Connection, tenant_id: uuid.UUID, template_id) -> dict:
    """Template visible to the tenant (global or own) with fields, else 404."""
    row = conn.execute(
        "SELECT id, code, version, name, description, roles_json AS roles, default_tests,"
        " cross_rules FROM templates WHERE id = %s AND (tenant_id IS NULL OR tenant_id = %s)",
        (template_id, tenant_id),
    ).fetchone()
    if not row:
        raise HTTPException(status_code=404, detail="template not found")
    row["fields"] = conn.execute(
        'SELECT key, label, data_type, required, is_unique AS "unique", rules_json AS rules,'
        " guidance, example FROM template_fields WHERE template_id = %s ORDER BY ord",
        (template_id,),
    ).fetchall()
    return row


@router.get("/tests")
def list_tests(tenant: CurrentTenant) -> list[dict]:
    return [{"code": c, "required_roles": required_roles(c)} for c in all_tests()]


@router.get("/templates")
def list_templates(conn: Conn, tenant: CurrentTenant) -> list[dict]:
    return conn.execute(
        "SELECT t.id, t.code, t.version, t.name, t.description,"
        " (SELECT count(*) FROM template_fields f WHERE f.template_id = t.id)::int"
        " AS field_count"
        " FROM templates t WHERE t.tenant_id IS NULL OR t.tenant_id = %s"
        " ORDER BY t.code, t.version",
        (tenant.id,),
    ).fetchall()


@router.get("/templates/{template_id}")
def get_template(template_id: uuid.UUID, conn: Conn, tenant: CurrentTenant) -> dict:
    return load_template(conn, tenant.id, template_id)


@router.post("/templates", status_code=201)
def create_template(body: TemplateIn, conn: Conn, tenant: CurrentTenant) -> dict:
    try:
        check_template(body)
    except ValueError as e:
        raise HTTPException(status_code=400, detail=str(e)) from e
    tpl = body.model_dump()
    try:
        with conn.transaction():
            template_id = db.insert_template(conn, tenant.id, tpl)
            db.log_action(
                conn,
                action="template.create",
                actor=tenant.actor,
                tenant_id=tenant.id,
                params={"code": body.code, "version": body.version},
                result={"template_id": str(template_id)},
            )
    except psycopg.errors.UniqueViolation as e:
        raise HTTPException(status_code=409, detail="template code/version already exists") from e
    return load_template(conn, tenant.id, template_id)


@router.get("/templates/{template_id}/excel")
def template_excel(template_id: uuid.UUID, conn: Conn, tenant: CurrentTenant) -> Response:
    tpl = load_template(conn, tenant.id, template_id)
    filename = f"{tpl['code']}-v{tpl['version']}.xlsx"
    with tempfile.TemporaryDirectory() as d:
        out = generate_xlsx(tpl, tpl["fields"], Path(d) / filename)
        content = Path(out).read_bytes()
    return Response(
        content,
        media_type=XLSX_MEDIA,
        headers={"Content-Disposition": f'attachment; filename="{filename}"'},
    )
