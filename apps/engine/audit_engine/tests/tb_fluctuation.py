"""Analytical review: current vs prior-year balances per FS line + key ratios. Pure function.

B4 (docs/ROADMAP.md). A line is flagged when |change| > max(PM × k, |PY| × pct %).
PY per account: the prior-year TB closing (dataset `tb_py`) when given; otherwise the current
TB opening for balance-sheet accounts, and none for P&L accounts (closed to retained earnings,
so their opening is 0 and says nothing). Balance convention: debit (+), credit (-).
"""

from __future__ import annotations

import polars as pl

from audit_engine._types import Finding, Severity
from audit_engine.adjustments import _cents
from audit_engine.mapping.fs_lines import FS_LINES
from audit_engine.tests.registry import register

REQUIRED_ROLES = ["account", "closing"]
PL_SECTION = "Laba rugi"
DEFAULTS = {"k": 1.0, "pct": 10.0, "days": 365}


def _flag(current: float, py: float | None, pm: float | None, k: float, pct: float) -> dict:
    if py is None:
        return {"py": None, "change": None, "change_pct": None, "threshold": None,
                "flagged": False}  # fmt: skip
    change = (_cents(current) - _cents(py)) / 100
    threshold = max((pm or 0) * k, abs(py) * pct / 100)
    return {
        "py": py,
        "change": change,
        "change_pct": round(change / abs(py) * 100, 2) if py else None,
        "threshold": round(threshold, 2),
        "flagged": abs(change) > threshold,
    }


def _sum(values: list[float | None]) -> float | None:
    return None if any(v is None for v in values) else sum(_cents(v) for v in values) / 100


def _div(a: float | None, b: float | None) -> float | None:
    return None if a is None or not b else a / b


def ratios(by_line: dict[str, float | None], days: int) -> dict[str, float | None]:
    """Key ratios from FS-line balances (Dr +, Cr -); None when an input is missing or 0."""

    def section(name: str) -> float | None:
        vals = [v for c, v in by_line.items() if FS_LINES[c][1] == name]
        return _sum(vals) if vals else None

    def line(code: str) -> float | None:
        return by_line.get(code, 0.0)

    ca, cl = section("Aset lancar"), section("Liabilitas jangka pendek")
    rev = None if line("pendapatan") is None else -line("pendapatan")
    cogs = line("beban_pokok")
    gp = None if rev is None or cogs is None else rev - cogs
    r = {
        "current_ratio": _div(ca, None if cl is None else -cl),
        "gpm_pct": None if _div(gp, rev) is None else _div(gp, rev) * 100,
        "dso_days": None if _div(line("piutang_usaha"), rev) is None
        else _div(line("piutang_usaha"), rev) * days,
        "dpo_days": None if line("utang_usaha") is None or _div(-line("utang_usaha"), cogs) is None
        else _div(-line("utang_usaha"), cogs) * days,
    }  # fmt: skip
    return {k: None if v is None else round(v, 2) for k, v in r.items()}


RATIO_NAMES = {
    "current_ratio": "Rasio lancar (x)",
    "gpm_pct": "Marjin laba kotor (%)",
    "dso_days": "Umur piutang / DSO (hari)",
    "dpo_days": "Umur utang / DPO (hari)",
}


