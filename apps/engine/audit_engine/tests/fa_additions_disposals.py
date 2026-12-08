"""Fixed assets: cost roll-forward, additions to vouch, disposals and register anomalies.

D1 fixed-asset cycle. df = fixed-asset register (template `fixed-asset-register`), roles id,
date (acquisition), amount (cost) + optional disposal_date, proceeds, gain_loss, accum,
life_months, residual. Pure function. See docs/AUDIT-TESTS.md.
"""

from __future__ import annotations

from audit_engine._types import Finding, Severity
from audit_engine.tests._fa import (
    check_params,
    expected_accum,
    latest_date,
    period,
    register_rows,
)
from audit_engine.tests.registry import register

REQUIRED_ROLES = ["id", "date", "amount"]


def _row(r: dict) -> dict:
    return {
        "asset": r["id"],
        "description": r["description"],
        "acquisition_date": str(r["date"]),
        "disposal_date": str(r["disposal_date"]) if r["disposal_date"] else None,
        "cost": round(r["amount"], 2),
    }


@register("fa_additions_disposals", roles=REQUIRED_ROLES)
def fa_additions_disposals(df, roles: dict, params: dict) -> list[Finding]:
    """Cost roll-forward over [period_start, as_of]: opening (acquired before period_start, not
    disposed before it) + additions (acquired in the period) - disposals (disposed in the period)
    = closing.

    Findings: one `kind=summary` (roll-forward); `kind=addition` per addition, WARNING
    (`basis=vouch`) when cost >= `threshold`, else INFO (`below_threshold`); `kind=disposal` per
    disposal with recalculated gain/(loss) = proceeds - (cost - accumulated depreciation at
    disposal; the register's when given, else straight-line), WARNING when the register's
    gain/(loss) differs by more than `tolerance`, else INFO; `kind=anomaly` WARNING per asset
    acquired after as_of (`acquired_after_as_of`), disposed before acquisition
    (`disposal_before_acquisition`), disposed after as_of (`disposed_after_as_of`) or with
    proceeds but no disposal date (`proceeds_without_disposal`); INFO when disposed before the
    period and still listed (`disposed_before_period`).

    params:
        as_of / period_start: as in fa_depreciation_recalc.
        threshold: cost from which an addition is listed for vouching (default 0 = all).
        tolerance: allowed gain/(loss) difference (default 1.0).
        first_month: depreciation convention for the straight-line fallback (as in
            fa_depreciation_recalc).
    """
    check_params(params)
    rows = register_rows(df, roles)
    if not rows:
        return []
    start, as_of = period(params, latest_date(rows))
    threshold = float(params.get("threshold", 0))
    tol = float(params.get("tolerance", 1.0))
    first = str(params.get("first_month", "acquisition"))

    opening = additions = disposals = 0.0
    n_open = n_add = n_disp = 0
    out: list[Finding] = []

    def anomaly(r: dict, basis: str, severity=Severity.WARNING) -> None:
        out.append(
            Finding(
                severity=severity,
                summary=f"Asset {r['id']}: {basis.replace('_', ' ')}",
                row_refs=[r["ref"]],
                data={"kind": "anomaly", "basis": basis, **_row(r)},
            )
        )

    for r in rows:
        acq, disp, cost = r["date"], r["disposal_date"], r["amount"]
        if r["proceeds"] and disp is None:
            anomaly(r, "proceeds_without_disposal")
        if disp is not None and disp < acq:
            anomaly(r, "disposal_before_acquisition")
            continue
        if acq > as_of:
            anomaly(r, "acquired_after_as_of")
            continue
        if disp is not None and disp < start:
            anomaly(r, "disposed_before_period", Severity.INFO)
            continue
        if disp is not None and disp > as_of:
            anomaly(r, "disposed_after_as_of")
            disp = None  # still held at as_of
        if acq < start:
            opening += cost
            n_open += 1
        else:
            additions += cost
            n_add += 1
            vouch = cost >= threshold
            out.append(
                Finding(
                    severity=Severity.WARNING if vouch else Severity.INFO,
                    summary=f"Addition {r['id']} {acq}: {cost:,.2f}",
                    row_refs=[r["ref"]],
                    data={
                        "kind": "addition",
                        "basis": "vouch" if vouch else "below_threshold",
                        **_row(r),
                    },
                )
            )
        if disp is None:
            continue
        disposals += cost
        n_disp += 1
        if r["accum"] is not None:
            acc, acc_src = float(r["accum"]), "register"
        else:
            args = (cost, r["residual"], acq, disp, disp, r["life"], first)
            acc, acc_src = expected_accum(*args), "recalculated"
        proceeds = float(r["proceeds"] or 0)
        gain = round(proceeds - (cost - acc), 2)
        client = None if r["gain_loss"] is None else round(float(r["gain_loss"]), 2)
        diff = None if client is None else round(client - gain, 2)
        out.append(
            Finding(
                severity=Severity.WARNING
                if diff is not None and abs(diff) > tol
                else Severity.INFO,
                summary=f"Disposal {r['id']} {disp}: gain/(loss) {gain:,.2f}",
                row_refs=[r["ref"]],
                data={
                    "kind": "disposal",
                    **_row(r),
                    "accum_at_disposal": round(acc, 2),
                    "accum_source": acc_src,
                    "nbv": round(cost - acc, 2),
                    "proceeds": round(proceeds, 2),
                    "expected_gain_loss": gain,
                    "client_gain_loss": client,
                    "gain_loss_diff": diff,
                },
            )
        )
    closing = opening + additions - disposals
    flagged = sum(1 for f in out if f.severity == Severity.WARNING)
    summary = Finding(
        severity=Severity.INFO,
        summary=(
            f"Fixed-asset cost {start} to {as_of}: opening {opening:,.2f} + additions "
            f"{additions:,.2f} - disposals {disposals:,.2f} = closing {closing:,.2f}"
        ),
        data={
            "kind": "summary",
            "period_start": str(start),
            "as_of": str(as_of),
            "threshold": threshold,
            "tolerance": tol,
            "opening_count": n_open,
            "opening_cost": round(opening, 2),
            "additions_count": n_add,
            "additions_cost": round(additions, 2),
            "disposals_count": n_disp,
            "disposals_cost": round(disposals, 2),
            "closing_count": n_open + n_add - n_disp,
            "closing_cost": round(closing, 2),
            "flagged_count": flagged,
        },
    )
    return [summary, *out]
