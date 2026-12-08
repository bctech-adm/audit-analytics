"""Audit adjustments (AJE / RJE / PAJE) and the adjusted trial balance. Pure.

The adjusted TB is always computed from the ingested TB + entries; the source TB is never
changed (rule #1). Balance convention: debit (+), credit (-). Amounts are summed in whole
cents so the result does not depend on float order.

- AJE: adjusting entry the client posts; RJE: reclassification; both enter the adjusted TB.
- PAJE: passed (unadjusted) entry, kept for the summary of audit differences, not posted.
"""

from __future__ import annotations

TYPES = ("AJE", "RJE", "PAJE")
POSTED = ("AJE", "RJE")


def _cents(x) -> int:
    return round(float(x or 0) * 100)


def check_lines(lines: list[dict]) -> None:
    """Raise ValueError unless every line has an account and exactly one positive side, there
    are at least two lines, and total debit equals total credit."""
    if len(lines) < 2:
        raise ValueError("jurnal penyesuaian butuh minimal dua baris")
    for i, ln in enumerate(lines, 1):
        if not str(ln.get("account") or "").strip():
            raise ValueError(f"baris {i}: akun wajib diisi")
        dr, cr = _cents(ln.get("debit")), _cents(ln.get("credit"))
        if dr < 0 or cr < 0:
            raise ValueError(f"baris {i}: debit/kredit tidak boleh negatif")
        if (dr > 0) == (cr > 0):
            raise ValueError(f"baris {i}: isi debit atau kredit (salah satu)")
    dr = sum(_cents(ln.get("debit")) for ln in lines)
    cr = sum(_cents(ln.get("credit")) for ln in lines)
    if dr != cr:
        raise ValueError(f"jurnal tidak seimbang: debit {dr / 100:.2f} ≠ kredit {cr / 100:.2f}")


def adjusted_tb(tb: list[dict], entries: list[dict]) -> list[dict]:
    """One row per account: unadjusted (TB closing), aje, rje, adjusted, paje.

    tb: [{account, name, closing}]; entries: [{type, lines: [{account, debit, credit}]}].
    Accounts only in entries are added with unadjusted 0. Rows ordered by account.
    """
    rows: dict[str, dict] = {}
    for r in tb:
        rows[r["account"]] = {"account": r["account"], "name": r.get("name"),
                              "unadjusted": _cents(r.get("closing")), "AJE": 0, "RJE": 0,
                              "PAJE": 0}  # fmt: skip
    for e in entries:
        for ln in e["lines"]:
            row = rows.setdefault(ln["account"], {"account": ln["account"], "name": None,
                                                  "unadjusted": 0, "AJE": 0, "RJE": 0,
                                                  "PAJE": 0})  # fmt: skip
            row[e["type"]] += _cents(ln.get("debit")) - _cents(ln.get("credit"))
    out = []
    for acct in sorted(rows):
        r = rows[acct]
        adjusted = r["unadjusted"] + r["AJE"] + r["RJE"]
        out.append({"account": acct, "name": r["name"], "unadjusted": r["unadjusted"] / 100,
                    "aje": r["AJE"] / 100, "rje": r["RJE"] / 100, "adjusted": adjusted / 100,
                    "paje": r["PAJE"] / 100})  # fmt: skip
    return out
