"""Risk-based journal-entry screening K1–K11 (SA 240 management override). Pure function.

KKP Uji Jurnal JE-3. Criteria are evaluated per GL line, a journal hits a criterion when any
of its lines does. ``screen_lines`` is reused by the KKP Excel export (Data_GL flag columns).
"""

from __future__ import annotations

from datetime import date

import polars as pl

from audit_engine._types import Finding, Severity
from audit_engine.tests._contra import DEFAULTS as CONTRA_DEFAULTS
from audit_engine.tests._contra import (
    journal_pairs,
    k11_refs,
    pair_stats,
    rules_on,
    untestable_reason,
)
from audit_engine.tests._util import with_ref
from audit_engine.tests.registry import register

REQUIRED_ROLES = ["id", "date", "account", "debit", "credit"]

CRITERIA: list[tuple[str, str]] = [
    ("K1", "Jurnal manual ke akun pendapatan"),
    ("K2", "Jurnal diposting dalam window akhir periode / setelah tutup buku"),
    ("K3", "Jurnal dibuat oleh user tidak biasa"),
    ("K4", "Jurnal diposting pada akhir pekan"),
    ("K5", "Jurnal dengan angka bulat"),
    ("K6", "Jurnal tanpa keterangan"),
    ("K7", "Jurnal ke akun estimasi (CKPN, provisi, cadangan)"),
    ("K8", "Jurnal dibuat dan disetujui oleh orang yang sama"),
    ("K9", "Jurnal bernilai ≥ materialitas pelaksanaan"),
    ("K10", "Kombinasi akun tidak lazim"),
    ("K11", "Lawan akun anomali (jarang / aturan baku)"),
]
CODES = [c for c, _ in CRITERIA]

DEFAULTS: dict = {
    "revenue_prefixes": ["4"],
    "estimate_prefixes": [],
    "window_start": None,  # ISO date; K2 disabled when either bound is missing
    "window_end": None,
    "unusual_users": [],
    "round_multiple": 1_000_000,
    "performance_materiality": None,  # K9 disabled when missing
    "manual_values": ["manual"],
    "account_pairs": [],  # K10: [{"debit_prefix": "12", "credit_prefix": "6", "label": "..."}]
    # K11; off by default so that KKP exports of runs older than K11 keep the same flags
    **CONTRA_DEFAULTS,
    "priority_min_criteria": 2,
}


def resolve_params(params: dict) -> dict:
    return {**DEFAULTS, **{k: v for k, v in params.items() if not k.startswith("_")}}


def _starts(col: str, prefixes: list[str]) -> pl.Expr:
    if not prefixes:
        return pl.lit(False)
    s = pl.col(col).cast(pl.Utf8).fill_null("")
    expr = pl.lit(False)
    for p in prefixes:
        expr = expr | s.str.starts_with(str(p))
    return expr


def _blank(col: str | None) -> pl.Expr:
    if not col:
        return pl.lit(True)
    return pl.col(col).cast(pl.Utf8).fill_null("").str.strip_chars() == ""


def _lower(col: str) -> pl.Expr:
    return pl.col(col).cast(pl.Utf8).fill_null("").str.strip_chars().str.to_lowercase()


# Criteria that need an optional GL column, as (role, column name shown to the auditor).
_NEEDS = {
    "K1": [("source", "Sumber (Manual/Otomatis)")],
    "K3": [("created_by", "User Pembuat")],
    "K8": [("created_by", "User Pembuat"), ("approved_by", "User Penyetuju")],
}


def _k11_on(p: dict) -> bool:
    return bool(p["contra_max_journals"]) or rules_on(p)


def untestable_criteria(df: pl.DataFrame, p: dict, roles: dict) -> dict[str, str]:
    """{criterion: reason} where a needed column has no value at all in the data, or (K11)
    no account has enough history.

    A zero count there would read as "tested, nothing found".
    """
    out = {}
    for code, needs in _NEEDS.items():
        empty = [
            label
            for role, label in needs
            if role in roles and df.select(_blank(roles[role]).all()).item()
        ]
        if empty:
            out[code] = f"kolom {' dan '.join(empty)} kosong di data GL"
    if _k11_on(p):
        stats = pair_stats(journal_pairs(df, roles), df, roles, p)
        if reason := untestable_reason(stats, p):
            out["K11"] = reason
    return out


