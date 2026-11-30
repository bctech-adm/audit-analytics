"""Integration fixtures. Run only when TEST_DATABASE_URL is set.

Migrations are applied test-side with the same schema_migrations bookkeeping as the API
(apps/api/app/db.py:migrate) — the worker must not import the API.
"""

from __future__ import annotations

import os
from pathlib import Path

import psycopg
import pytest
from psycopg.rows import dict_row

MIGRATIONS = Path(__file__).resolve().parents[3] / "db" / "migrations"
_MIGRATION_LOCK = 727_001  # any constant; serializes concurrent test sessions


def _migrate(conn: psycopg.Connection) -> None:
    with conn.transaction():
        conn.execute("SELECT pg_advisory_xact_lock(%s)", (_MIGRATION_LOCK,))
        conn.execute(
            "CREATE TABLE IF NOT EXISTS schema_migrations ("
            " name text PRIMARY KEY, applied_at timestamptz NOT NULL DEFAULT now())"
        )
        done = {r["name"] for r in conn.execute("SELECT name FROM schema_migrations")}
        for path in sorted(MIGRATIONS.glob("*.sql")):
            if path.name in done:
                continue
            conn.execute(path.read_text(encoding="utf-8"))
            conn.execute("INSERT INTO schema_migrations (name) VALUES (%s)", (path.name,))


@pytest.fixture(scope="session")
def test_db_url() -> str:
    url = os.environ.get("TEST_DATABASE_URL")
    if not url:
        pytest.skip("TEST_DATABASE_URL not set")
    with psycopg.connect(url, row_factory=dict_row, autocommit=True) as conn:
        _migrate(conn)
    return url


@pytest.fixture
def conn(test_db_url, monkeypatch):
    monkeypatch.setenv("DATABASE_URL", test_db_url)
    with psycopg.connect(test_db_url, row_factory=dict_row, autocommit=True) as c:
        yield c