def analyse(
    current: list[dict], py_tb: list[dict] | None, fs_map: dict[str, str], params: dict
) -> dict:
    """current: [{account, name, current, opening}]; py_tb: [{account, name, closing}] or None;
    fs_map: confirmed {account: fs_line_code}.

    params: pm (performance materiality, optional), k (1), pct (10), days (365).
    Returns {lines: [{code, name, section, current, py, change, change_pct, threshold, flagged,
    py_source, accounts}], unmapped, ratios: [{code, name, current, py}], flagged_count, params}.
    """
    p = {**DEFAULTS, **{k: v for k, v in params.items() if v is not None}}
    pm, k, pct = p.get("pm"), float(p["k"]), float(p["pct"])
    py_close = None if py_tb is None else {r["account"]: r["closing"] or 0.0 for r in py_tb}
    rows = {r["account"]: r for r in current}
    for r in py_tb or []:  # accounts closed during the year still show up
        rows.setdefault(r["account"], {"account": r["account"], "name": r.get("name"),
                                       "current": 0.0, "opening": 0.0})  # fmt: skip

    accounts, unmapped = {}, []
    for acct in sorted(rows):
        r = rows[acct]
        code = fs_map.get(acct)
        is_pl = code in FS_LINES and FS_LINES[code][1] == PL_SECTION
        if py_close is not None:
            py, src = py_close.get(acct, 0.0), "tb_py"
        elif code in FS_LINES and not is_pl:
            py, src = r.get("opening") or 0.0, "opening"
        else:
            py, src = None, "none"
        row = {"account": acct, "name": r.get("name"), "current": r["current"] or 0.0,
               "py_source": src, **_flag(r["current"] or 0.0, py, pm, k, pct)}  # fmt: skip
        if code in FS_LINES:
            accounts.setdefault(code, []).append(row)
        else:
            unmapped.append(row)

    lines = []
    for code, (name, sec) in FS_LINES.items():
        if code not in accounts:
            continue
        accts = accounts[code]
        cur = _sum([a["current"] for a in accts])
        py = _sum([a["py"] for a in accts])
        lines.append({"code": code, "name": name, "section": sec, "current": cur,
                      "py_source": accts[0]["py_source"], **_flag(cur, py, pm, k, pct),
                      "accounts": accts})  # fmt: skip

    days = int(p["days"])
    cur_r = ratios({ln["code"]: ln["current"] for ln in lines}, days)
    py_r = ratios({ln["code"]: ln["py"] for ln in lines}, days)
    return {
        "lines": lines,
        "unmapped": unmapped,
        "ratios": [
            {"code": c, "name": n, "current": cur_r[c], "py": py_r[c]}
            for c, n in RATIO_NAMES.items()
        ],
        "flagged_count": sum(ln["flagged"] for ln in lines),
        "params": {
            "pm": pm,
            "k": k,
            "pct": pct,
            "days": days,
            "py_source": "tb_py" if py_tb is not None else "opening",
        },
    }


def _tb_rows(df: pl.DataFrame, roles: dict, value: str) -> list[dict]:
    name = roles.get("account_name")
    cols = [pl.col(roles["account"]).cast(pl.Utf8).alias("account"),
            (pl.col(name) if name else pl.lit(None, pl.Utf8)).alias("name"),
            pl.col(roles["closing"]).fill_null(0.0).alias(value)]  # fmt: skip
    if value == "current":
        op = roles.get("opening")
        cols.append((pl.col(op).fill_null(0.0) if op else pl.lit(0.0)).alias("opening"))
    return df.select(cols).to_dicts()


@register("tb_fluctuation", roles=REQUIRED_ROLES, datasets=["tb_py"])
def tb_fluctuation(df: pl.DataFrame, roles: dict, params: dict) -> list[Finding]:
    """df = current TB, dataset `tb_py` = prior-year TB. One summary finding (ratios) + one
    warning per flagged FS line (or per flagged account when no `fs_map` is given).

    params: fs_map {account: fs_line_code} (optional), pm, k (1), pct (10), days (365).
    """
    py_df, py_roles = params["_datasets"]["tb_py"]
    cur = _tb_rows(df, roles, "current")
    py = _tb_rows(py_df, py_roles, "closing")
    # without confirmed FS lines every account is unmapped and judged on its own
    res = analyse(cur, py, params.get("fs_map") or {},
                  {k: params.get(k) for k in ("pm", "k", "pct", "days")})  # fmt: skip
    items = res["lines"] if params.get("fs_map") else res["unmapped"]
    flagged = [i for i in items if i["flagged"]]
    findings = [
        Finding(
            severity=Severity.WARNING,
            summary=f"{i.get('name') or i.get('account')}: berubah {i['change']:,.2f}"
            + (f" ({i['change_pct']:+.1f}%)" if i["change_pct"] is not None else "")
            + f" > ambang {i['threshold']:,.2f} – minta penjelasan",
            data={"kind": "fluctuation", **{k: v for k, v in i.items() if k != "accounts"}},
        )
        for i in flagged
    ]
    findings.insert(
        0,
        Finding(
            severity=Severity.WARNING if flagged else Severity.INFO,
            summary=f"{len(flagged)} fluktuasi di atas ambang" if flagged
            else "Tidak ada fluktuasi di atas ambang",
            data={"kind": "summary", "flagged_count": len(flagged), "ratios": res["ratios"],
                  "params": res["params"]},
        ),
    )  # fmt: skip
    return findings
