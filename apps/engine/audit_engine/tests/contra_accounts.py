"""Contra-account analysis: which accounts are booked against each other, and which pairs are
unusual for this client (rare) or by accounting logic (rules). Pure function.

Same pair logic as K11 of je_risk_screening (``_contra.py``). See docs/AUDIT-TESTS.md.
"""

from __future__ import annotations

import polars as pl

from audit_engine._types import Finding, Severity
from audit_engine.mapping.transformer import AUTO_PREFIX
from audit_engine.tests._contra import (
    DEFAULTS,
    categorize,
    journal_pairs,
    pair_stats,
    rules_apply,
    rules_on,
    untestable_reason,
)
from audit_engine.tests.registry import register

REQUIRED_ROLES = ["id", "date", "account", "debit", "credit"]
TOP_JOURNALS = 20  # largest journals listed per pair


def _unmapped(df: pl.DataFrame, roles: dict, p: dict) -> dict:
    acct = roles["account"]
    per = df.group_by(pl.col(acct).cast(pl.Utf8).alias("a")).agg(
        (pl.col(roles["debit"]).fill_null(0.0) + pl.col(roles["credit"]).fill_null(0.0))
        .sort()
        .sum()
        .alias("v")
    )
    missing = per.filter(
        pl.Series([categorize(a, p) is None for a in per["a"].fill_null("")], dtype=pl.Boolean)
    )
    total = float(per["v"].sum()) or 1.0
    return {
        "account_count": per.height,
        "unmapped_account_count": missing.height,
        "unmapped_value_share": round(float(missing["v"].sum()) / total, 4),
    }


@register("contra_accounts", roles=REQUIRED_ROLES)
def contra_accounts(df: pl.DataFrame, roles: dict, params: dict) -> list[Finding]:
    """Summary finding (kind=summary) + one finding per pair (kind=contra_pair; warning when
    anomalous; anomalies first, then by amount).

    params: see _contra.DEFAULTS (rarity limits, rule set, categories / account map).
    With {} the pairs are listed but nothing is flagged. Other keys are ignored.
    """
    p = {k: params.get(k, v) for k, v in DEFAULTS.items()}
    jid, acct = roles["id"], roles["account"]
    pairs = journal_pairs(df, roles)
    stats = pair_stats(pairs, df, roles, p)

    journal_count = df[jid].n_unique()
    anomalies = int(stats["anomaly"].sum())
    untestable = untestable_reason(stats, p)
    rarity_used, rules_used = bool(p["contra_max_journals"]), rules_on(p)
    summary = {
        "kind": "summary",
        "journal_count": journal_count,
        "pair_count": stats.height,
        "anomaly_count": anomalies,
        "uncertain_pair_count": int((stats["uncertain"] > 0).sum()),
        # too little history for the rarity check; only the rules can flag these
        "unjudged_pair_count": int((~stats["judgeable"]).sum()),
        "no_contra_journals": journal_count - pairs["journal"].n_unique(),
        "derived_journal_count": df.filter(pl.col(jid).str.starts_with(AUTO_PREFIX))[
            jid
        ].n_unique(),
        "rarity_used": rarity_used,
        "rules_used": rules_used,
        "rule_set": p["contra_rule_set"],
        # accounts without a category: the rules cannot judge their pairs
        **_unmapped(df, roles, p),
        "rules_apply": rules_apply(stats, p),  # False = categories match no rule in this GL
        "untestable": untestable,
        "params": p,
    }
    if untestable:
        text = f"Tidak dapat diuji: {untestable}"
    elif not (rarity_used or rules_used):
        text = f"{stats.height} pasangan akun; pemeriksaan anomali tidak dipakai"
    else:
        text = f"{anomalies} dari {stats.height} pasangan akun anomali"
    findings = [Finding(severity=Severity.INFO, summary=text, data=summary)]

    name = pl.col(roles["account_name"]).drop_nulls().first() if "account_name" in roles else None
    names = (
        {}
        if name is None
        else dict(df.group_by(pl.col(acct).cast(pl.Utf8)).agg(name.alias("__name")).iter_rows())
    )
    dates = dict(df.group_by(jid).agg(pl.col(roles["date"]).min()).iter_rows())
    groups = pairs.sort(["amount", "journal"], descending=[True, False]).partition_by(
        "dr_acct", "cr_acct", as_dict=True
    )
    ordered = stats.sort(
        ["anomaly", "amount", "dr_acct", "cr_acct"], descending=[True, True, False, False]
    )
    for r in ordered.iter_rows(named=True):
        d, c = r["dr_acct"], r["cr_acct"]
        journals = groups[(d, c)]
        reasons = [r["rule"]] if r["rule"] else []
        if r["rare"]:
            reasons.append(f"Jarang: hanya {r['journals']} jurnal")
        note = f" – {'; '.join(reasons)}" if reasons else ""
        findings.append(
            Finding(
                severity=Severity.WARNING if r["anomaly"] else Severity.INFO,
                summary=f"Dr {d} / Cr {c}: {r['journals']} jurnal{note}",
                row_refs=(
                    sorted({i for refs in journals["refs"].to_list() for i in refs})
                    if r["anomaly"]
                    else []
                ),
                data={
                    "kind": "contra_pair",
                    "debit_account": d,
                    "debit_name": names.get(d),
                    "credit_account": c,
                    "credit_name": names.get(c),
                    "journal_count": r["journals"],
                    "uncertain_count": r["uncertain"],
                    "amount": round(r["amount"], 2),
                    "debit_share": round(r["journals"] / r["dr_journals"], 4),
                    "credit_share": round(r["journals"] / r["cr_journals"], 4),
                    "judgeable": r["judgeable"],
                    "anomaly": r["anomaly"],
                    "reasons": reasons,
                    "top_journals": [
                        {
                            "journal_no": j["journal"],
                            "posting_date": str(dates[j["journal"]]),
                            "amount": round(j["amount"], 2),
                            "certain": j["certain"],
                            "row_refs": j["refs"],
                        }
                        for j in journals.head(TOP_JOURNALS).iter_rows(named=True)
                    ],
                },
            )
        )
    return findings
