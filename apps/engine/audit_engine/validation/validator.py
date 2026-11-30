"""Validate a dataset against a template definition. See docs/VALIDATION.md.

Pure & deterministic: same input -> same list of issues. No I/O.
"""

from __future__ import annotations

from dataclasses import dataclass

import polars as pl

from audit_engine._types import Severity


@dataclass
class FieldDef:
    key: str
    data_type: str          # date|number|currency|text|bool
    required: bool = False
    unique: bool = False
    rules: dict | None = None   # {"min":0,"regex":...,"in":[...],"date_format":...}


@dataclass
class Issue:
    row_index: int | None
    field: str
    severity: Severity
    message: str


def validate(df: pl.DataFrame, fields: list[FieldDef]) -> list[Issue]:
    """Return all validation issues. Empty list == valid.

    Checks, in order: structure, types, field rules, uniqueness.
    Cross-field/business rules are added per template (see docs/VALIDATION.md).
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
