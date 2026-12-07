"""C4 working-paper index: every KKP ref with status, counts, evidence, open notes, preparer and
reviewer (docs/API.md). Read-only, computed on demand."""

from __future__ import annotations

import uuid

from audit_engine.wp_index import build_index
from fastapi import APIRouter

from app.auth import Conn, CurrentTenant
from app.routes.engagements import load_engagement
from app.routes.uploads import latest_dataset
from app.routes.workpaper import build_workpaper, list_evidence

router = APIRouter()


@router.get("/engagements/{engagement_id}/index")
def get_index(engagement_id: uuid.UUID, conn: Conn, tenant: CurrentTenant) -> dict:
    load_engagement(conn, tenant, engagement_id)
    wp = build_workpaper(conn, tenant.id, engagement_id)  # sets sign-off stale + JE-4/5 result
    run_id = wp["latest_run_id"]
    run_tests = None
    if run_id:
        run_tests = conn.execute(
            "SELECT test_codes FROM audit_runs WHERE id = %s", (run_id,)
        ).fetchone()["test_codes"]
    has_tb = latest_dataset(conn, tenant.id, engagement_id, "trial-balance") is not None
    rows = build_index(wp["entries"], run_tests, list_evidence(conn, engagement_id), has_tb)
    return {"latest_run_id": run_id, "rows": rows}
