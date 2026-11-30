"""Validate a dataset against a template definition. See docs/VALIDATION.md.

Pure & deterministic: same input -> same list of issues. No I/O.

Input df: canonical columns as Utf8 strings (output of mapping.transformer, or a
filled template read by mapping.reader): dates ISO "YYYY-MM-DD" (unless the
field's rules.date_format says otherwise), numbers dot-decimal.

Conventions (shared by validate and coerce):
- Values are whitespace-stripped; an empty/whitespace-only string counts as null.
- bool accepts true/false/1/0/yes/no/ya/tidak (case-insensitive).
- Null values of optional fields are skipped by type, rule and uniqueness checks.
- Values that fail type coercion are skipped by rule and uniqueness checks.
- Messages refer to rows by row_index (0-based df position).
"""

from __future__ import annotations

from dataclasses import dataclass
from datetime import date, datetime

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


_DATA_TYPES = {"date", "number", "currency", "text", "bool"}
_RULE_KEYS = {"min", "max", "regex", "in", "date_format"}
_CROSS_KINDS = {"balance_continuity"}
_TRUE = ["true", "1", "yes", "ya"]
_FALSE = ["false", "0", "no", "tidak"]
_ISO = "%Y-%m-%d"
_TOLERANCE = 0.01
_MAX_LISTED_ROWS = 10
_IDX = "__row_index"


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

    Issues are ordered by check (structure, required, type, rules, unique, cross),
    then row_index, then field order. Malformed definitions (unknown data_type,
    unknown rule key) raise ValueError.
    """
    cross_rules = cross_rules or []
    _check_definitions(fields, cross_rules)

    present = [f for f in fields if f.key in df.columns]
    work = _parse(df, present)
    pos = {f.key: i for i, f in enumerate(fields)}

    structure = [
        Issue(None, f.key, Severity.ERROR, f"required column '{f.key}' is missing")
        for f in fields
        if f.required and f.key not in df.columns
    ]
    required: list[Issue] = []
    types: list[Issue] = []
    rules: list[Issue] = []
    unique: list[Issue] = []
    for f in present:
        required.extend(_check_required(work, f))
        types.extend(_check_type(work, f))
        rules.extend(_check_rules(work, f))
        if f.unique:
            unique.extend(_check_unique(work, f))
    cross: list[Issue] = []
    for rule in cross_rules:
        cross.extend(_check_balance_continuity(work, rule))

    out = structure
    for group in (required, types, rules, unique, cross):
        # stable sort: keeps rule order within the same (row, field)
        out += sorted(group, key=lambda i: (i.row_index, pos.get(i.field, len(pos))))
    return out


def coerce(df: pl.DataFrame, fields: list[FieldDef]) -> pl.DataFrame:
    """Return a NEW typed DataFrame with one column per template field, in fields order.

    date -> pl.Date, number/currency -> pl.Float64, text -> pl.Utf8 (stripped),
    bool -> pl.Boolean. Missing optional columns -> all-null column of that type.
    Only call on data that passed validate() without errors (raises ValueError otherwise).
    """
    errors = [i for i in validate(df, fields) if i.severity == Severity.ERROR]
    if errors:
        preview = "; ".join(f"row {i.row_index} {i.field}: {i.message}" for i in errors[:5])
        raise ValueError(f"cannot coerce: {len(errors)} validation error(s), e.g. {preview}")
    present = [f for f in fields if f.key in df.columns]
    work = _parse(df, present)
    return pl.DataFrame(
        [
            work.get_column(_v(f.key)).alias(f.key)
            if f.key in df.columns
            else pl.Series(f.key, [None] * df.height, dtype=_dtype(f))
            for f in fields
        ]
    )


# --- internals ---------------------------------------------------------------


def _s(key: str) -> str:
    return f"{key}__s"  # stripped string, blank -> null


def _v(key: str) -> str:
    return f"{key}__v"  # typed value, null if blank or not coercible


def _rules(f: FieldDef) -> dict:
    return f.rules or {}


def _date_format(f: FieldDef) -> str:
    return _rules(f).get("date_format") or _ISO


def _dtype(f: FieldDef) -> pl.DataType:
    return {
        "date": pl.Date,
        "number": pl.Float64,
        "currency": pl.Float64,
        "text": pl.Utf8,
        "bool": pl.Boolean,
    }[f.data_type]


def _check_definitions(fields: list[FieldDef], cross_rules: list[dict]) -> None:
    for f in fields:
        if f.data_type not in _DATA_TYPES:
            raise ValueError(f"field '{f.key}': unknown data_type '{f.data_type}'")
        unknown = set(_rules(f)) - _RULE_KEYS
        if unknown:
            raise ValueError(f"field '{f.key}': unknown rule(s) {sorted(unknown)}")
    for rule in cross_rules:
        if rule.get("kind") not in _CROSS_KINDS:
            raise ValueError(f"unknown cross-rule kind '{rule.get('kind')}'")


def _typed_expr(f: FieldDef) -> pl.Expr:
    s = pl.col(_s(f.key))
    if f.data_type == "date":
        return s.str.to_date(_date_format(f), strict=False)
    if f.data_type in ("number", "currency"):
        n = s.cast(pl.Float64, strict=False)
        return pl.when(n.is_finite()).then(n).otherwise(None)
    if f.data_type == "bool":
        low = s.str.to_lowercase()
        return (
            pl.when(low.is_in(_TRUE))
            .then(True)
            .when(low.is_in(_FALSE))
            .then(False)
            .otherwise(None)
            .cast(pl.Boolean)
        )
    return s


def _parse(df: pl.DataFrame, fields: list[FieldDef]) -> pl.DataFrame:
    """Row index + stripped string + typed value per field. Input is not mutated."""
    stripped = [
        pl.col(f.key).cast(pl.Utf8).str.strip_chars().replace("", None).alias(_s(f.key))
        for f in fields
    ]
    base = df.select(pl.int_range(pl.len(), dtype=pl.Int64).alias(_IDX), *stripped)
    return base.with_columns([_typed_expr(f).alias(_v(f.key)) for f in fields])


def _check_required(work: pl.DataFrame, f: FieldDef) -> list[Issue]:
    if not f.required:
        return []
    rows = work.filter(pl.col(_s(f.key)).is_null()).get_column(_IDX).to_list()
    return [
        Issue(i, f.key, Severity.ERROR, f"row {i}: required field '{f.key}' is empty") for i in rows
    ]


def _expected(f: FieldDef) -> str:
    if f.data_type == "date":
        return f"a date in format '{_date_format(f)}'"
    if f.data_type in ("number", "currency"):
        return "a dot-decimal number (e.g. 1500000.00)"
    if f.data_type == "bool":
        return "a boolean (true/false/1/0/yes/no/ya/tidak)"
    return "text"


def _check_type(work: pl.DataFrame, f: FieldDef) -> list[Issue]:
    bad = work.filter(pl.col(_s(f.key)).is_not_null() & pl.col(_v(f.key)).is_null())
    return [
        Issue(i, f.key, Severity.ERROR, f"row {i}: '{f.key}' value '{s}' is not {_expected(f)}")
        for i, s in bad.select(_IDX, _s(f.key)).iter_rows()
    ]


def _bound(f: FieldDef, value) -> float | date:
    if f.data_type == "date":
        return value if isinstance(value, date) else datetime.strptime(value, _ISO).date()
    if f.data_type in ("number", "currency"):
        return float(value)
    raise ValueError(f"field '{f.key}': min/max not supported for data_type '{f.data_type}'")


def _check_rules(work: pl.DataFrame, f: FieldDef) -> list[Issue]:
    r = _rules(f)
    s, v = pl.col(_s(f.key)), pl.col(_v(f.key))
    checks: list[tuple[pl.Expr, str]] = []  # (violation mask, reason)
    if "min" in r:
        checks.append((v < _bound(f, r["min"]), f"is below the minimum {r['min']}"))
    if "max" in r:
        checks.append((v > _bound(f, r["max"]), f"is above the maximum {r['max']}"))
    if "regex" in r:
        mask = ~s.str.contains(f"^(?:{r['regex']})$")
        checks.append((mask, f"does not match the pattern {r['regex']!r}"))
    if "in" in r:
        allowed = r["in"]
        if f.data_type in ("number", "currency"):
            mask = ~v.is_in([float(a) for a in allowed])
        else:
            mask = ~s.is_in([str(a) for a in allowed])
        checks.append((mask, f"is not one of the allowed values {allowed}"))
    # date_format is enforced by the type check.

    issues: list[Issue] = []
    valid = v.is_not_null()
    for mask, reason in checks:
        bad = work.filter(valid & mask).select(_IDX, _s(f.key))
        issues += [
            Issue(i, f.key, Severity.ERROR, f"row {i}: '{f.key}' value '{val}' {reason}")
            for i, val in bad.iter_rows()
        ]
    return issues


def _check_unique(work: pl.DataFrame, f: FieldDef) -> list[Issue]:
    v = _v(f.key)
    dups = (
        work.filter(pl.col(v).is_not_null() & pl.col(v).is_duplicated())
        .with_columns(pl.col(_IDX).sort().over(v, mapping_strategy="join").alias("__group"))
        .select(_IDX, _s(f.key), "__group")
    )
    issues = []
    for i, val, group in dups.iter_rows():
        others = [g for g in group if g != i]
        listed = ", ".join(str(g) for g in others[:_MAX_LISTED_ROWS])
        if len(others) > _MAX_LISTED_ROWS:
            listed += f" (+{len(others) - _MAX_LISTED_ROWS} more)"
        msg = f"row {i}: '{f.key}' value '{val}' must be unique but also appears in row(s) {listed}"
        issues.append(Issue(i, f.key, Severity.ERROR, msg))
    return issues


def _check_balance_continuity(work: pl.DataFrame, rule: dict) -> list[Issue]:
    amount, direction, balance = rule["amount"], rule["direction"], rule["balance"]
    debit, credit = rule.get("debit_value", "D"), rule.get("credit_value", "K")
    severity = Severity(rule.get("severity", "warning"))
    if not all(_v(c) in work.columns for c in (amount, direction, balance)):
        return []  # missing columns are reported by the structure check (or optional)

    amt, dirn, bal = pl.col(_v(amount)), pl.col(_v(direction)), pl.col(_v(balance))
    prev = bal.shift(1)
    expected = (
        pl.when(dirn == debit)
        .then(prev - amt)
        .when(dirn == credit)
        .then(prev + amt)
        .otherwise(None)
    )
    rows = (
        work.with_columns(prev.alias("__prev"), expected.alias("__expected"))
        .filter(
            pl.col("__expected").is_not_null()
            & bal.is_not_null()
            & ((bal - pl.col("__expected")).abs().round(6) > _TOLERANCE)
        )
        .select(_IDX, _v(balance), "__prev", _v(direction), _v(amount), "__expected")
    )
    issues = []
    for i, b, p, d, a, e in rows.iter_rows():
        kind = "debit" if d == debit else "credit"
        msg = (
            f"row {i}: '{balance}' {b:.2f} does not follow from previous balance {p:.2f} "
            f"and {kind} '{amount}' {a:.2f} (expected {e:.2f}, difference {b - e:+.2f})"
        )
        issues.append(Issue(i, balance, severity, msg))
    return issues
