"""Benford's Law first-digit test. Pure function. See docs/AUDIT-TESTS.md."""

from __future__ import annotations

import math

import polars as pl

from audit_engine._types import Finding, Severity
from audit_engine.tests.registry import register

REQUIRED_ROLES = ["amount"]

# Expected first-digit distribution (Benford).
_EXPECTED = {d: math.log10(1 + 1 / d) for d in range(1, 10)}


def _first_digit_counts(values: pl.Series) -> dict[int, int]:
    v = values.abs().drop_nulls()
    v = v.filter(v >= 1).cast(pl.Float64)
    if v.len() == 0:
        return {d: 0 for d in range(1, 10)}
    counts = {d: 0 for d in range(1, 10)}
    # Leading digit from scientific notation: exact, unlike log10 (log10(1000) may be 2.999…).
    for x in v.to_list():
        counts[int(f"{x:e}"[0])] += 1
    return counts


@register("benford", roles=REQUIRED_ROLES)
def benford(df: pl.DataFrame, roles: dict, params: dict) -> list[Finding]:
    """Compare observed first-digit distribution to Benford; flag via MAD.

    params:
        mad_threshold: Mean Absolute Deviation above which we flag (default 0.015).
    """
    threshold = params.get("mad_threshold", 0.015)
    counts = _first_digit_counts(df.get_column(roles["amount"]))
    total = sum(counts.values())
    if total == 0:
        return []

    observed = {d: counts[d] / total for d in range(1, 10)}
    mad = sum(abs(observed[d] - _EXPECTED[d]) for d in range(1, 10)) / 9
    sev = Severity.WARNING if mad > threshold else Severity.INFO
    return [
        Finding(
            severity=sev,
            summary=f"Benford MAD={mad:.4f} (threshold {threshold}) over {total} values",
            data={"mad": mad, "observed": observed, "expected": _EXPECTED},
        )
    ]
