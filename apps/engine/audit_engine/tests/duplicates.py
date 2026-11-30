"""Exact-duplicate detection. Pure function. See docs/AUDIT-TESTS.md."""

from __future__ import annotations

import polars as pl

from audit_engine._types import Finding, Severity
from audit_engine.tests.registry import register

REQUIRED_ROLES = ["id"]  # falls back to amount+date+party if 'id' absent (see params)


@register("duplicates", roles=REQUIRED_ROLES)
def duplicates(df: pl.DataFrame, roles: dict, params: dict) -> list[Finding]:
    """Flag records that are exact duplicates on the key columns.

    params:
        key_roles: optional list of roles to dedupe on (default: ["id"]).
    """
    key_roles = params.get("key_roles", ["id"])
    cols = [roles[r] for r in key_roles if r in roles]
    if not cols:
        return []

    idx = params.get("row_index_col", "row_index")
    has_idx = idx in df.columns

    dupes = (df.with_row_index("__i") if not has_idx else df).filter(
        pl.struct(cols).is_duplicated()
    )

    if dupes.height == 0:
        return []

    findings: list[Finding] = []
    group_cols = cols
    for key, grp in dupes.group_by(group_cols):
        ref_col = idx if has_idx else "__i"
        refs = grp.get_column(ref_col).to_list()
        findings.append(
            Finding(
                severity=Severity.WARNING,
                summary=f"{len(refs)} duplicate records for {dict(zip(group_cols, key))}",
                row_refs=[int(r) for r in refs],
            )
        )
    return findings
