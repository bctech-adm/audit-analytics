"""Fixed assets: recalculate straight-line depreciation and compare with the register.

D1 fixed-asset cycle. df = fixed-asset register (template `fixed-asset-register`), roles id,
date (acquisition), amount (cost), life_months + optional residual, method, depreciation (charge
for the period), accum (accumulated depreciation at the balance date, or at disposal),
disposal_date. Pure function. See docs/AUDIT-TESTS.md.
"""

from __future__ import annotations

from audit_engine._types import Finding, Severity
from audit_engine.tests._fa import (
    STRAIGHT_LINE,
    day_before,
    expected_accum,
    latest_date,
    period,
    register_rows,
)
from audit_engine.tests.registry import register

REQUIRED_ROLES = ["id", "date", "amount", "life_months"]


@register("fa_depreciation_recalc", roles=REQUIRED_ROLES)
def fa_depreciation_recalc(df, roles: dict, params: dict) -> list[Finding]:
    """Per asset: expected charge = straight-line accumulated depreciation at as_of (or the
    month before disposal) minus that at the day before period_start; expected accum = the
    former. Life 0 / empty = not depreciated (land). Assets acquired after as_of are left to
    fa_additions_disposals. Methods other than straight line ("Garis Lurus" or empty) are not
    recalculated.

    Findings: one `kind=summary`; `kind=difference` WARNING per asset whose register charge or
    accumulated depreciation differs from the recalculation by more than `tolerance`;
    `kind=not_recalculated` INFO per asset with another method.

    params:
        as_of: balance-sheet date, ISO (default: latest acquisition/disposal date).
        period_start: first day of the period, ISO (default: 1 January of the as_of year).
        tolerance: allowed absolute difference (default 1.0, rounding).
        first_month: "acquisition" (default, depreciated from the acquisition month) or "next".
    """
    rows = register_rows(df, roles)
    if not rows:
        return []
    start, as_of = period(params, latest_date(rows))
    tol = float(params.get("tolerance", 1.0))
    first = str(params.get("first_month", "acquisition"))
    if first not in ("acquisition", "next"):
        raise ValueError(f"first_month must be 'acquisition' or 'next', got {first!r}")
    has_dep, has_acc = roles.get("depreciation") in df.columns, roles.get("accum") in df.columns

    out: list[Finding] = []
    totals = {
        "client_charge": 0.0,
        "expected_charge": 0.0,
        "client_accum": 0.0,
        "expected_accum": 0.0,
    }
    recalculated = fully = 0
    for r in rows:
        if r["date"] > as_of or (r["disposal_date"] is not None and r["disposal_date"] < start):
            continue  # not held in the period: fa_additions_disposals reports it
        if r["method"] not in STRAIGHT_LINE:
            out.append(
                Finding(
                    severity=Severity.INFO,
                    summary=f"Asset {r['id']}: method {r['method']!r} not recalculated",
                    row_refs=[r["ref"]],
                    data={"kind": "not_recalculated", "asset": r["id"], "method": r["method"]},
                )
            )
            continue
        recalculated += 1
        args = (r["amount"], r["residual"], r["date"])
        tail = (r["disposal_date"], r["life"], first)
        acc = expected_accum(*args, as_of, *tail)
        charge = round(acc - expected_accum(*args, day_before(start), *tail), 2)
        if r["life"] > 0 and acc >= round(max(r["amount"] - r["residual"], 0), 2):
            fully += 1
        totals["expected_charge"] += charge
        totals["expected_accum"] += acc
        c_dep = None if r["depreciation"] is None else float(r["depreciation"])
        c_acc = None if r["accum"] is None else float(r["accum"])
        totals["client_charge"] += c_dep or 0.0
        totals["client_accum"] += c_acc or 0.0
        d_dep = None if c_dep is None else round(c_dep - charge, 2)
        d_acc = None if c_acc is None else round(c_acc - acc, 2)
        if not any(d is not None and abs(d) > tol for d in (d_dep, d_acc)):
            continue
        out.append(
            Finding(
                severity=Severity.WARNING,
                summary=(
                    f"Asset {r['id']}: depreciation {c_dep if c_dep is not None else '-'} vs "
                    f"recalculated {charge:,.2f}"
                ),
                row_refs=[r["ref"]],
                data={
                    "kind": "difference",
                    "asset": r["id"],
                    "description": r["description"],
                    "acquisition_date": str(r["date"]),
                    "disposal_date": str(r["disposal_date"]) if r["disposal_date"] else None,
                    "cost": round(r["amount"], 2),
                    "residual": round(r["residual"], 2),
                    "life_months": r["life"],
                    "client_charge": c_dep,
                    "expected_charge": charge,
                    "charge_diff": d_dep,
                    "client_accum": c_acc,
                    "expected_accum": acc,
                    "accum_diff": d_acc,
                },
            )
        )
    diffs = [f for f in out if f.data["kind"] == "difference"]
    summary = Finding(
        severity=Severity.INFO,
        summary=(
            f"Depreciation recalculation {start} to {as_of}: {recalculated} assets, "
            f"{len(diffs)} differences"
        ),
        data={
            "kind": "summary",
            "period_start": str(start),
            "as_of": str(as_of),
            "tolerance": tol,
            "first_month": first,
            "recalculated": recalculated,
            "not_recalculated": len(out) - len(diffs),
            "fully_depreciated": fully,
            "has_client_charge": has_dep,
            "has_client_accum": has_acc,
            **{k: round(v, 2) for k, v in totals.items()},
            "difference_count": len(diffs),
        },
    )
    return [summary, *out]
