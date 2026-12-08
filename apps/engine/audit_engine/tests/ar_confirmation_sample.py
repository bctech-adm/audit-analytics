"""AR confirmation selection: key customers + monetary-unit sample of the rest.

D1 AR cycle, on template `ar-open-items` (net balance per customer). Pure function.
See docs/AUDIT-TESTS.md.
"""

from __future__ import annotations

import random

import polars as pl

from audit_engine._types import Finding, Severity
from audit_engine.tests._util import with_ref
from audit_engine.tests.registry import register

REQUIRED_ROLES = ["party", "amount"]
EPS = 0.005


@register("ar_confirmation_sample", roles=REQUIRED_ROLES)
def ar_confirmation_sample(df: pl.DataFrame, roles: dict, params: dict) -> list[Finding]:
    """Net the open items per customer, then select customers to confirm:
    - key items: every customer with balance >= key_threshold (when given);
    - the rest of the debit balances: systematic MUS, interval = remaining total / n,
      random start from `seed`, customers ordered by code (repeatable).
    Credit and zero balances are never sampled; credit balances are listed in the summary.

    Findings: one `kind=summary` + one `kind=selected` per selected customer
    (row_refs = that customer's open items, reason key|mus).

    params:
        key_threshold: balance from which a customer is always selected (default: none).
        n: MUS sample size over the non-key balances (default 25).
        seed: RNG seed for the random start (default 42).
    """
    pc, ac = roles["party"], roles["amount"]
    nc = roles.get("party_name")
    d = with_ref(df).filter(pl.col(pc).is_not_null() & pl.col(ac).is_not_null())
    if d.height == 0:
        return []
    d = d.with_columns(pl.col(pc).cast(pl.Utf8).str.strip_chars().alias("__party"))
    per = (
        d.group_by("__party")
        .agg(
            pl.col(ac).cast(pl.Float64).sum().round(2).alias("balance"),
            pl.col("__ref").sort().alias("refs"),
            (pl.col(nc).drop_nulls().first() if nc else pl.lit(None, pl.Utf8)).alias("name"),
        )
        .sort("__party")
    )
    key_threshold = float(params["key_threshold"]) if params.get("key_threshold") else None
    n = max(int(params.get("n", 25)), 1)
    seed = int(params.get("seed", 42))

    rows = per.to_dicts()
    debit = [r for r in rows if r["balance"] > EPS]
    credit = [r for r in rows if r["balance"] < -EPS]
    key = [r for r in debit if key_threshold is not None and r["balance"] >= key_threshold]
    rest = [r for r in debit if key_threshold is None or r["balance"] < key_threshold]
    rest_total = sum(r["balance"] for r in rest)

    picked: list[tuple[dict, str]] = [(r, "key") for r in key]
    interval = rest_total / n if rest_total > 0 else 0.0
    if interval > 0:
        point = random.Random(seed).uniform(0, interval)
        cum = 0.0
        for r in rest:
            cum += r["balance"]
            if point < cum:
                picked.append((r, "mus"))
                while point < cum:
                    point += interval
    picked.sort(key=lambda x: x[0]["__party"])

    population = sum(r["balance"] for r in debit)
    sel_total = sum(r["balance"] for r, _ in picked)
    out = [
        Finding(
            severity=Severity.INFO,
            summary=(
                f"Confirmation selection: {len(picked)} of {len(debit)} customers, "
                f"{round(sel_total, 2):,.2f} of {round(population, 2):,.2f}"
            ),
            data={
                "kind": "summary",
                "population_count": len(debit),
                "population_total": round(population, 2),
                "key_threshold": key_threshold,
                "key_count": len(key),
                "key_total": round(sum(r["balance"] for r in key), 2),
                "mus_n": n,
                "mus_interval": round(interval, 2),
                "seed": seed,
                "selected_count": len(picked),
                "selected_total": round(sel_total, 2),
                "coverage_pct": round(sel_total / population * 100, 2) if population else 0.0,
                "credit_count": len(credit),
                "credit_total": round(sum(r["balance"] for r in credit), 2),
                "credit_customers": [r["__party"] for r in credit][:100],
            },
        )
    ]
    for r, reason in picked:
        out.append(
            Finding(
                severity=Severity.INFO,
                summary=f"Confirm {r['__party']}: {r['balance']:,.2f} ({reason})",
                row_refs=[int(x) for x in r["refs"]],
                data={
                    "kind": "selected",
                    "customer": r["__party"],
                    "customer_name": r["name"],
                    "balance": r["balance"],
                    "item_count": len(r["refs"]),
                    "reason": reason,
                },
            )
        )
    return out
