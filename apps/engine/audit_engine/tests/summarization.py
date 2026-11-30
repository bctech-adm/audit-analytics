"""Totals/counts grouped by key. See docs/AUDIT-TESTS.md."""

from __future__ import annotations

import polars as pl

from audit_engine._types import Finding, Severity
from audit_engine.tests._util import with_ref
from audit_engine.tests.registry import register

REQUIRED_ROLES = ["category"]


@register("summarization", roles=REQUIRED_ROLES)
def summarization(df: pl.DataFrame, roles: dict, params: dict) -> list[Finding]:
    """One INFO finding per category value (sorted by key); sums amount if mapped.

    params:
        max_groups: cap on findings emitted (default 500).
    """
    kcol = roles["category"]
    acol = roles.get("amount")
    d = with_ref(df)
    max_groups = int(params.get("max_groups", 500))
    aggs = [pl.col("__ref").alias("__refs")]
    if acol:
        aggs += [pl.col(acol).sum().alias("__sum"), pl.col(acol).mean().alias("__mean")]
    groups = d.group_by(kcol).agg(*aggs).sort(pl.col(kcol).cast(pl.Utf8), nulls_last=True)

    out: list[Finding] = []
    for row in groups.head(max_groups).iter_rows(named=True):
        refs = sorted(int(r) for r in row["__refs"])
        data: dict = {"key": row[kcol], "count": len(refs)}
        summary = f"{row[kcol]}: {len(refs)} records"
        if acol:
            data["total"] = float(row["__sum"] or 0)
            data["mean"] = float(row["__mean"] or 0)
            summary += f", total {data['total']:.2f}"
        out.append(Finding(severity=Severity.INFO, summary=summary, row_refs=refs, data=data))
    return out
