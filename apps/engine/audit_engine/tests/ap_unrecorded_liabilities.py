"""AP search for unrecorded liabilities: payments after the balance-sheet date vs open AP.

D1 AP cycle. df = AP open items (template `ap-open-items`), auxiliary dataset "payments"
(template `cash-disbursements`, roles date, id, party, amount, optional invoice_id and
invoice_date). Pure function. See docs/AUDIT-TESTS.md.
"""

from __future__ import annotations

from datetime import date, timedelta

import polars as pl

from audit_engine._types import Finding, Severity
from audit_engine.tests._util import with_ref
from audit_engine.tests.registry import register

REQUIRED_ROLES = ["id", "party", "date", "amount"]
EPS = 0.005


def _key(v) -> str:
    return "" if v is None else str(v).strip()


def check_params(p: dict) -> None:
    """Raise ValueError on a search window that cannot be valid (checked before a run is queued)."""
    if p.get("window_days") is not None and int(p["window_days"]) <= 0:
        raise ValueError(f"window_days must be > 0, got {p['window_days']}")
    if (
        p.get("as_of")
        and p.get("window_end")
        and date.fromisoformat(str(p["window_end"])) <= date.fromisoformat(str(p["as_of"]))
    ):
        raise ValueError(f"window end {p['window_end']} must be after as_of {p['as_of']}")


