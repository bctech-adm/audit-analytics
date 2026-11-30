"""FastAPI entrypoint (docs/API.md). Thin layer: it enqueues audit runs, never runs them."""

from __future__ import annotations

import logging
import os
import time
from contextlib import asynccontextmanager

import psycopg
from fastapi import FastAPI

from app import db
from app.routes import engagements, runs, templates, uploads, workpaper

log = logging.getLogger("audit_api")

DB_CONNECT_TIMEOUT_S = 30


def connect_with_retry(timeout_s: float = DB_CONNECT_TIMEOUT_S) -> psycopg.Connection:
    deadline = time.monotonic() + timeout_s
    while True:
        try:
            return db.connect()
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
        db.seed(conn, os.environ.get("SEED_API_KEY", "dev-api-key"))
    yield


app = FastAPI(title="audit-analytics API", lifespan=lifespan)


@app.get("/health")
def health() -> dict:
    return {"status": "ok"}


app.include_router(templates.router)
app.include_router(uploads.router)
app.include_router(runs.router)
app.include_router(engagements.router)
app.include_router(workpaper.router)
