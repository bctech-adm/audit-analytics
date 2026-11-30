"""Per-request DB connection + X-API-Key → tenant (docs/API.md "Auth")."""

from __future__ import annotations

import uuid
from collections.abc import Iterator
from dataclasses import dataclass
from typing import Annotated

import psycopg
from fastapi import Depends, Header, HTTPException

from app import db


@dataclass(frozen=True)
class Tenant:
    id: uuid.UUID
    name: str

    @property
    def actor(self) -> str:
        return f"api-key:{self.id}"


def get_conn() -> Iterator[psycopg.Connection]:
    # autocommit: each `with conn.transaction()` is a real, committed transaction
    # (otherwise a prior SELECT would turn it into a mere savepoint).
    conn = db.connect()
    conn.autocommit = True
    try:
        yield conn
    finally:
        conn.close()


Conn = Annotated[psycopg.Connection, Depends(get_conn)]


def get_tenant(conn: Conn, x_api_key: Annotated[str | None, Header()] = None) -> Tenant:
    if x_api_key:
        row = conn.execute(
            "SELECT id, name FROM tenants WHERE api_key_hash = %s", (db.hash_api_key(x_api_key),)
        ).fetchone()
        if row:
            return Tenant(id=row["id"], name=row["name"])
    raise HTTPException(status_code=401, detail="invalid api key")


CurrentTenant = Annotated[Tenant, Depends(get_tenant)]
