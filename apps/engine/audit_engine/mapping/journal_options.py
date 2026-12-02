"""Ways to fill journal_no when the file has no (complete) journal number column.

SUGGESTS ONLY: each option is a ready mapping rule (transform kind journal_key) plus how well
the resulting journals balance on this file, so the human can choose. Deterministic.
"""

from __future__ import annotations

import polars as pl

from audit_engine.mapping.detector import Suggestion, column_values, infer_number_format
from audit_engine.mapping.transformer import MERGED_PREFIX, transform


def journal_options(df: pl.DataFrame, suggestions: list[Suggestion]) -> list[dict]:
    """[{"method", "rule", "journals", "merged", "unbalanced", "unbalanced_lines"}],
    best first.

    Empty when journal_no is fully populated or date/debit/credit are not recognised.
    """
    by_target = {s.target_field: s for s in suggestions if s.target_field}
    if not {"posting_date", "debit", "credit"} <= by_target.keys():
        return []
    jno = by_target.get("journal_no")
    source = jno.source_column if jno else None
    if source and df[source].null_count() == 0:
        return []
    date, debit, credit = (by_target[k] for k in ("posting_date", "debit", "credit"))
    base = {
        "kind": "journal_key",
        "date": date.source_column,
        "date_format": date.transform["format"],
    }
    specs = []
    amount_rows = df.select(pl.col(debit.source_column, credit.source_column)).to_dicts()
    decimal, thousands = infer_number_format(
        column_values(amount_rows, debit.source_column)
        + column_values(amount_rows, credit.source_column)
    )
    money = {
        "debit": debit.source_column,
        "credit": credit.source_column,
        "decimal": decimal,
        "thousands": thousands,
    }
    if "description" in by_target:
        cols = [by_target["description"].source_column]
        specs.append({**base, "method": "group", "columns": cols})
        specs.append({**base, "method": "group_match", "columns": cols, **money})
    specs.append({**base, "method": "balance_run", **money})
    amounts = [
        {"source_column": s.source_column, "target_field": s.target_field, "transform": s.transform}
        for s in (debit, credit)
    ]
    options = []
    for spec in specs:
        rule = {"source_column": source, "target_field": "journal_no", "transform": spec}
        per_journal = (
            transform(df, [rule, *amounts])
            .with_columns(pl.col("debit", "credit").cast(pl.Float64, strict=False).fill_null(0.0))
            .group_by("journal_no")
            .agg((pl.col("debit").sum() - pl.col("credit").sum()).alias("net"), pl.len())
        )
        bad = per_journal.filter(pl.col("net").abs() > 0.01)
        options.append(
            {
                "method": spec["method"],
                "rule": rule,
                "journals": per_journal.height,
                "merged": int(per_journal["journal_no"].str.starts_with(MERGED_PREFIX).sum()),
                "unbalanced": bad.height,
                "unbalanced_lines": int(bad["len"].sum()),
            }
        )
    return sorted(options, key=lambda o: o["unbalanced_lines"])