@register("ap_unrecorded_liabilities", roles=REQUIRED_ROLES, datasets=["payments"])
def ap_unrecorded_liabilities(df: pl.DataFrame, roles: dict, params: dict) -> list[Finding]:
    """Match payments dated in (as_of, window_end] to the open AP, deterministically:
    1. a payment naming an invoice pays only that open invoice of the same supplier; the
       rest of it (or all of it, when the invoice is not in the open AP) stays unmatched;
    2. then payments without an invoice pay the supplier's oldest open invoices
       (invoice date, then invoice no), except payments whose invoice date is after as_of
       (next-period liability). Payment rows are processed by (date, payment no, row).
    Invoices with amount <= 0 (debit notes, advances) are not matched, only counted.

    Findings: one `kind=summary`; one `kind=unmatched` per payment row with an unmatched
    part (a possible unrecorded liability). Severity by `basis`:
      invoice_before_as_of  WARNING  supporting invoice/receipt dated on or before as_of
      invoice_after_as_of   INFO     dated after as_of: liability of the next period
      inspect               WARNING  no invoice date, unmatched part >= threshold
      below_threshold       INFO     no invoice date, unmatched part < threshold

    params:
        as_of: balance-sheet date, ISO (default: latest invoice date, so runs are repeatable).
        window_days: days after as_of that count as subsequent (default 60).
        window_end: ISO date, overrides window_days. The window must end after as_of.
        threshold: inspection threshold for payments without an invoice date (default 0).
    """
    pdf, proles = params["_datasets"]["payments"]
    idc, pc, dc, ac = roles["id"], roles["party"], roles["date"], roles["amount"]
    ap = with_ref(df).filter(pl.col(ac).is_not_null() & pl.col(dc).is_not_null())
    ap = ap.with_columns(pl.col(dc).cast(pl.Date))
    if ap.height == 0:
        return []
    as_of = date.fromisoformat(str(params["as_of"])) if params.get("as_of") else ap[dc].max()
    if params.get("window_end"):
        end = date.fromisoformat(str(params["window_end"]))
    else:
        end = as_of + timedelta(days=int(params.get("window_days", 60)))
    if end <= as_of:  # an empty window would read as a clean search
        raise ValueError(f"window end {end} must be after as_of {as_of}")
    threshold = float(params.get("threshold", 0))

    # open invoices: [ref, invoice, supplier, invoice_date, amount, paid]
    items: dict[str, list[list]] = {}
    by_invoice: dict[tuple[str, str], list[list]] = {}  # invoice no may repeat
    debit_count, debit_total = 0, 0.0
    for ref, inv, sup, d, amt in zip(
        ap["__ref"].to_list(), ap[idc].to_list(), ap[pc].to_list(), ap[dc].to_list(),
        ap[ac].to_list(), strict=True,
    ):  # fmt: skip
        amt = float(amt)
        if amt <= EPS:
            debit_count += 1
            debit_total += amt
            continue
        row = [int(ref), _key(inv), _key(sup), d, amt, 0.0]
        items.setdefault(row[2], []).append(row)
        by_invoice.setdefault((row[2], row[1]), []).append(row)
    for rows in [*items.values(), *by_invoice.values()]:
        rows.sort(key=lambda r: (r[3], r[1], r[0]))

    pd_, pid, pp, pa = proles["date"], proles["id"], proles["party"], proles["amount"]
    pi, pidt = proles.get("invoice_id"), proles.get("invoice_date")
    pm = with_ref(pdf).filter(pl.col(pa).is_not_null() & pl.col(pd_).is_not_null())
    pm = pm.with_columns(pl.col(pd_).cast(pl.Date))
    if pidt:
        pm = pm.with_columns(pl.col(pidt).cast(pl.Date))
    n = pm.height
    # payment: [date, payment no, row, supplier, invoice, invoice date, amount, matched]
    payments = sorted(
        [list(p) + [0.0] for p in zip(
            pm[pd_].to_list(), [_key(v) for v in pm[pid].to_list()], pm["__ref"].to_list(),
            [_key(v) for v in pm[pp].to_list()],
            [_key(v) for v in pm[pi].to_list()] if pi else [""] * n,
            pm[pidt].to_list() if pidt else [None] * n,
            [float(v) for v in pm[pa].to_list()], strict=True,
        )]
    )  # fmt: skip
    in_window = [p for p in payments if as_of < p[0] <= end]
    before = sum(1 for p in payments if p[0] <= as_of)
    after = len(payments) - len(in_window) - before

    for p in in_window:  # pass 1: payments naming an invoice (its rows oldest first)
        for row in by_invoice.get((p[3], p[4]), []) if p[4] else []:
            pay = min(p[6] - p[7], row[4] - row[5])
            row[5] += pay
            p[7] += pay
    for p in in_window:  # pass 2: oldest open invoices of the supplier
        if p[4] or (p[5] is not None and p[5] > as_of):  # next-period support: never AP
            continue
        for row in items.get(p[3], []):
            if p[6] - p[7] <= EPS:
                break
            pay = min(p[6] - p[7], row[4] - row[5])
            row[5] += pay
            p[7] += pay

    unmatched = []
    for d, pno, ref, sup, inv, idate, amt, got in in_window:
        left = amt - got
        if left <= EPS:
            continue
        if idate is not None:
            basis = "invoice_before_as_of" if idate <= as_of else "invoice_after_as_of"
        else:
            basis = "inspect" if left >= threshold else "below_threshold"
        unmatched.append((d, pno, int(ref), sup, inv, idate, amt, got, left, basis))
    warn = {"invoice_before_as_of", "inspect"}

    open_total = sum(r[4] for rows in items.values() for r in rows)
    paid_total = sum(r[5] for rows in items.values() for r in rows)
    unpaid = [r for rows in items.values() for r in rows if r[4] - r[5] > EPS]
    flagged = [u for u in unmatched if u[9] in warn]
    n_payments = len({(p[3], p[1]) for p in in_window})
    out: list[Finding] = [
        Finding(
            severity=Severity.INFO,
            summary=(
                f"Unrecorded liabilities search {as_of} to {end}: {n_payments} payments, "
                f"{round(sum(u[8] for u in unmatched), 2):,.2f} not in open AP, "
                f"{len(flagged)} to follow up"
            ),
            data={
                "kind": "summary",
                "as_of": str(as_of),
                "window_end": str(end),
                "threshold": threshold,
                "open_count": sum(len(v) for v in items.values()),
                "open_total": round(open_total, 2),
                "paid_total": round(paid_total, 2),
                "unpaid_count": len(unpaid),
                "unpaid_total": round(sum(r[4] - r[5] for r in unpaid), 2),
                "debit_items": debit_count,
                "debit_total": round(debit_total, 2),
                "payments_in_window": n_payments,
                "rows_in_window": len(in_window),
                "rows_in_window_total": round(sum(p[6] for p in in_window), 2),
                "rows_before_as_of": before,
                "rows_after_window": after,
                "unmatched_count": len(unmatched),
                "unmatched_total": round(sum(u[8] for u in unmatched), 2),
                "flagged_count": len(flagged),
                "flagged_total": round(sum(u[8] for u in flagged), 2),
            },
        )
    ]
    for d, pno, ref, sup, inv, idate, amt, got, left, basis in unmatched:
        out.append(
            Finding(
                severity=Severity.WARNING if basis in warn else Severity.INFO,
                summary=f"Payment {pno} ({sup}) {d}: {round(left, 2):,.2f} not in open AP",
                data={
                    "kind": "unmatched",
                    "payment_no": pno,
                    "payment_row": ref,
                    "payment_date": str(d),
                    "supplier": sup,
                    "invoice": inv,
                    "invoice_date": str(idate) if idate is not None else None,
                    "amount": round(amt, 2),
                    "matched": round(got, 2),
                    "unmatched": round(left, 2),
                    "supplier_in_ap": sup in items,
                    "basis": basis,
                },
            )
        )
    return out
