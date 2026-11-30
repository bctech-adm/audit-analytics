"""Validate a dataset against a template definition. See docs/VALIDATION.md.

Pure & deterministic: same input -> same list of issues. No I/O.

Input df: canonical columns as Utf8 strings (output of mapping.transformer, or a
filled template read by mapping.reader): dates ISO "YYYY-MM-DD" (unless the
field's rules.date_format says otherwise), numbers dot-decimal.
"""

from __future__ import annotations

from dataclasses import dataclass

import polars as pl

from audit_engine._types import Severity


@dataclass
class FieldDef:
    key: str
    data_type: str  # date|number|currency|text|bool
    required: bool = False
    unique: bool = False
    rules: dict | None = None  # {"min":0,"max":..,"regex":...,"in":[...],"date_format":...}


@dataclass
class Issue:
    row_index: int | None  # 0-based position in df; None for column-level issues
    field: str
    severity: Severity
    message: str


def validate(
    df: pl.DataFrame, fields: list[FieldDef], cross_rules: list[dict] | None = None
) -> list[Issue]:
    """Return all validation issues. Empty list == valid.

    Checks, in order: structure, types, field rules, uniqueness, cross-field rules.
    Required fields: null/blank value -> error.

    cross_rules (per template, frozen kinds — see docs/API.md):
        {"kind": "balance_continuity", "amount": "amount", "direction": "direction",
         "balance": "balance", "debit_value": "D", "credit_value": "K",
         "severity": "warning"}
            balance[i] == balance[i-1] - amount[i] (debit) / + amount[i] (credit),
            tolerance 0.01; skipped where balance is null.
    Unknown cross-rule kinds raise ValueError.
    """
    issues: list[Issue] = []

    # 1. structure
    cols = set(df.columns)
    for f in fields:
        if f.required and f.key not in cols:
            issues.append(Issue(None, f.key, Severity.ERROR, "required column missing"))

    # 2 + 3 + 4: per present field
    for f in fields:
        if f.key not in cols:
            continue
        issues.extend(_check_field(df, f))

    return issues


def _check_field(df: pl.DataFrame, f: FieldDef) -> list[Issue]:
    """Type coercion, rules, and uniqueness for one field.

    TODO: implement coercion per data_type and each rule in f.rules.
    Keep each check returning precise (row_index, field, message) issues.
    """
    raise NotImplementedError("per-field checks — implement with the first template")


def coerce(df: pl.DataFrame, fields: list[FieldDef]) -> pl.DataFrame:
    """Return a NEW typed DataFrame with one column per template field, in fields order.

    date -> pl.Date, number/currency -> pl.Float64, text -> pl.Utf8 (stripped),
    bool -> pl.Boolean. Missing optional columns -> all-null column of that type.
    Only call on data that passed validate() without errors (raises ValueError otherwise).
    """
    raise NotImplementedError("coercion — see docs/VALIDATION.md")
