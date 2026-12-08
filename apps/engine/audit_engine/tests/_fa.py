"""Fixed-asset register helpers shared by fa_depreciation_recalc and fa_additions_disposals.

Straight-line, whole months: an asset is depreciated from its acquisition month (or the next
month with ``first_month="next"``) up to the month before its disposal month, never past its
useful life or below its residual value. Pure and deterministic.
"""

from __future__ import annotations

from datetime import date

import polars as pl

from audit_engine.tests._util import with_ref

STRAIGHT_LINE = {"", "garis lurus"}  # empty method = straight line


def check_params(p: dict) -> None:
    """Raise ValueError on params no register can satisfy (checked before a run is queued)."""
    if p.get("first_month", "acquisition") not in ("acquisition", "next"):
        raise ValueError(f"first_month must be 'acquisition' or 'next', got {p['first_month']!r}")
    dates = {k: date.fromisoformat(str(p[k])) for k in ("period_start", "as_of") if p.get(k)}
    if len(dates) == 2 and dates["period_start"] > dates["as_of"]:
        raise ValueError(f"period_start {dates['period_start']} is after as_of {dates['as_of']}")


def period(params: dict, latest: date) -> tuple[date, date]:
    """(period_start, as_of). Defaults: as_of = latest date in the register (repeatable),
    period_start = 1 January of the as_of year."""
    as_of = date.fromisoformat(str(params["as_of"])) if params.get("as_of") else latest
    start = (
        date.fromisoformat(str(params["period_start"]))
        if params.get("period_start")
        else date(as_of.year, 1, 1)
    )
    if start > as_of:
        raise ValueError(f"period_start {start} is after as_of {as_of}")
    return start, as_of


def _ym(d: date) -> int:
    return d.year * 12 + d.month - 1


def months_through(acq: date, through: date, disposal: date | None, life: int, first: str) -> int:
    """Months of depreciation charged from acquisition up to and including `through`'s month."""
    begin = _ym(acq) + (1 if first == "next" else 0)
    end = _ym(through)
    if disposal is not None:
        end = min(end, _ym(disposal) - 1)
    return max(0, min(end - begin + 1, life))


def expected_accum(
    cost: float, residual: float, acq: date, through: date,
    disposal: date | None, life: int, first: str,
) -> float:  # fmt: skip
    """Straight-line accumulated depreciation at `through` (0 when life <= 0, e.g. land)."""
    base = max(cost - residual, 0.0)
    if life <= 0 or base == 0:
        return 0.0
    m = months_through(acq, through, disposal, life, first)
    return round(base if m >= life else base * m / life, 2)


def register_rows(df: pl.DataFrame, roles: dict) -> list[dict]:
    """Register rows with a cost and an acquisition date, optional roles filled with None."""
    opt = [
        "description", "life_months", "residual", "method", "depreciation", "accum",
        "disposal_date", "proceeds", "gain_loss",
    ]  # fmt: skip
    dates = [roles[r] for r in ("date", "disposal_date") if roles.get(r) in df.columns]
    reg = with_ref(df).filter(
        pl.col(roles["amount"]).is_not_null() & pl.col(roles["date"]).is_not_null()
    )
    reg = reg.with_columns([pl.col(c).cast(pl.Date) for c in dates])
    cols = {"ref": "__ref", "id": roles["id"], "date": roles["date"], "amount": roles["amount"]}
    cols |= {r: roles[r] for r in opt if roles.get(r) in df.columns}
    out = []
    for rec in reg.select(list(cols.values())).iter_rows():
        row = dict.fromkeys(opt) | dict(zip(cols, rec, strict=True))
        row["id"] = "" if row["id"] is None else str(row["id"]).strip()
        row["amount"] = float(row["amount"])
        row["life"] = int(row["life_months"] or 0)
        row["residual"] = float(row["residual"] or 0)
        row["method"] = "" if row["method"] is None else str(row["method"]).strip().lower()
        out.append(row)
    return out


def latest_date(rows: list[dict]) -> date:
    return max(d for r in rows for d in (r["date"], r["disposal_date"]) if d is not None)
