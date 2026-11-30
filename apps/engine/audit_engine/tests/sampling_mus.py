"""Monetary Unit Sampling (value-weighted). See docs/AUDIT-TESTS.md."""

from __future__ import annotations

import random

import polars as pl

from audit_engine._types import Finding, Severity
from audit_engine.tests._util import with_ref
from audit_engine.tests.registry import register

REQUIRED_ROLES = ["amount"]


@register("sampling_mus", roles=REQUIRED_ROLES)
def sampling_mus(df: pl.DataFrame, roles: dict, params: dict) -> list[Finding]:
    """Systematic sampling over cumulative absolute value with a random start.

    params:
        n: target sample size (default 25); interval = total / n unless given.
        interval: explicit sampling interval (overrides n).
        seed: RNG seed for the random start (default 42).
    Items with |amount| >= interval are always selected (high-value items).
    """
    col = roles["amount"]
    d = with_ref(df).filter(pl.col(col).is_not_null())
    vals = [abs(float(v)) for v in d[col].to_list()]
    refs = [int(r) for r in d["__ref"].to_list()]
    total = sum(vals)
    if total <= 0:
        return []
    seed = int(params.get("seed", 42))
    n = int(params.get("n", 25))
    interval = float(params["interval"]) if params.get("interval") else total / max(n, 1)
    start = random.Random(seed).uniform(0, interval)

    selected: list[int] = []
    high_value = 0
    cum = 0.0
    point = start
    for ref, v in zip(refs, vals, strict=True):
        cum += v
        if v == 0 or point >= cum:
            continue
        selected.append(ref)
        if v >= interval:
            high_value += 1
        while point < cum:
            point += interval
    return [
        Finding(
            severity=Severity.INFO,
            summary=f"MUS sample of {len(selected)} items (interval {interval:.2f}, seed {seed})",
            row_refs=sorted(selected),
            data={
                "seed": seed,
                "interval": interval,
                "start": start,
                "n_requested": n,
                "n_selected": len(selected),
                "population_value": total,
                "population": len(refs),
                "high_value_items": high_value,
            },
        )
    ]
