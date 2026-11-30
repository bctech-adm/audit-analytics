"""Distribution of amounts across value bands. See docs/AUDIT-TESTS.md."""

from __future__ import annotations

from itertools import pairwise

import polars as pl

from audit_engine._types import Finding, Severity
from audit_engine.tests._util import with_ref
from audit_engine.tests.registry import register

REQUIRED_ROLES = ["amount"]


@register("stratification", roles=REQUIRED_ROLES)
def stratification(df: pl.DataFrame, roles: dict, params: dict) -> list[Finding]:
    """One INFO finding per non-empty band.

    params:
        bands: ascending edges; bands are (-inf, e0), [e0, e1), ..., [en, inf).
        n_bands: equal-width bands over min..max when 'bands' absent (default 5);
            the last band includes the max.
    """
    col = roles["amount"]
    d = with_ref(df).filter(pl.col(col).is_not_null())
    if d.height == 0:
        return []
    vals = d[col].cast(pl.Float64).to_list()
    refs = d["__ref"].to_list()

    if params.get("bands"):
        edges = sorted(float(e) for e in params["bands"])
        bands: list[tuple[float | None, float | None]] = [(None, edges[0])]
        bands += list(pairwise(edges))
        bands.append((edges[-1], None))
    else:
        n = max(1, int(params.get("n_bands", 5)))
        lo, hi = min(vals), max(vals)
        step = (hi - lo) / n or 1.0
        edges = [lo + step * i for i in range(n)]
        bands = [(e, e + step) for e in edges[:-1]] + [(edges[-1], None)]

    buckets: list[list[int]] = [[] for _ in bands]
    for i, v in enumerate(vals):
        for j, (a, b) in enumerate(bands):
            if (a is None or v >= a) and (b is None or v < b):
                buckets[j].append(i)
                break

    out: list[Finding] = []
    total = len(vals)
    for (a, b), idx in zip(bands, buckets, strict=True):
        if not idx:
            continue
        s = sum(vals[i] for i in idx)
        lo_s = "-inf" if a is None else f"{a:g}"
        hi_s = "inf" if b is None else f"{b:g}"
        out.append(
            Finding(
                severity=Severity.INFO,
                summary=f"Band [{lo_s}, {hi_s}): {len(idx)} records, total {s:.2f}",
                row_refs=[int(refs[i]) for i in idx],
                data={
                    "lower": a,
                    "upper": b,
                    "count": len(idx),
                    "total": float(s),
                    "pct_count": round(100 * len(idx) / total, 2),
                },
            )
        )
    return out
