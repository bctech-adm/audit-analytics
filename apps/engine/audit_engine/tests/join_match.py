"""Unmatched records across two datasets. See docs/AUDIT-TESTS.md."""

from __future__ import annotations

import polars as pl

from audit_engine._types import Finding, Severity
from audit_engine.tests._util import with_ref
from audit_engine.tests.registry import register

REQUIRED_ROLES = ["id"]


@register("join_match", roles=REQUIRED_ROLES)
def join_match(df: pl.DataFrame, roles: dict, params: dict) -> list[Finding]:
    """Compare the id role against a second dataset supplied through params.

    params:
        other_rows: list of dicts (second dataset). Empty/absent -> no findings.
        other_id_key: key in those dicts holding the id (default "id").
    Ids are compared as stripped strings.
    """
    other = params.get("other_rows") or []
    if not other:
        return []
    key = params.get("other_id_key", "id")
    col = roles["id"]
    d = with_ref(df).filter(pl.col(col).is_not_null())
    left = [str(x).strip() for x in d[col].to_list()]
    refs = [int(r) for r in d["__ref"].to_list()]
    right = {str(r[key]).strip() for r in other if r.get(key) is not None}

    un_left = [(r, v) for r, v in zip(refs, left, strict=True) if v not in right]
    out: list[Finding] = []
    if un_left:
        out.append(
            Finding(
                severity=Severity.WARNING,
                summary=f"{len(un_left)} records not found in the other dataset",
                row_refs=[r for r, _ in un_left],
                data={"side": "this", "ids": sorted({v for _, v in un_left})[:1000]},
            )
        )
    un_right = sorted(right - set(left))
    if un_right:
        out.append(
            Finding(
                severity=Severity.WARNING,
                summary=f"{len(un_right)} ids in the other dataset not found here",
                data={"side": "other", "ids": un_right[:1000]},
            )
        )
    return out
