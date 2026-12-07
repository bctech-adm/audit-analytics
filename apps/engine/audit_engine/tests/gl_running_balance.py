"""Running balance of the client's own ledger: previous balance + debit - credit = balance.

Internal consistency of one file only. It finds lines removed, inserted or changed after the
client's system computed the balances; it does NOT replace the trial balance (a ledger that was
recomputed after a change is consistent again). Pure function. See docs/AUDIT-TESTS.md.
"""

from __future__ import annotations

from itertools import pairwise

import polars as pl

from audit_engine._types import Finding, Severity
from audit_engine.tests._util import with_ref
from audit_engine.tests.registry import register

REQUIRED_ROLES = ["account", "debit", "credit", "balance"]
MAX_BREAKS = 50  # breaks listed per account

Line = tuple[int, float, float]  # (row ref, movement since the previous balance, balance)


def _unmatched(a: list[float], b: list[float], tol: float) -> tuple[list[float], list[float]]:
    """Values of a and b left over after pairing values closer than tol."""
    a, b = sorted(a), sorted(b)
    left_a, left_b, i, j = [], [], 0, 0
    while i < len(a) and j < len(b):
        if abs(a[i] - b[j]) < tol:
            i, j = i + 1, j + 1
        elif a[i] < b[j]:
            left_a.append(a[i])
            i += 1
        else:
            left_b.append(b[j])
            j += 1
    return left_a + a[i:], left_b + b[j:]


def _chain(lines: list[Line], tol: float) -> dict:
    """Check one account in file order, then order-independently.

    Every line implies the balance before it. In a complete ledger each of these is the balance
    of another line, whatever the order, except one: the opening balance (none when opening and
    closing are equal; which balance it is cannot be told then).
    """
    breaks = [
        {"row": ref, "expected": round(before + move, 2), "actual": round(bal, 2)}
        for (_, _, before), (ref, move, bal) in pairwise(lines)
        if abs(before + move - bal) >= tol
    ]
    opening: float | None = lines[0][2] - lines[0][1]
    closing: float | None = lines[-1][2]
    status = "ok"
    if breaks:
        status = "break"
        start, end = _unmatched([b - m for _, m, b in lines], [b for _, _, b in lines], tol)
        # A single break stays a break: with opening = closing (clearing accounts) one missing
        # line looks exactly like a rotated but complete ledger.
        if len(breaks) > 1 and len(start) <= 1:
            status = "reordered"
            opening, closing = (start[0], end[0]) if start else (None, None)
    return {"status": status, "opening": opening, "closing": closing, "breaks": breaks}


def _round(v: float | None) -> float | None:
    return None if v is None else round(v, 2)


def _lines(rows: list[tuple], sign: int) -> list[Line]:
    """Lines with a balance; movements of lines without one carry over to the next."""
    out, carry = [], 0.0
    for ref, net, balance in rows:
        carry += sign * net
        if balance is not None:
            out.append((ref, carry, balance))
            carry = 0.0
    return out