def used_criteria(df: pl.DataFrame, p: dict, roles: dict) -> dict[str, bool]:
    untestable = untestable_criteria(df, p, roles)
    by_params = {
        "K1": bool(p["revenue_prefixes"]),
        "K2": bool(p["window_start"] and p["window_end"]),
        "K3": bool(p["unusual_users"]) and "created_by" in roles,
        "K4": True,
        "K5": bool(p["round_multiple"]),
        "K6": "description" in roles,
        "K7": bool(p["estimate_prefixes"]),
        "K8": "created_by" in roles and "approved_by" in roles,
        "K9": p["performance_materiality"] is not None,
        "K10": bool(p["account_pairs"]),
        "K11": _k11_on(p),
    }
    return {code: on and code not in untestable for code, on in by_params.items()}


def screen_lines(df: pl.DataFrame, roles: dict, params: dict) -> pl.DataFrame:
    """Return a copy of ``df`` with ``__ref``, ``line_value`` and 0/1 columns K1..K11 +
    ``criteria_count`` (per line). Unused criteria are all 0."""
    p = resolve_params(params)
    used = used_criteria(df, p, roles)
    jid, d, acct, dr, cr = (roles[r] for r in REQUIRED_ROLES)
    work = with_ref(df).with_columns(
        (pl.col(dr).fill_null(0.0) + pl.col(cr).fill_null(0.0)).alias("line_value")
    )
    val = pl.col("line_value")
    is_manual = (
        _lower(roles["source"]).is_in([str(v).lower() for v in p["manual_values"]])
        if "source" in roles
        else pl.lit(True)
    )

    exprs: dict[str, pl.Expr] = {
        "K1": is_manual & _starts(acct, p["revenue_prefixes"]),
        "K4": pl.col(d).dt.weekday() >= 6,  # polars: Monday=1 … Sunday=7
        "K5": (val > 0) & ((val % float(p["round_multiple"] or 1)).abs() < 0.005),
        "K6": _blank(roles.get("description")),
        "K7": _starts(acct, p["estimate_prefixes"]),
    }
    if used["K2"]:
        lo, hi = date.fromisoformat(p["window_start"]), date.fromisoformat(p["window_end"])
        exprs["K2"] = pl.col(d).is_between(lo, hi)
    if used["K3"]:
        exprs["K3"] = _lower(roles["created_by"]).is_in([u.lower() for u in p["unusual_users"]])
    if used["K8"]:
        exprs["K8"] = ~_blank(roles["created_by"]) & (
            _lower(roles["created_by"]) == _lower(roles["approved_by"])
        )
    if used["K9"]:
        exprs["K9"] = val >= float(p["performance_materiality"])
    if used["K10"]:
        k10 = pl.lit(False)
        for pair in p["account_pairs"]:
            has_dr = (_starts(acct, [pair["debit_prefix"]]) & (pl.col(dr) > 0)).any().over(jid)
            has_cr = (_starts(acct, [pair["credit_prefix"]]) & (pl.col(cr) > 0)).any().over(jid)
            # flag the debit-side lines of matching journals (value = journal amount, as in KKP)
            k10 = k10 | (has_dr & has_cr & _starts(acct, [pair["debit_prefix"]]) & (pl.col(dr) > 0))
        exprs["K10"] = k10
    if used["K11"]:
        pairs = journal_pairs(df, roles)
        refs = k11_refs(pairs, pair_stats(pairs, df, roles, p))
        # debit-side lines of the anomalous pair, as for K10
        exprs["K11"] = pl.col("__ref").is_in(refs.to_list())

    flags = [
        (exprs[c] if used[c] and c in exprs else pl.lit(False))
        .fill_null(False)
        .cast(pl.Int8)
        .alias(c)
        for c in CODES
    ]
    return work.with_columns(flags).with_columns(
        pl.sum_horizontal(CODES).cast(pl.Int32).alias("criteria_count")
    )


