"""Per-request DB connection + caller → tenant (docs/API.md "Auth").

A caller is either a logged-in user (`Authorization: Bearer <session token>`) or a script
holding the tenant key (`X-API-Key`).
"""

from __future__ import annotations

import uuid
from collections.abc import Iterator
from dataclasses import dataclass
from typing import Annotated

import psycopg
from fastapi import Depends, Header, HTTPException

from app import db, users


@dataclass(frozen=True)
class Tenant:
    id: uuid.UUID
    name: str
    user_id: uuid.UUID | None = None
    user_name: str | None = None
    role: str | None = None

    @property
    def actor(self) -> str:
        return f"user:{self.user_id}" if self.user_id else f"api-key:{self.id}"

    @property
    def sees_all(self) -> bool:
        """Admins and API-key scripts see every engagement of the tenant."""
        return not self.user_id or self.role == "admin"

    def engagement_clause(self, col: str, allow_null: bool = False) -> tuple[str, tuple]:
        """SQL (`AND ...`) restricting `col` (an engagement id) to the caller's engagements."""
        if self.sees_all:
            return "", ()
        member = (
            f"{col} IN (SELECT engagement_id FROM engagement_members"
            " WHERE user_id = %s AND removed_at IS NULL)"
        )
        return (f" AND ({col} IS NULL OR {member})" if allow_null else f" AND {member}"), (
            self.user_id,
        )

    def person(self, typed: str | None) -> str:
        """Name recorded as author/confirmer: the logged-in user, else the name the script sent."""
        if self.user_name:
            return self.user_name
        if typed and typed.strip():
            return typed.strip()
        raise HTTPException(status_code=400, detail="author is required for API-key callers")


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


def bearer_token(authorization: str | None) -> str | None:
    if authorization and authorization.lower().startswith("bearer "):
        return authorization[7:].strip() or None
    return None


def get_tenant(
    conn: Conn,
    x_api_key: Annotated[str | None, Header()] = None,
    authorization: Annotated[str | None, Header()] = None,
) -> Tenant:
    token = bearer_token(authorization)
    if token:
        row = conn.execute(
            "SELECT u.id, u.name, u.role, t.id AS tenant_id, t.name AS tenant_name"
            " FROM user_sessions s JOIN users u ON u.id = s.user_id"
            " JOIN tenants t ON t.id = u.tenant_id"
            " WHERE s.token_hash = %s AND s.revoked_at IS NULL AND s.expires_at > now()"
            " AND u.active",
            (users.hash_token(token),),
        ).fetchone()
        if row:
            return Tenant(
                id=row["tenant_id"],
                name=row["tenant_name"],
                user_id=row["id"],
                user_name=row["name"],
                role=row["role"],
            )
        raise HTTPException(status_code=401, detail="session expired")
    if x_api_key:
        row = conn.execute(
            "SELECT id, name FROM tenants WHERE api_key_hash = %s", (db.hash_api_key(x_api_key),)
        ).fetchone()
        if row:
            return Tenant(id=row["id"], name=row["name"])
    raise HTTPException(status_code=401, detail="invalid api key")


CurrentTenant = Annotated[Tenant, Depends(get_tenant)]


def get_user(tenant: CurrentTenant) -> Tenant:
    if not tenant.user_id:
        raise HTTPException(status_code=401, detail="login required")
    return tenant


def get_admin(tenant: CurrentTenant) -> Tenant:
    """Admin user, or the tenant API key (bootstrap/scripts)."""
    if tenant.user_id and tenant.role != "admin":
        raise HTTPException(status_code=403, detail="admin only")
    return tenant


CurrentUser = Annotated[Tenant, Depends(get_user)]
CurrentAdmin = Annotated[Tenant, Depends(get_admin)]
