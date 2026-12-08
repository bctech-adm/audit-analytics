"""Population completeness: TB opening + GL movements = TB closing, per account. Pure function.

KKP Uji Jurnal JE-2 section B. Needs the trial balance as auxiliary dataset "tb"
(roles: account, opening, closing, optional account_name). Balance convention: Dr +, Cr -.
"""

from __future__ import annotations

import polars as pl

from audit_engine._types import Finding, Severity
from audit_engine.tests.registry import register

REQUIRED_ROLES = ["account", "debit", "credit"]


@register("tb_rollforward", roles=REQUIRED_ROLES, datasets=["tb"])
def tb_rollforward(df: pl.DataFrame, roles: dict, params: dict) -> list[Finding]:
    """One finding per account (kind=rollforward; error when |difference| >= tolerance)
    + one summary finding.

    params:
        tolerance: smallest |difference| reported as an exception (default 1, as in the KKP).
    """
    tol = float(params.get("tolerance", 1.0))
    tb, tb_roles = params["_datasets"]["tb"]
    acct, dr, cr = roles["account"], roles["debit"], roles["credit"]
    gl_name = roles.get("account_name")

    moves = df.group_by(acct).agg(
        pl.col(dr).fill_null(0.0).sum().alias("debit"),
        pl.col(cr).fill_null(0.0).sum().alias("credit"),
        (pl.col(gl_name).drop_nulls().first() if gl_name else pl.lit(None, pl.Utf8)).alias(
            "gl_name"
        ),
        pl.col("row_index").alias("refs") if "row_index" in df.columns else pl.lit([]),
    )
    tb_name = tb_roles.get("account_name")
    tbx = tb.select(
        pl.col(tb_roles["account"]).alias(acct),
        (pl.col(tb_name) if tb_name else pl.lit(None, pl.Utf8)).alias("tb_name"),
        pl.col(tb_roles["opening"]).fill_null(0.0).alias("opening"),
        pl.col(tb_roles["closing"]).alias("tb_closing"),
        pl.lit(True).alias("in_tb"),
    )
    rf = (
        tbx.join(moves, on=acct, how="full", coalesce=True)
        .with_columns(
            pl.col("in_tb").fill_null(False),
            pl.col("opening").fill_null(0.0),
            pl.col("debit").fill_null(0.0),
            pl.col("credit").fill_null(0.0),
            pl.coalesce("tb_name", "gl_name").alias("account_name"),
        )
        .with_columns(
            (pl.col("opening") + pl.col("debit") - pl.col("credit")).round(2).alias("computed")
        )
        .with_columns(
            (pl.col("computed") - pl.col("tb_closing").fill_null(0.0)).round(2).alias("difference")
        )
        .sort(acct)
    )

    findings: list[Finding] = []
    exceptions = 0
    for r in rf.iter_rows(named=True):
        bad = abs(r["difference"]) >= tol or not r["in_tb"]
        exceptions += bad
        note = "" if r["in_tb"] else " (akun tidak ada di TB)"
        findings.append(
            Finding(
                severity=Severity.ERROR if bad else Severity.INFO,
                summary=f"Akun {r[acct]} {r['account_name'] or ''}: selisih "
                f"{r['difference']:,.2f}{note}".replace("  ", " "),
                row_refs=[int(i) for i in (r["refs"] or [])] if bad else [],
                data={
                    "kind": "rollforward",
                    "account": r[acct],
                    "account_name": r["account_name"],
                    "opening": round(r["opening"], 2),
                    "debit": round(r["debit"], 2),
                    "credit": round(r["credit"], 2),
                    "computed_closing": r["computed"],
                    "tb_closing": None if r["tb_closing"] is None else round(r["tb_closing"], 2),
                    "difference": r["difference"],
                    "in_tb": r["in_tb"],
                },
            )
        )

    def total(col: str) -> float:
        return round(float(rf[col].fill_null(0.0).sum()), 2)

    summary = {
        "kind": "summary",
        "account_count": rf.height,
        "exception_count": exceptions,
        "opening": total("opening"),
        "debit": total("debit"),
        "credit": total("credit"),
        "computed_closing": total("computed"),
        "tb_closing": total("tb_closing"),
        "difference": total("difference"),
    }
    findings.insert(
        0,
        Finding(
            severity=Severity.ERROR if exceptions else Severity.INFO,
            summary=(
                "Populasi jurnal LENGKAP – saldo akhir hitungan = TB akhir"
                if not exceptions
                else f"Ada selisih rollforward pada {exceptions} akun – jelaskan sebelum "
                "melanjutkan pengujian"
            ),
            data=summary,
        ),
    )
    return findings