@register("je_risk_screening", roles=REQUIRED_ROLES)
def je_risk_screening(df: pl.DataFrame, roles: dict, params: dict) -> list[Finding]:
    """Summary finding (kind=summary, per-criterion counts/values) + one finding per journal
    hitting >=1 criterion (kind=journal; warning when >= priority_min_criteria, else info).

    params: see DEFAULTS. Dates as ISO strings; prefixes as strings.
    """
    p = resolve_params(params)
    used = used_criteria(df, p, roles)
    untestable = untestable_criteria(df, p, roles)
    jid, d, acct, dr, cr = (roles[r] for r in REQUIRED_ROLES)
    lines = screen_lines(df, roles, p)

    def opt_first(role: str) -> pl.Expr:
        col = roles.get(role)
        return (pl.col(col).drop_nulls().first() if col else pl.lit(None, pl.Utf8)).alias(role)

    journals = (
        lines.group_by(jid, maintain_order=True)
        .agg(
            *[pl.col(c).max().alias(c) for c in CODES],
            pl.col(d).min().alias("posting_date"),
            pl.col(dr).fill_null(0.0).sum().alias("debit_total"),
            pl.col(acct).filter(pl.col(dr) > 0).unique(maintain_order=True).alias("dr_accts"),
            pl.col(acct).filter(pl.col(cr) > 0).unique(maintain_order=True).alias("cr_accts"),
            pl.col("__ref").alias("refs"),
            opt_first("created_by"),
            opt_first("approved_by"),
            opt_first("description"),
            opt_first("source"),
        )
        .with_columns(pl.sum_horizontal(CODES).cast(pl.Int32).alias("criteria_count"))
    )
    hit = journals.filter(pl.col("criteria_count") > 0).sort(
        ["criteria_count", "debit_total", jid], descending=[True, True, False]
    )
    prio = int(p["priority_min_criteria"])

    criteria = []
    for code, label in CRITERIA:
        criteria.append(
            {
                "code": code,
                "label": label,
                "used": used[code],
                "untestable": untestable.get(code),  # reason, None when the data allows it
                "journal_count": int(journals[code].sum()),
                "line_value": round(float(lines.filter(pl.col(code) == 1)["line_value"].sum()), 2),
            }
        )
    summary = {
        "kind": "summary",
        "journal_count": journals.height,
        "flagged_journals": hit.height,
        "priority_journals": int((hit["criteria_count"] >= prio).sum()),
        "priority_min_criteria": prio,
        "criteria": criteria,
        "params": {k: v for k, v in p.items()},
    }
    findings = [
        Finding(
            severity=Severity.INFO,
            summary=f"{hit.height} dari {journals.height} jurnal terkena ≥1 kriteria; "
            f"{summary['priority_journals']} terkena ≥{prio} kriteria (prioritas uji 100%)",
            data=summary,
        )
    ]
    for r in hit.iter_rows(named=True):
        codes = [c for c in CODES if r[c]]
        findings.append(
            Finding(
                severity=Severity.WARNING if r["criteria_count"] >= prio else Severity.INFO,
                summary=f"Jurnal {r[jid]}: {', '.join(codes)}",
                row_refs=[int(i) for i in r["refs"]],
                data={
                    "kind": "journal",
                    "journal_no": r[jid],
                    "posting_date": str(r["posting_date"]),
                    "criteria": codes,
                    "criteria_count": r["criteria_count"],
                    "debit_total": round(r["debit_total"], 2),
                    "debit_accounts": [str(a) for a in r["dr_accts"]],
                    "credit_accounts": [str(a) for a in r["cr_accts"]],
                    "created_by": r["created_by"],
                    "approved_by": r["approved_by"],
                    "description": r["description"],
                    "source": r["source"],
                },
            )
        )
    return findings
