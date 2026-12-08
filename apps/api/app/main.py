"""FastAPI entrypoint (docs/API.md). Thin layer: it enqueues audit runs, never runs them."""

from __future__ import annotations

import logging
import os
import time
from contextlib import asynccontextmanager

import psycopg
from fastapi import FastAPI, Request
from fastapi.responses import JSONResponse

from app import db
from app.routes import (
    account_map,
    archive,
    auth_users,
    engagements,
    evidence,
    materiality,
    portfolio,
    risks,
    runs,
    stages,
    templates,
    uploads,
    workpaper,
    wp_index,
)

log = logging.getLogger("audit_api")

DB_CONNECT_TIMEOUT_S = 30


def connect_with_retry(timeout_s: float = DB_CONNECT_TIMEOUT_S) -> psycopg.Connection:
    deadline = time.monotonic() + timeout_s
    while True:
        try:
            return db.connect_owner()
        except psycopg.OperationalError:
            if time.monotonic() >= deadline:
                raise
            log.warning("database not ready, retrying")
            time.sleep(1)


@asynccontextmanager
async def lifespan(_app: FastAPI):
    with connect_with_retry() as conn:
        applied = db.migrate(conn)
        if applied:
            log.info("applied migrations: %s", applied)
        if os.environ.get("APP_DB_PASSWORD"):
            db.set_app_role_password(conn, os.environ["APP_DB_PASSWORD"])
        db.seed(conn, os.environ.get("SEED_API_KEY", "dev-api-key"))
        db.seed_admin(
            conn,
            os.environ.get("SEED_ADMIN_EMAIL", "admin@demo.local"),
            os.environ.get("SEED_ADMIN_PASSWORD", "admin12345"),
        )
    yield


app = FastAPI(title="audit-analytics API", lifespan=lifespan)


@app.exception_handler(psycopg.Error)
async def db_error(_request: Request, exc: psycopg.Error):
    """A write refused by the C5 lock triggers (SQLSTATE AA001) is a 409, not a server error."""
    if exc.sqlstate == db.LOCKED_SQLSTATE:
        return JSONResponse(status_code=409, content={"detail": "perikatan sudah dikunci"})
    raise exc


@app.get("/health")
def health() -> dict:
    return {"status": "ok"}


app.include_router(templates.router)
app.include_router(uploads.router)
app.include_router(runs.router)
app.include_router(engagements.router)
app.include_router(workpaper.router)
app.include_router(materiality.router)
app.include_router(stages.router)
app.include_router(risks.router)
app.include_router(evidence.router)
app.include_router(wp_index.router)
app.include_router(portfolio.router)
app.include_router(archive.router)
app.include_router(account_map.router)
app.include_router(auth_users.router)
