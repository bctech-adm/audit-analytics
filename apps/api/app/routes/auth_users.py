"""Login/logout and user management (docs/API.md "Auth" / "Users")."""

from __future__ import annotations

import uuid
from datetime import UTC, datetime, timedelta
from typing import Annotated, Literal

import psycopg
from fastapi import APIRouter, Header, HTTPException
from pydantic import BaseModel, Field, StringConstraints

from app import db, users
from app.auth import Conn, CurrentAdmin, CurrentUser, bearer_token

router = APIRouter()

Role = Literal["staff", "senior", "manager", "partner", "admin"]
Email = Annotated[str, StringConstraints(strip_whitespace=True, to_lower=True, min_length=3)]
Name = Annotated[str, StringConstraints(strip_whitespace=True, min_length=1)]
Password = Annotated[str, Field(min_length=users.MIN_PASSWORD)]

USER_COLS = "id, email, name, role, active, created_at"


class LoginIn(BaseModel):
    email: Email
    password: str


class PasswordIn(BaseModel):
    current_password: str
    new_password: Password


class UserIn(BaseModel):
    email: Email
    name: Name
    role: Role
    password: Password


class UserPatch(BaseModel):
    name: Name | None = None
    role: Role | None = None
    active: bool | None = None
    password: Password | None = None


def _me(t) -> dict:
    return {"id": t.user_id, "name": t.user_name, "role": t.role, "tenant": t.name}


def _revoke_all(conn: psycopg.Connection, user_id) -> None:
    conn.execute(
        "UPDATE user_sessions SET revoked_at = now() WHERE user_id = %s AND revoked_at IS NULL",
        (user_id,),
    )


@router.post("/auth/login")
def login(body: LoginIn, conn: Conn) -> dict:
    row = conn.execute(
        "SELECT id, tenant_id, name, role, active, password_hash FROM users WHERE email = %s",
        (body.email,),
    ).fetchone()
    ok = bool(row and row["active"] and users.verify_password(body.password, row["password_hash"]))
    with conn.transaction():
        db.log_action(
            conn,
            action="auth.login",
            actor=f"user:{row['id']}" if row else f"email:{body.email}",
            tenant_id=row["tenant_id"] if row else None,
            params={"email": body.email},
            result={"status": "ok" if ok else "failed"},
        )
    if not ok:  # outside the transaction so the failed attempt stays logged
        raise HTTPException(status_code=401, detail="email atau kata sandi salah")
    token = users.new_token()
    expires = datetime.now(UTC) + timedelta(hours=users.SESSION_HOURS)
    with conn.transaction():
        conn.execute(
            "INSERT INTO user_sessions (token_hash, user_id, expires_at) VALUES (%s,%s,%s)",
            (users.hash_token(token), row["id"], expires),
        )
    return {
        "token": token,
        "expires_at": expires,
        "user": {"id": row["id"], "name": row["name"], "role": row["role"]},
    }


@router.post("/auth/logout")
def logout(
    conn: Conn, user: CurrentUser, authorization: Annotated[str | None, Header()] = None
) -> dict:
    with conn.transaction():
        conn.execute(
            "UPDATE user_sessions SET revoked_at = now() WHERE token_hash = %s",
            (users.hash_token(bearer_token(authorization) or ""),),
        )
        db.log_action(conn, action="auth.logout", actor=user.actor, tenant_id=user.id)
    return {"status": "ok"}


@router.get("/auth/me")
def me(user: CurrentUser) -> dict:
    return _me(user)


@router.post("/auth/password")
def change_password(body: PasswordIn, conn: Conn, user: CurrentUser) -> dict:
    row = conn.execute("SELECT password_hash FROM users WHERE id = %s", (user.user_id,)).fetchone()
    if not users.verify_password(body.current_password, row["password_hash"]):
        raise HTTPException(status_code=400, detail="kata sandi lama salah")
    with conn.transaction():
        conn.execute(
            "UPDATE users SET password_hash = %s WHERE id = %s",
            (users.hash_password(body.new_password), user.user_id),
        )
        db.log_action(
            conn, action="user.password", actor=user.actor, tenant_id=user.id,
            params={"user_id": str(user.user_id)},
        )  # fmt: skip
    return {"status": "ok"}


@router.get("/users/directory")
def user_directory(conn: Conn, user: CurrentUser) -> list[dict]:
    """Active colleagues (no email) for picking an engagement team."""
    return conn.execute(
        "SELECT id, name, role FROM users WHERE tenant_id = %s AND active ORDER BY name",
        (user.id,),
    ).fetchall()


@router.get("/users")
def list_users(conn: Conn, admin: CurrentAdmin) -> list[dict]:
    return conn.execute(
        f"SELECT {USER_COLS} FROM users WHERE tenant_id = %s ORDER BY name, email", (admin.id,)
    ).fetchall()


@router.post("/users", status_code=201)
def create_user(body: UserIn, conn: Conn, admin: CurrentAdmin) -> dict:
    uid = uuid.uuid4()
    with conn.transaction():
        try:
            row = conn.execute(
                "INSERT INTO users (id, tenant_id, email, name, role, password_hash)"
                f" VALUES (%s,%s,%s,%s,%s,%s) RETURNING {USER_COLS}",
                (uid, admin.id, body.email, body.name, body.role,
                 users.hash_password(body.password)),
            ).fetchone()  # fmt: skip
        except psycopg.errors.UniqueViolation as e:
            raise HTTPException(status_code=409, detail="email sudah terdaftar") from e
        db.log_action(
            conn, action="user.create", actor=admin.actor, tenant_id=admin.id,
            params={"email": body.email, "name": body.name, "role": body.role},
            result={"user_id": str(uid)},
        )  # fmt: skip
    return row


@router.patch("/users/{user_id}")
def update_user(user_id: uuid.UUID, body: UserPatch, conn: Conn, admin: CurrentAdmin) -> dict:
    changes = body.model_dump(exclude_none=True)
    if not changes:
        raise HTTPException(status_code=400, detail="nothing to change")
    if user_id == admin.user_id and (changes.get("active") is False or changes.get("role", "admin")
                                     != "admin"):  # fmt: skip
        raise HTTPException(
            status_code=400, detail="admin tidak dapat menonaktifkan/menurunkan dirinya sendiri"
        )
    with conn.transaction():
        before = conn.execute(
            f"SELECT {USER_COLS} FROM users WHERE id = %s AND tenant_id = %s FOR UPDATE",
            (user_id, admin.id),
        ).fetchone()
        if not before:
            raise HTTPException(status_code=404, detail="user not found")
        cols = {k: v for k, v in changes.items() if k != "password"}
        if "password" in changes:
            cols["password_hash"] = users.hash_password(changes["password"])
        sets = ", ".join(f"{k} = %s" for k in cols)
        after = conn.execute(
            f"UPDATE users SET {sets} WHERE id = %s RETURNING {USER_COLS}",
            (*cols.values(), user_id),
        ).fetchone()
        if "password" in changes or changes.get("active") is False:
            _revoke_all(conn, user_id)
        logged = {k: v for k, v in changes.items() if k != "password"}
        db.log_action(
            conn, action="user.update", actor=admin.actor, tenant_id=admin.id,
            params={"user_id": str(user_id), "changes": logged,
                    "password_reset": "password" in changes},
            result={"before": {k: before[k] for k in logged}},
        )  # fmt: skip
    return after
