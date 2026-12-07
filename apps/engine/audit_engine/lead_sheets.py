"""Lead sheets per financial-statement line. Pure.

Each confirmed FS line (chart `sak-1`) lists its TB accounts with PY (TB opening balance),
unadjusted (TB closing), AJE, RJE, audited (= unadjusted + AJE + RJE) and PAJE (listed, not
posted). Accounts without a confirmed FS line are returned separately so nothing is dropped.
Balance convention: debit (+), credit (-). Sums are done in whole cents.
"""

from __future__ import annotations

from audit_engine.adjustments import _cents, adjusted_tb
from audit_engine.mapping.fs_lines import FS_LINES

KEYS = ("py", "unadjusted", "aje", "rje", "audited", "paje")


def _total(rows: list[dict]) -> dict:
    return {k: sum(_cents(r[k]) for r in rows) / 100 for k in KEYS}


def lead_sheets(tb: list[dict], entries: list[dict], fs_map: dict[str, str]) -> dict:
    """tb: [{account, name, opening, closing}]; entries: [{ref, type, lines}];
    fs_map: {account: fs_line_code} (confirmed).

    Returns {lines: [{code, name, section, accounts, totals}] in chart order (lines without
    accounts omitted), unmapped: [account rows], totals}. Each account row carries `refs`:
    the adjustment refs that touch it (drill-down).
    """
    opening = {r["account"]: r.get("opening") for r in tb}
    refs: dict[str, list[str]] = {}
    for e in entries:
        for acct in dict.fromkeys(ln["account"] for ln in e["lines"]):
            refs.setdefault(acct, []).append(e["ref"])
    rows = [
        {"account": r["account"], "name": r["name"], "py": _cents(opening.get(r["account"])) / 100,
         "unadjusted": r["unadjusted"], "aje": r["aje"], "rje": r["rje"],
         "audited": r["adjusted"], "paje": r["paje"], "refs": refs.get(r["account"], [])}
        for r in adjusted_tb(tb, entries)
    ]  # fmt: skip
    by_line: dict[str, list[dict]] = {}
    unmapped = []
    for r in rows:
        code = fs_map.get(r["account"])
        if code in FS_LINES:
            by_line.setdefault(code, []).append(r)
        else:
            unmapped.append(r)
    lines = [
        {"code": code, "name": name, "section": section, "accounts": by_line[code],
         "totals": _total(by_line[code])}
        for code, (name, section) in FS_LINES.items()
        if code in by_line
    ]  # fmt: skip
    return {"lines": lines, "unmapped": unmapped, "totals": _total(rows)}
