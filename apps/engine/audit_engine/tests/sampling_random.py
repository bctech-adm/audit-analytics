"""Random sample of N records. See docs/AUDIT-TESTS.md."""

from __future__ import annotations

import random

import polars as pl

from audit_engine._types import Finding, Severity
from audit_engine.tests._util import refs
from audit_engine.tests.registry import register

REQUIRED_ROLES: list[str] = []


@register("sampling_random", roles=REQUIRED_ROLES)
def sampling_random(df: pl.DataFrame, roles: dict, params: dict) -> list[Finding]:
    """Simple random sample without replacement.

    params:
        n: sample size (default 25, capped at population).
        seed: RNG seed (default 42).
    """
    all_refs = refs(df)
    if not all_refs:
        return []
    n = min(int(params.get("n", 25)), len(all_refs))
    seed = int(params.get("seed", 42))
    picked = sorted(random.Random(seed).sample(all_refs, n))
    return [
        Finding(
            severity=Severity.INFO,
            summary=f"Random sample of {n} from {len(all_refs)} records (seed {seed})",
            row_refs=picked,
            data={"seed": seed, "n": n, "population": len(all_refs)},
        )
    ]
