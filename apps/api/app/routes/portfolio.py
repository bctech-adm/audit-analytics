"""C6 partner portfolio: one row per engagement the caller can see, with stage, paper progress,
sign-off level, open review notes and days to the report date (docs/API.md). Read-only and
derived from each engagement's C4 index, so the figures match `GET /engagements/{id}/index`."""

from __future__ import annotations

from datetime import date

from audit_engine.portfolio import summarize
from fastapi import APIRouter

from app.auth import Conn, CurrentTenant
from app.routes.engagements import list_engagements
from app.routes.wp_index import get_index

router = APIRouter()


@router.get("/portfolio")
def get_portfolio(conn: Conn, tenant: CurrentTenant) -> list[dict]:
    today = date.today()
    out = []
    for eng in list_engagements(conn, tenant):
        rows = get_index(eng["id"], conn, tenant)["rows"]
        out.append({
            "engagement_id": eng["id"],
            "client_name": eng["client_name"],
            "period_end": eng["period_end"],
            "stage": eng["stage"],
            "report_date": eng["report_date"],
            "locked_at": eng["locked_at"],
            **summarize(eng, rows, today),
        })  # fmt: skip
    return out
