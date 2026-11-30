"""Statistical outliers on amount (z-score / IQR). See docs/AUDIT-TESTS.md."""

from __future__ import annotations

import polars as pl

from audit_engine._types import Finding, Severity
from audit_engine.tests._util import with_ref
from audit_engine.tests.registry import register

REQUIRED_ROLES = ["amount"]


@register("outliers", roles=REQUIRED_ROLES)
def outliers(df: pl.DataFrame, roles: dict, params: dict) -> list[Finding]:
    """One aggregated WARNING finding listing all outlier rows.

    params:
        method: "iqr" (default) or "zscore".
        k: IQR multiplier (default 1.5).
        z: z-score cutoff (default 3.0).
    Needs at least 4 non-null values.
    """
    col = roles["amount"]
    method = params.get("method", "iqr")
    d = with_ref(df).filter(pl.col(col).is_not_null())
    if d.height < 4:
        return []
    s = d[col].cast(pl.Float64)

    if method == "zscore":
        mean, sd = s.mean(), s.std()
        if not sd:
            return []
        z = float(params.get("z", 3.0))
        mask = ((s - mean).abs() / sd) > z
        info = {"method": "zscore", "mean": float(mean), "std": float(sd), "z": z}
    else:
        q1, q3 = s.quantile(0.25, "linear"), s.quantile(0.75, "linear")
        k = float(params.get("k", 1.5))
        lo, hi = q1 - k * (q3 - q1), q3 + k * (q3 - q1)
        mask = (s < lo) | (s > hi)
        info = {
            "method": "iqr",
            "q1": float(q1),
            "q3": float(q3),
            "k": k,
            "lower": float(lo),
            "upper": float(hi),
        }

    hits = d.filter(mask)
    if hits.height == 0:
        return []
    values = hits[col].cast(pl.Float64).to_list()
    return [
        Finding(
            severity=Severity.WARNING,
            summary=f"{hits.height} outliers in {col} ({info['method']})",
            row_refs=[int(r) for r in hits["__ref"].to_list()],
            data={**info, "values": values[:1000]},
        )
    ]
