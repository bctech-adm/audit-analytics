"""Materiality calculator (C2, SA 320). Pure.

Benchmarks come from the TB closing balances (unadjusted = planning basis) through the
confirmed FS-line map. Balance convention: debit (+), credit (-); benchmarks are shown as
positive amounts in their natural sign (revenue = credit balance). A pre-closing TB still holds
the P&L accounts, so equity includes the current-year profit. Sums are done in whole cents.

OM = benchmark x pct %, PM = OM x pm_pct %, clearly trivial = OM x trivial_pct %.
"""

from __future__ import annotations

from audit_engine.adjustments import _cents
from audit_engine.mapping.fs_lines import FS_LINES

PL_SECTION = "Laba rugi"
ASSET_SECTIONS = ("Aset lancar", "Aset tidak lancar")
EQUITY_SECTION = "Ekuitas"
TAX_LINE = "beban_pajak"
# benchmark -> (label, typical OM % range). Guidance only: the auditor's rationale decides.
BENCHMARKS: dict[str, tuple[str, tuple[float, float]]] = {
    "revenue": ("Pendapatan", (0.5, 1.0)),
    "total_assets": ("Total aset", (1.0, 2.0)),
    "profit_before_tax": ("Laba sebelum pajak", (5.0, 10.0)),
    "equity": ("Ekuitas", (1.0, 5.0)),
}  # fmt: skip
PM_RANGE = (50.0, 75.0)
TRIVIAL_RANGE = (0.0, 5.0)


def benchmarks(tb: list[dict], fs_map: dict[str, str]) -> dict:
    """tb: [{account, closing}]; fs_map: confirmed {account: fs_line_code}.

    Returns {values: {benchmark: amount}, unmapped_accounts: [account]} (unmapped accounts with
    a non-zero balance are left out of every benchmark)."""
    by_section: dict[str, int] = {}
    revenue = tax = 0
    unmapped = []
    for r in tb:
        cents = _cents(r.get("closing"))
        code = fs_map.get(r["account"])
        if code not in FS_LINES:
            if cents:
                unmapped.append(r["account"])
            continue
        section = FS_LINES[code][1]
        by_section[section] = by_section.get(section, 0) + cents
        if code == "pendapatan":
            revenue += cents
        elif code == TAX_LINE:
            tax += cents
    pl = by_section.get(PL_SECTION, 0)
    values = {
        "revenue": -revenue,
        "total_assets": sum(by_section.get(s, 0) for s in ASSET_SECTIONS),
        "profit_before_tax": -(pl - tax),
        "equity": -(by_section.get(EQUITY_SECTION, 0) + pl),
    }
    return {"values": {k: v / 100 for k, v in values.items()},
            "unmapped_accounts": sorted(unmapped)}  # fmt: skip


def calculate(values: dict[str, float], params: dict) -> dict:
    """values: benchmarks()["values"]; params: {benchmark, pct, pm_pct, trivial_pct}.

    Returns {benchmark, basis, pct, pm_pct, trivial_pct, om, pm, trivial, outside_typical: [..]}.
    Raises ValueError for an unknown benchmark, percentages out of range, or a basis <= 0.
    """
    b = params["benchmark"]
    if b not in BENCHMARKS:
        raise ValueError(f"benchmark harus salah satu dari {list(BENCHMARKS)}")
    pct, pm_pct, trivial_pct = (float(params[k]) for k in ("pct", "pm_pct", "trivial_pct"))
    if not 0 < pct <= 100 or not 0 < pm_pct <= 100 or not 0 <= trivial_pct <= 100:
        raise ValueError("0 < pct <= 100, 0 < pm_pct <= 100, 0 <= trivial_pct <= 100")
    basis = _cents(values[b])
    if basis <= 0:
        raise ValueError(f"benchmark {BENCHMARKS[b][0]} bernilai nol atau negatif")
    om = round(basis * pct / 100)
    outside = [name for name, v, (lo, hi) in (
        ("pct", pct, BENCHMARKS[b][1]), ("pm_pct", pm_pct, PM_RANGE),
        ("trivial_pct", trivial_pct, TRIVIAL_RANGE)) if not lo <= v <= hi]  # fmt: skip
    return {
        "benchmark": b,
        "basis": basis / 100,
        "pct": pct,
        "pm_pct": pm_pct,
        "trivial_pct": trivial_pct,
        "om": om / 100,
        "pm": round(om * pm_pct / 100) / 100,
        "trivial": round(om * trivial_pct / 100) / 100,
        "outside_typical": outside,
    }
