"""Gap detection in a numeric sequence (invoice/cheque numbers). See docs/AUDIT-TESTS.md."""

from __future__ import annotations

import polars as pl

from audit_engine._types import Finding, Severity
from audit_engine.tests.registry import register

REQUIRED_ROLES = ["id"]


@register("gaps", roles=REQUIRED_ROLES)
def gaps(df: pl.DataFrame, roles: dict, params: dict) -> list[Finding]:
    """Find missing numbers in the (integer) sequence of the id role.

    params:
        prefix_strip: optional regex of non-numeric prefix to strip before parsing.
    """
    col = roles["id"]
    s = df.get_column(col).cast(pl.Utf8)
    if (prefix := params.get("prefix_strip")):
        s = s.str.replace_all(prefix, "")
    nums = s.str.extract(r"(\d+)").cast(pl.Int64, strict=False).drop_nulls().unique().sort()
    if nums.len() < 2:
        return []

    lo, hi = int(nums.min()), int(nums.max())
    present = set(nums.to_list())
    missing = [n for n in range(lo, hi + 1) if n not in present]
    if not missing:
        return []

    return [
        Finding(
            severity=Severity.WARNING,
            summary=f"{len(missing)} missing sequence numbers between {lo} and {hi}",
            data={"missing": missing[:1000], "truncated": len(missing) > 1000},
        )
    ]
