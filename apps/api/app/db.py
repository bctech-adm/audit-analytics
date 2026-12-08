"""Minimal DB access layer (psycopg 3, plain SQL). See docs/DATA-MODEL.md.

- connect(): one connection per request/job, dict rows.
- migrate(): applies db/migrations/*.sql once each, tracked in schema_migrations.
- seed(): idempotent seed of the demo tenant + global templates from db/seed/templates.
- log_action(): the ONLY way to write audit_log (append-only, rule #3).
"""

from __future__ import annotations

import hashlib
import json
import os
import uuid
from pathlib import Path

import psycopg
from psycopg import sql
from psycopg.rows import dict_row
from psycopg.types.json import Jsonb

_DEFAULT_DB_DIR = Path(__file__).resolve().parents[3] / "db"
_MIGRATION_LOCK = 724_001  # pg_advisory_lock key, arbitrary but fixed

DEMO_TENANT_ID = uuid.UUID("00000000-0000-0000-0000-000000000001")


LOCKED_SQLSTATE = "AA001"  # raised by the C5 lock triggers (0016_lock.sql)


def db_dir() -> Path:
    return Path(os.environ.get("DB_DIR", _DEFAULT_DB_DIR))


def connect() -> psycopg.Connection:
    return psycopg.connect(os.environ["DATABASE_URL"], row_factory=dict_row)


def connect_owner() -> psycopg.Connection:
    """Schema owner, used only at startup for migrations + seeds. Falls back to DATABASE_URL."""
    url = os.environ.get("MIGRATION_DATABASE_URL") or os.environ["DATABASE_URL"]
    return psycopg.connect(url, row_factory=dict_row)


def set_app_role_password(conn: psycopg.Connection, password: str) -> None:
    """Enable login for the non-owner runtime role (migration 0008) with the env password."""
    conn.execute(sql.SQL("ALTER ROLE audit_app LOGIN PASSWORD {}").format(sql.Literal(password)))
    conn.commit()


def hash_api_key(key: str) -> str:
    return hashlib.sha256(key.encode("utf-8")).hexdigest()


def migrate(conn: psycopg.Connection) -> list[str]:
    """Apply pending migrations in filename order. Returns the names applied."""
    applied: list[str] = []
    with conn.transaction():
        conn.execute("SELECT pg_advisory_xact_lock(%s)", (_MIGRATION_LOCK,))
        conn.execute(
            "CREATE TABLE IF NOT EXISTS schema_migrations ("
            " name text PRIMARY KEY, applied_at timestamptz NOT NULL DEFAULT now())"
        )
        done = {r["name"] for r in conn.execute("SELECT name FROM schema_migrations")}
        for path in sorted((db_dir() / "migrations").glob("*.sql")):
            if path.name in done:
                continue
            conn.execute(path.read_text(encoding="utf-8"))
            conn.execute("INSERT INTO schema_migrations (name) VALUES (%s)", (path.name,))
            applied.append(path.name)
    return applied


def seed(conn: psycopg.Connection, api_key: str) -> None:
    """Idempotent: demo tenant (API key from env) + global template definitions."""
    with conn.transaction():
        conn.execute(
            "INSERT INTO tenants (id, name, api_key_hash) VALUES (%s, 'demo', %s)"
            " ON CONFLICT (id) DO UPDATE SET api_key_hash = EXCLUDED.api_key_hash",
            (DEMO_TENANT_ID, hash_api_key(api_key)),
        )
        for path in sorted((db_dir() / "seed" / "templates").glob("*.json")):
            tpl = json.loads(path.read_text(encoding="utf-8"))
            exists = conn.execute(
                "SELECT 1 FROM templates WHERE code = %s AND version = %s",
                (tpl["code"], tpl["version"]),
            ).fetchone()
            if exists:
                continue
            template_id = insert_template(conn, None, tpl)
            log_action(
                conn,
                action="template.seed",
                actor="system",
                params={"code": tpl["code"], "version": tpl["version"], "file": path.name},
                result={"template_id": str(template_id)},
            )


def seed_admin(conn: psycopg.Connection, email: str, password: str) -> None:
    """First admin of the demo tenant, only while that tenant has no users at all."""
    from app import users  # local: keeps db importable without the auth helpers

    with conn.transaction():
        if conn.execute("SELECT 1 FROM users WHERE tenant_id = %s", (DEMO_TENANT_ID,)).fetchone():
            return
        uid = uuid.uuid4()
        conn.execute(
            "INSERT INTO users (id, tenant_id, email, name, role, password_hash)"
            " VALUES (%s,%s,%s,'Administrator','admin',%s)",
            (uid, DEMO_TENANT_ID, email.strip().lower(), users.hash_password(password)),
        )
        log_action(
            conn, action="user.seed", actor="system", tenant_id=DEMO_TENANT_ID,
            params={"email": email.strip().lower(), "role": "admin"}, result={"user_id": str(uid)},
        )  # fmt: skip


def insert_template(conn: psycopg.Connection, tenant_id: uuid.UUID | None, tpl: dict) -> uuid.UUID:
    """Insert a template definition (docs/API.md TemplateIn shape). Returns its id."""
    template_id = uuid.uuid4()
    conn.execute(
        "INSERT INTO templates (id, tenant_id, code, version, name, description,"
        " roles_json, default_tests, cross_rules) VALUES (%s,%s,%s,%s,%s,%s,%s,%s,%s)",
        (
            template_id,
            tenant_id,
            tpl["code"],
            tpl.get("version", 1),
            tpl["name"],
            tpl.get("description", ""),
            Jsonb(tpl.get("roles", {})),
            Jsonb(tpl.get("default_tests", [])),
            Jsonb(tpl.get("cross_rules", [])),
        ),
    )
    for i, f in enumerate(tpl["fields"]):
        conn.execute(
            "INSERT INTO template_fields (id, template_id, key, label, data_type, required,"
            " is_unique, rules_json, guidance, example, ord)"
            " VALUES (%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s)",
            (
                uuid.uuid4(),
                template_id,
                f["key"],
                f.get("label", f["key"]),
                f["data_type"],
                f.get("required", False),
                f.get("unique", False),
                Jsonb(f.get("rules", {})),
                f.get("guidance", ""),
                f.get("example", ""),
                i,
            ),
        )
    return template_id


def log_action(
    conn: psycopg.Connection,
    *,
    action: str,
    actor: str,
    params: dict | None = None,
    result: dict | None = None,
    tenant_id: uuid.UUID | None = None,
    upload_id: uuid.UUID | None = None,
    run_id: uuid.UUID | None = None,
) -> None:
    """Append one audit_log entry (never updated or deleted)."""
    conn.execute(
        "INSERT INTO audit_log (tenant_id, upload_id, run_id, action, actor, params, result)"
        " VALUES (%s,%s,%s,%s,%s,%s,%s)",
        (
            tenant_id,
            upload_id,
            run_id,
            action,
            actor,
            Jsonb(params or {}, dumps=_dumps),
            Jsonb(result or {}, dumps=_dumps),
        ),
    )


def _dumps(obj) -> str:
    return json.dumps(obj, default=str)
