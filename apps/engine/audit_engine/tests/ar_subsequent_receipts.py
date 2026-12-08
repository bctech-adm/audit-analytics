"""AR subsequent receipts: open invoices at the balance-sheet date vs cash received after it.

D1 AR cycle. df = AR open items (template `ar-open-items`), auxiliary dataset "receipts"
(template `cash-receipts`, roles date, id, party, amount, optional invoice_id). Pure function.
See docs/AUDIT-TESTS.md.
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


@register("ar_subsequent_receipts", roles=REQUIRED_ROLES, datasets=["receipts"])
def ar_subsequent_receipts(df: pl.DataFrame, roles: dict, params: dict) -> list[Finding]:
    """Allocate receipts dated in (as_of, window_end] to open invoices, deterministically:
    1. a receipt naming an open invoice of the same customer pays that invoice first;
    2. the rest (no / unknown invoice, or excess) pays the customer's oldest open invoices
       (invoice date, then invoice no). Receipts are processed by (date, receipt no, row).
    Invoices with amount <= 0 (credit notes, advances) are not allocated, only counted.

    Findings: one `kind=summary`; one `kind=uncollected` WARNING per invoice not fully paid
    in the window; one `kind=unapplied` per customer with cash left over (WARNING when the
    customer has no open invoice at all: possible unrecorded receivable / cut-off; else INFO).

    params:
        as_of: balance-sheet date, ISO (default: latest invoice date, so runs are repeatable).
        window_days: days after as_of that count as subsequent (default 60).
        window_end: ISO date, overrides window_days.
    """
    rdf, rroles = params["_datasets"]["receipts"]
    idc, pc, dc, ac = roles["id"], roles["party"], roles["date"], roles["amount"]
    ar = with_ref(df).filter(pl.col(ac).is_not_null() & pl.col(dc).is_not_null())
    ar = ar.with_columns(pl.col(dc).cast(pl.Date))
    if ar.height == 0:
        return []
    as_of = date.fromisoformat(str(params["as_of"])) if params.get("as_of") else ar[dc].max()
    if params.get("window_end"):
        end = date.fromisoformat(str(params["window_end"]))
    else:
        end = as_of + timedelta(days=int(params.get("window_days", 60)))

    # open invoices: [ref, invoice, customer, invoice_date, amount, collected]
    items: dict[str, list[list]] = {}
    by_invoice: dict[tuple[str, str], list] = {}
    credit_count, credit_total = 0, 0.0
    for ref, inv, cust, d, amt in zip(
        ar["__ref"].to_list(), ar[idc].to_list(), ar[pc].to_list(), ar[dc].to_list(),
        ar[ac].to_list(), strict=True,
    ):  # fmt: skip
        amt = float(amt)
        if amt <= EPS:
            credit_count += 1
            credit_total += amt
            continue
        row = [int(ref), _key(inv), _key(cust), d, amt, 0.0]
        items.setdefault(row[2], []).append(row)
        by_invoice[(row[2], row[1])] = row
    for rows in items.values():
        rows.sort(key=lambda r: (r[3], r[1], r[0]))

    rd, rid, rp, ra = rroles["date"], rroles["id"], rroles["party"], rroles["amount"]
    ri = rroles.get("invoice_id")
    rc = with_ref(rdf).filter(pl.col(ra).is_not_null() & pl.col(rd).is_not_null())
    rc = rc.with_columns(pl.col(rd).cast(pl.Date))
    receipts = sorted(
        zip(
            rc[rd].to_list(), [_key(v) for v in rc[rid].to_list()], rc["__ref"].to_list(),
            [_key(v) for v in rc[rp].to_list()],
            [_key(v) for v in rc[ri].to_list()] if ri else [""] * rc.height,
            [float(v) for v in rc[ra].to_list()], strict=True,
        )
    )  # fmt: skip
    in_window = [r for r in receipts if as_of < r[0] <= end]
    before = sum(1 for r in receipts if r[0] <= as_of)
    after = len(receipts) - len(in_window) - before

    pool: dict[str, list] = {}  # customer -> [amount left, receipt nos]
    for _, rno, _, cust, inv, amt in in_window:
        left = amt
        target = by_invoice.get((cust, inv)) if inv else None
        if target:
            pay = min(left, target[4] - target[5])
            target[5] += pay
            left -= pay
        p = pool.setdefault(cust, [0.0, set()])
        p[0] += left
        p[1].add(rno)
    for cust, p in pool.items():
        for row in items.get(cust, []):
            if p[0] <= EPS:
                break
            pay = min(p[0], row[4] - row[5])
            row[5] += pay
            p[0] -= pay

    out: list[Finding] = []
    open_total = sum(r[4] for rows in items.values() for r in rows)
    collected = sum(r[5] for rows in items.values() for r in rows)
    uncollected = [r for rows in items.values() for r in rows if r[4] - r[5] > EPS]
    uncollected.sort(key=lambda r: (r[2], r[3], r[1], r[0]))
    unapplied = {c: p for c, p in sorted(pool.items()) if p[0] > EPS}
    out.append(
        Finding(
            severity=Severity.INFO,
            summary=(
                f"Subsequent receipts {as_of} to {end}: {round(collected, 2):,.2f} of "
                f"{round(open_total, 2):,.2f} collected"
            ),
            data={
                "kind": "summary",
                "as_of": str(as_of),
                "window_end": str(end),
                "open_count": sum(len(v) for v in items.values()),
                "open_total": round(open_total, 2),
                "collected_total": round(collected, 2),
                "coverage_pct": round(collected / open_total * 100, 2) if open_total else 0.0,
                "uncollected_count": len(uncollected),
                "uncollected_total": round(sum(r[4] - r[5] for r in uncollected), 2),
                "credit_items": credit_count,
                "credit_total": round(credit_total, 2),
                "receipts_in_window": len(in_window),
                "receipts_in_window_total": round(sum(r[5] for r in in_window), 2),
                "receipts_before_as_of": before,
                "receipts_after_window": after,
                "unapplied_total": round(sum(p[0] for p in unapplied.values()), 2),
            },
        )
    )
    for ref, inv, cust, d, amt, got in uncollected:
        out.append(
            Finding(
                severity=Severity.WARNING,
                summary=f"Invoice {inv} ({cust}): {round(amt - got, 2):,.2f} not collected",
                row_refs=[ref],
                data={
                    "kind": "uncollected",
                    "invoice": inv,
                    "customer": cust,
                    "invoice_date": str(d),
                    "amount": round(amt, 2),
                    "collected": round(got, 2),
                    "remaining": round(amt - got, 2),
                    "status": "partial" if got > EPS else "none",
                },
            )
        )
    for cust, (left, nos) in unapplied.items():
        known = cust in items
        out.append(
            Finding(
                severity=Severity.INFO if known else Severity.WARNING,
                summary=(
                    f"Customer {cust}: {round(left, 2):,.2f} received beyond open invoices"
                    if known
                    else f"Customer {cust}: {round(left, 2):,.2f} received, no open invoice"
                ),
                data={
                    "kind": "unapplied",
                    "customer": cust,
                    "amount": round(left, 2),
                    "customer_in_ar": known,
                    "receipt_nos": sorted(nos)[:100],
                },
            )
        )
    return out
