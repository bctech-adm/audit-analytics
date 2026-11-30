"""Minimal DB access for the worker (psycopg 3, plain SQL). See docs/DATA-MODEL.md.

The API owns migrations; the worker only reads ingested data and appends results.
"""

from __future__ import annotations

import json
import os
import uuid

import psycopg
from psycopg.rows import dict_row
from psycopg.types.json import Jsonb


def connect() -> psycopg.Connection:
    """Autocommit connection: every write goes through an explicit ``conn.transaction()``."""
    return psycopg.connect(os.environ["DATABASE_URL"], row_factory=dict_row, autocommit=True)


def log_action(
    conn: psycopg.Connection,
    *,
    action: str,
    actor: str = "worker",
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