@register("gl_running_balance", roles=REQUIRED_ROLES)
def gl_running_balance(df: pl.DataFrame, roles: dict, params: dict) -> list[Finding]:
    """Summary (kind=summary) + one finding per account (kind=gl_balance; error when lines are
    missing or changed, warning when only the order differs) + one warning per account number
    and name that do not match one to one (kind=account_conflict).

    Accounts are chained by name when the GL has names (a miscoded number must not break the
    chain), else by number. Balances may be shown Dr+ or Cr+, detected per account.

    params:
        tolerance: smallest difference reported (default 1).
    """
    tol = float(params.get("tolerance", 1.0))
    acct, bal, name = roles["account"], roles["balance"], roles.get("account_name")
    dr, cr = pl.col(roles["debit"]).fill_null(0.0), pl.col(roles["credit"]).fill_null(0.0)
    named = pl.col(name).fill_null(pl.col(acct)) if name else pl.col(acct)
    work = with_ref(df).select(
        "__ref",
        pl.col(acct).alias("account"),
        named.alias("name"),
        dr.alias("dr"),
        cr.alias("cr"),
        pl.col(bal).alias("balance"),
    )
    if work["balance"].null_count() == work.height:
        reason = "kolom Saldo Akhir kosong di data GL"
        return [
            Finding(
                severity=Severity.INFO,
                summary=f"Tidak dapat diuji: {reason}",
                data={"kind": "summary", "untestable": reason},
            )
        ]

    details: list[Finding] = []
    counts = {"ok": 0, "reordered": 0, "break": 0, "no_balance": 0}
    for (key,), grp in work.group_by(["name"], maintain_order=True):
        rows = [(r, d - c, b) for r, d, c, b in grp.select("__ref", "dr", "cr", "balance").rows()]
        chains = [_chain(x, tol) for x in (_lines(rows, 1), _lines(rows, -1)) if x]
        if not chains:
            counts["no_balance"] += 1
            continue
        rank = {"ok": 0, "reordered": 1, "break": 2}
        best = min(chains, key=lambda c: (rank[c["status"]], len(c["breaks"])))
        status = best["status"]
        counts[status] += 1
        text = {
            "ok": "saldo berjalan konsisten",
            "reordered": "urutan baris berubah, tetapi rantai saldo lengkap",
            "break": f"rantai saldo putus di {len(best['breaks'])} baris",
        }[status]
        details.append(
            Finding(
                severity={
                    "ok": Severity.INFO,
                    "reordered": Severity.WARNING,
                    "break": Severity.ERROR,
                }[status],
                summary=f"Akun {key}: {text}",
                row_refs=[b["row"] for b in best["breaks"]] if status == "break" else [],
                data={
                    "kind": "gl_balance",
                    "accounts": sorted(str(a) for a in grp["account"].drop_nulls().unique()),
                    "account_name": key,
                    "status": status,
                    "lines": grp.height,
                    "opening": _round(best["opening"]),
                    "debit": round(float(grp["dr"].sum()), 2),
                    "credit": round(float(grp["cr"].sum()), 2),
                    "closing": _round(best["closing"]),
                    "break_count": len(best["breaks"]) if status == "break" else 0,
                    "breaks": best["breaks"][:MAX_BREAKS] if status == "break" else [],
                },
            )
        )
    order = {Severity.ERROR: 0, Severity.WARNING: 1, Severity.INFO: 2}
    details.sort(key=lambda f: order[f.severity])  # stable: file order within a severity

    conflicts = _conflicts(work)
    tested = counts["ok"] + counts["reordered"] + counts["break"]
    text = (
        f"Rantai saldo putus pada {counts['break']} dari {tested} akun"
        if counts["break"]
        else f"Saldo berjalan konsisten pada {counts['ok']} dari {tested} akun"
    )
    if counts["reordered"]:
        text += f"; {counts['reordered']} akun urutannya berubah tetapi lengkap"
    if conflicts:
        text += f"; {len(conflicts)} konflik nomor/nama akun"
    level = Severity.WARNING if counts["reordered"] or conflicts else Severity.INFO
    summary = {
        "kind": "summary",
        "untestable": None,
        "account_count": tested,
        "ok_count": counts["ok"],
        "reordered_count": counts["reordered"],
        "break_count": counts["break"],
        "no_balance_count": counts["no_balance"],
        "conflict_count": len(conflicts),
    }
    return [
        Finding(Severity.ERROR if counts["break"] else level, text, data=summary),
        *details,
        *conflicts,
    ]


REF_CAP = 500  # a use with more lines is the account's normal use: its lines are not listed


def _conflicts(work: pl.DataFrame) -> list[Finding]:
    """Account numbers used with several names, and names used with several numbers.

    data.uses[i].refs: the lines of that use (none above REF_CAP lines); row_refs: all of them.
    """
    pairs = (
        work.drop_nulls(["account", "name"])
        .group_by(["account", "name"], maintain_order=True)
        .agg(pl.len().alias("lines"), pl.col("__ref").alias("refs"))
    )
    out = []
    for by, other, label in (
        ("account", "name", "Nomor akun {} dipakai untuk beberapa nama"),
        ("name", "account", "Akun {} memakai beberapa nomor"),
    ):
        for (key,), grp in pairs.group_by([by], maintain_order=True):
            if grp.height < 2:
                continue
            uses = [
                {"value": v, "lines": n, "refs": [int(i) for i in r] if n <= REF_CAP else []}
                for v, n, r in grp.select(other, "lines", "refs").rows()
            ]
            listed = ", ".join(f"{u['value']} ({u['lines']} baris)" for u in uses)
            out.append(
                Finding(
                    severity=Severity.WARNING,
                    summary=f"{label.format(key)}: {listed}",
                    row_refs=sorted(i for u in uses for i in u["refs"]),
                    data={"kind": "account_conflict", "by": by, "key": key, "uses": uses},
                )
            )
    return out
