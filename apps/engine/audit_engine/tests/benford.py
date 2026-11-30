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
    exp = v.log10().floor()
    first = (v / (pl.lit(10.0) ** exp)).floor().cast(pl.Int8)
    counts = {d: 0 for d in range(1, 10)}
    vc = first.value_counts()  # columns: [<value>, "count"]
    digits = vc.to_series(0).to_list()
    freqs = vc.to_series(1).to_list()
    for d, c in zip(digits, freqs):
        if d is not None and 1 <= int(d) <= 9:
            counts[int(d)] = int(c)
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
