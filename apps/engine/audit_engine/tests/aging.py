"""Aging buckets by age of a date. See docs/AUDIT-TESTS.md."""

from __future__ import annotations

from datetime import date

import polars as pl

from audit_engine._types import Finding, Severity
from audit_engine.tests._util import with_ref
from audit_engine.tests.registry import register

REQUIRED_ROLES = ["date"]


@register("aging", roles=REQUIRED_ROLES)
def aging(df: pl.DataFrame, roles: dict, params: dict) -> list[Finding]:
    """Bucket records by age (as_of - date), one INFO finding per non-empty bucket.

    params:
        as_of: ISO date string (default: latest date in data, so runs are repeatable).
        buckets: ascending upper bounds in days (default [30, 60, 90]); last bucket is open.
    Future-dated records (negative age) fall into the first bucket.
    Amount is summed when the 'amount' role is mapped.
    """
    dcol = roles["date"]
    acol = roles.get("amount")
    bounds = sorted(int(b) for b in params.get("buckets", [30, 60, 90]))
    d = with_ref(df).filter(pl.col(dcol).is_not_null())
    if d.height == 0:
        return []
    d = d.with_columns(pl.col(dcol).cast(pl.Date))
    as_of = date.fromisoformat(str(params["as_of"])) if params.get("as_of") else d[dcol].max()

    labels = []
    lo = 0
    for b in bounds:
        labels.append(f"{lo}-{b}")
        lo = b + 1
    labels.append(f"{lo}+")

    buckets: list[list[int]] = [[] for _ in labels]
    for i, x in enumerate(d[dcol].to_list()):
        age = (as_of - x).days
        j = next((k for k, b in enumerate(bounds) if age <= b), len(bounds))
        buckets[j].append(i)

    refs = d["__ref"].to_list()
    amounts = d[acol].to_list() if acol else []
    out: list[Finding] = []
    for label, idx in zip(labels, buckets, strict=True):
        if not idx:
            continue
        data: dict = {"bucket": label, "count": len(idx), "as_of": str(as_of)}
        if acol:
            data["total"] = float(sum(amounts[i] or 0 for i in idx))
        out.append(
            Finding(
                severity=Severity.INFO,
                summary=f"Age {label} days: {len(idx)} records",
                row_refs=[int(refs[i]) for i in idx],
                data=data,
            )
        )
    return out
