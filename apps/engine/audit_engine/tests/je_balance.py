"""Journal-entry data integrity: total Dr = Cr and every journal balanced. Pure function.

KKP Uji Jurnal JE-2 section A. See docs/AUDIT-TESTS.md.
"""

from __future__ import annotations

import polars as pl

from audit_engine._types import Finding, Severity
from audit_engine.mapping.transformer import AUTO_PREFIX
from audit_engine.tests._util import with_ref
from audit_engine.tests.registry import register

REQUIRED_ROLES = ["id", "debit", "credit"]


def _monthly(work: pl.DataFrame, jid: str, date: str) -> list[dict]:
    """Posting volume per month: debit total, line and journal counts (dashboard trend)."""
    m = (
        work.filter(pl.col(date).is_not_null())
        .group_by(pl.col(date).dt.strftime("%Y-%m").alias("month"))
        .agg(
            pl.col("__dr").sum().round(2).alias("debit"),
            pl.len().alias("lines"),
            pl.col(jid).n_unique().alias("journals"),
        )
        .sort("month")
    )
    return m.to_dicts()


@register("je_balance", roles=REQUIRED_ROLES)
def je_balance(df: pl.DataFrame, roles: dict, params: dict) -> list[Finding]:
    """One summary finding (kind=summary) + one error per unbalanced journal.

    params:
        tolerance: max |Dr - Cr| still considered balanced (default 0.01).
    """
    tol = float(params.get("tolerance", 0.01))
    jid, dr, cr = roles["id"], roles["debit"], roles["credit"]
    date = roles.get("date")
    work = with_ref(df).with_columns(
        pl.col(dr).fill_null(0.0).alias("__dr"), pl.col(cr).fill_null(0.0).alias("__cr")
    )
    per_j = (
        work.group_by(jid, maintain_order=True)
        .agg(
            pl.col("__dr").sum().alias("debit"),
            pl.col("__cr").sum().alias("credit"),
            pl.col("__ref").alias("refs"),
        )
        .with_columns((pl.col("debit") - pl.col("credit")).round(2).alias("difference"))
    )
    unbalanced = per_j.filter(pl.col("difference").abs() > tol).sort(jid)

    total_dr = round(float(work["__dr"].sum()), 2)
    total_cr = round(float(work["__cr"].sum()), 2)
    summary = {
        "kind": "summary",
        "total_debit": total_dr,
        "total_credit": total_cr,
        "difference": round(total_dr - total_cr, 2),
        "row_count": df.height,
        "journal_count": per_j.height,
        "unbalanced_count": unbalanced.height,
        # journal numbers not from the client but derived by the journal_key mapping
        "derived_journal_count": int(per_j[jid].str.starts_with(AUTO_PREFIX).sum()),
        "first_posting": str(df[date].min()) if date and df.height else None,
        "last_posting": str(df[date].max()) if date and df.height else None,
        "monthly": _monthly(work, jid, date) if date else [],
    }
    ok = abs(summary["difference"]) <= tol and unbalanced.height == 0
    # most derived journals unbalanced while the totals agree: the grouping is the suspect
    grouping_suspect = (
        summary["derived_journal_count"] > 0
        and abs(summary["difference"]) <= tol
        and unbalanced.height * 2 > per_j.height
    )
    summary["grouping_suspect"] = grouping_suspect
    findings = [
        Finding(
            severity=Severity.INFO if ok else Severity.ERROR,
            summary=(
                "OK – data seimbang dan konsisten"
                if ok
                else f"Periksa: selisih Dr/Cr {summary['difference']:,.2f}, "
                f"{unbalanced.height} jurnal tidak seimbang"
                + (
                    " – total Dr = Cr, kemungkinan cara pembentukan nomor jurnal (AUTO-…) "
                    "tidak cocok dengan susunan file; periksa pilihan pemetaan No Jurnal"
                    if grouping_suspect
                    else ""
                )
            ),
            data=summary,
        )
    ]
    for r in unbalanced.iter_rows(named=True):
        findings.append(
            Finding(
                severity=Severity.ERROR,
                summary=f"Jurnal {r[jid]} tidak seimbang: Dr {r['debit']:,.2f} ≠ "
                f"Cr {r['credit']:,.2f}",
                row_refs=[int(i) for i in r["refs"]],
                data={
                    "kind": "unbalanced_journal",
                    "journal_no": r[jid],
                    "debit": round(r["debit"], 2),
                    "credit": round(r["credit"], 2),
                    "difference": r["difference"],
                },
            )
        )
    return findings
