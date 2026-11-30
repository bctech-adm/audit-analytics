"""Missing/duplicate periods in a date column. See docs/AUDIT-TESTS.md."""

from __future__ import annotations

from datetime import date, timedelta

import polars as pl

from audit_engine._types import Finding, Severity
from audit_engine.tests._util import with_ref
from audit_engine.tests.registry import register

REQUIRED_ROLES = ["date"]


def _key(d: date, unit: str) -> str:
    return d.isoformat() if unit == "day" else d.strftime("%Y-%m")


@register("gaps_dates", roles=REQUIRED_ROLES)
def gaps_dates(df: pl.DataFrame, roles: dict, params: dict) -> list[Finding]:
    """Report missing periods between min and max date, optionally periods with >1 record.

    params:
        period: "day" (default) or "month".
        report_duplicates: also flag periods holding more than one record (default False,
            since several rows per day is normal).
    """
    col = roles["date"]
    unit = params.get("period", "day")
    d = with_ref(df).filter(pl.col(col).is_not_null())
    if d.height < 2:
        return []
    dates = d[col].cast(pl.Date).to_list()
    refs = d["__ref"].to_list()
    found = {_key(x, unit) for x in dates}
    lo, hi = min(dates), max(dates)

    missing: list[str] = []
    cur = lo if unit == "day" else date(lo.year, lo.month, 1)
    while cur <= hi:
        if _key(cur, unit) not in found:
            missing.append(_key(cur, unit))
        if unit == "day":
            cur += timedelta(days=1)
        else:
            cur = date(cur.year + (cur.month == 12), cur.month % 12 + 1, 1)

    out: list[Finding] = []
    if missing:
        out.append(
            Finding(
                severity=Severity.WARNING,
                summary=f"{len(missing)} missing {unit}s between {lo} and {hi}",
                data={"missing": missing[:1000], "truncated": len(missing) > 1000, "period": unit},
            )
        )
    if params.get("report_duplicates"):
        groups: dict[str, list[int]] = {}
        for x, r in zip(dates, refs, strict=True):
            groups.setdefault(_key(x, unit), []).append(int(r))
        for key in sorted(groups):
            if len(groups[key]) > 1:
                out.append(
                    Finding(
                        severity=Severity.WARNING,
                        summary=f"{len(groups[key])} records in {unit} {key}",
                        row_refs=sorted(groups[key]),
                        data={"period": unit, "key": key},
                    )
                )
    return out
