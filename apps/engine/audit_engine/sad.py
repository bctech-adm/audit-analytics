"""Summary of audit differences (SAD, SA 450). Pure.

Items = uncorrected misstatements:
- every current PAJE (passed adjustment), amount = total debit, effect split per confirmed FS
  line (debit +, credit -) and on profit (P&L lines: profit effect = -net debit);
- every current JE-6 finding with category "Salah saji" and a non-zero misstatement that no
  adjustment (AJE/RJE/PAJE) references through `finding_ref` (corrected or already in a PAJE).
  A finding has no account, so its amount is not allocated to an FS line.

Items at or below the clearly-trivial threshold (OM x trivial_pct %) are listed but not
accumulated. The accumulated total of the other items is compared with PM and OM.
Sums are done in whole cents.
"""

from __future__ import annotations

from audit_engine.adjustments import _cents
from audit_engine.mapping.fs_lines import FS_LINES

PL_SECTION = "Laba rugi"
MISSTATEMENT = "Salah saji"


def _level(total: int, om: int | None, pm: int | None) -> str:
    if om is None or pm is None:
        return "no_materiality"
    if total >= om:
        return "above_om"
    if total >= pm:
        return "above_pm"
    return "below_pm"


def summarise(adjustments: list[dict], findings: list[dict], fs_map: dict[str, str],
              params: dict) -> dict:  # fmt: skip
    """adjustments: current [{ref, type, lines, reason, finding_ref}];
    findings: current [{ref, description, category, misstatement, journal_ref}];
    fs_map: {account: fs_line_code} (confirmed); params: {om, pm, trivial_pct}.

    Returns {params (+ trivial threshold), items, lines, unmapped_accounts, totals, level}.
    `level`: below_pm | above_pm | above_om | no_materiality (OM or PM missing).
    """
    om = None if params.get("om") is None else _cents(params["om"])
    pm = None if params.get("pm") is None else _cents(params["pm"])
    trivial = None if om is None else round(om * params["trivial_pct"] / 100)

    items: list[dict] = []
    for e in adjustments:
        if e["type"] != "PAJE":
            continue
        by_line: dict[str, int] = {}
        profit = 0
        unmapped: list[str] = []
        for ln in e["lines"]:
            net = _cents(ln.get("debit")) - _cents(ln.get("credit"))
            code = fs_map.get(ln["account"])
            if code not in FS_LINES:
                unmapped.append(ln["account"])
                code = None
            elif FS_LINES[code][1] == PL_SECTION:
                profit -= net
            by_line[code or ""] = by_line.get(code or "", 0) + net
        items.append({"source": "PAJE", "ref": e["ref"], "description": e.get("reason", ""),
                      "finding_ref": e.get("finding_ref", ""),
                      "amount": sum(_cents(ln.get("debit")) for ln in e["lines"]),
                      "profit": profit, "by_line": by_line,
                      "unmapped_accounts": sorted(set(unmapped))})  # fmt: skip
    referenced = {str(e.get("finding_ref") or "").strip() for e in adjustments} - {""}
    for f in findings:
        amount = abs(_cents(f.get("misstatement")))
        if f.get("category") != MISSTATEMENT or not amount or f["ref"] in referenced:
            continue
        items.append({"source": "JE-6", "ref": f["ref"], "description": f.get("description", ""),
                      "finding_ref": f["ref"], "amount": amount, "profit": None,
                      "by_line": {}, "unmapped_accounts": []})  # fmt: skip
    for it in items:
        it["trivial"] = trivial is not None and it["amount"] <= trivial

    counted = [it for it in items if not it["trivial"]]
    line_net: dict[str, int] = {}
    for it in counted:
        for code, net in it["by_line"].items():
            line_net[code] = line_net.get(code, 0) + net
    accumulated = sum(it["amount"] for it in counted)
    profit = sum(it["profit"] for it in counted if it["profit"] is not None)

    def money(c: int | None) -> float | None:
        return None if c is None else c / 100

    # fmt: off
    return {
        "params": {"om": money(om), "pm": money(pm), "trivial_pct": params["trivial_pct"],
                   "trivial_threshold": money(trivial)},
        "items": [
            {**{k: it[k] for k in ("source", "ref", "description", "finding_ref", "trivial",
                                   "unmapped_accounts")},
             "amount": money(it["amount"]), "profit": money(it["profit"]),
             "by_line": {code: money(n) for code, n in it["by_line"].items()}}
            for it in items
        ],
        "lines": [
            {"code": code, "name": name, "section": section, "net": money(line_net[code]),
             "flagged": pm is not None and abs(line_net[code]) >= pm}
            for code, (name, section) in FS_LINES.items()
            if line_net.get(code)
        ],
        "unmapped_net": money(line_net.get("", 0)),
        "totals": {"items": len(items), "trivial": len(items) - len(counted),
                   "accumulated": money(accumulated), "profit": money(profit),
                   "unallocated": money(sum(it["amount"] for it in counted
                                            if it["source"] == "JE-6"))},
        "level": _level(accumulated, om, pm),
    }
    # fmt: on
