"""Unit tests for audit_engine.validation.validator. Run with: uv run pytest -q"""

from datetime import date

import polars as pl
import pytest

from audit_engine._types import Severity
from audit_engine.validation.validator import FieldDef, Issue, coerce, validate

BALANCE_RULE = {
    "kind": "balance_continuity",
    "amount": "amount",
    "direction": "direction",
    "balance": "balance",
    "debit_value": "D",
    "credit_value": "K",
    "severity": "warning",
}

BANK_FIELDS = [
    FieldDef("transaction_date", "date", required=True),
    FieldDef("doc_no", "text", required=True),
    FieldDef("description", "text", required=True),
    FieldDef("counterparty", "text"),
    FieldDef("amount", "currency", required=True, rules={"min": 0}),
    FieldDef("direction", "text", required=True, rules={"in": ["D", "K"]}),
    FieldDef("balance", "currency"),
]


def bank_df(balances: list[str | None]) -> pl.DataFrame:
    n = len(balances)
    return pl.DataFrame(
        {
            "transaction_date": [f"2026-01-0{i + 1}" for i in range(n)],
            "doc_no": [f"TRX-{i}" for i in range(n)],
            "description": ["x"] * n,
            "amount": ["100.0", "50.0", "25.5", "10"][:n],
            "direction": ["K", "D", "K", "D"][:n],
            "balance": balances,
        }
    )


def test_valid_bank_statement_has_no_issues():
    df = bank_df(["1100.0", "1050.0", "1075.5", "1065.5"])
    assert validate(df, BANK_FIELDS, [BALANCE_RULE]) == []


def test_balance_continuity_flags_broken_row_only():
    # row 2 should be 1050 + 25.5 = 1075.5; row 3 then continues from the reported 1080
    df = bank_df(["1100.0", "1050.0", "1080.0", "1070.0"])
    issues = validate(df, BANK_FIELDS, [BALANCE_RULE])
    assert len(issues) == 1
    issue = issues[0]
    assert (issue.row_index, issue.field, issue.severity) == (2, "balance", Severity.WARNING)
    assert "1075.50" in issue.message and "+4.50" in issue.message


def test_balance_continuity_skips_null_and_respects_tolerance_and_severity():
    # row 1 null -> row 1 and row 2 (previous null) skipped; row 3 off by 0.01 -> ok
    df = bank_df(["1100.0", None, "999.0", "988.99"])
    rule = {**BALANCE_RULE, "severity": "error"}
    assert validate(df, BANK_FIELDS, [rule]) == []
    df = bank_df(["1100.0", None, "999.0", "980.0"])
    issues = validate(df, BANK_FIELDS, [rule])
    assert [(i.row_index, i.severity) for i in issues] == [(3, Severity.ERROR)]


def test_balance_continuity_default_severity_is_warning():
    rule = {k: v for k, v in BALANCE_RULE.items() if k != "severity"}
    issues = validate(bank_df(["1100.0", "0"]), BANK_FIELDS, [rule])
    assert [i.severity for i in issues] == [Severity.WARNING]


def test_unknown_cross_rule_kind_raises():
    with pytest.raises(ValueError, match="unknown cross-rule kind"):
        validate(bank_df(["1"]), BANK_FIELDS, [{"kind": "nope"}])


def test_missing_required_column_is_column_level_error():
    df = pl.DataFrame({"a": ["1"]})
    fields = [FieldDef("a", "number"), FieldDef("b", "text", required=True), FieldDef("c", "text")]
    assert validate(df, fields) == [
        Issue(None, "b", Severity.ERROR, "required column 'b' is missing")
    ]


def test_required_blank_values_are_errors():
    df = pl.DataFrame({"a": ["x", None, "   ", ""]})
    issues = validate(df, [FieldDef("a", "text", required=True)])
    assert [i.row_index for i in issues] == [1, 2, 3]
    assert all("required" in i.message for i in issues)


def test_optional_blank_values_are_ok():
    df = pl.DataFrame({"a": [None, " "], "d": ["", None]})
    assert validate(df, [FieldDef("a", "number", rules={"min": 0}), FieldDef("d", "date")]) == []


def test_type_failures_quote_value():
    df = pl.DataFrame(
        {
            "d": ["2026-01-31", "31/01/2026", "2026-02-30"],
            "n": ["1500000.0", "-3.5", "1.500.000"],
            "b": ["YA", "tidak", "maybe"],
        }
    )
    fields = [FieldDef("d", "date"), FieldDef("n", "number"), FieldDef("b", "bool")]
    issues = validate(df, fields)
    assert [(i.row_index, i.field) for i in issues] == [(1, "d"), (2, "d"), (2, "n"), (2, "b")]
    assert "'31/01/2026'" in issues[0].message
    assert "'1.500.000'" in issues[2].message
    assert "'maybe'" in issues[3].message


def test_custom_date_format():
    df = pl.DataFrame({"d": ["31/01/2026", "2026-01-31"]})
    issues = validate(df, [FieldDef("d", "date", rules={"date_format": "%d/%m/%Y"})])
    assert [i.row_index for i in issues] == [1]
    assert "%d/%m/%Y" in issues[0].message


def test_min_max_regex_in_rules():
    df = pl.DataFrame(
        {
            "n": ["5", "-1", "11", "abc"],
            "code": ["AB12", "ab12", "AB123", "AB99"],
            "dir": ["D", "K", "X", "D"],
        }
    )
    fields = [
        FieldDef("n", "number", rules={"min": 0, "max": 10}),
        FieldDef("code", "text", rules={"regex": "[A-Z]{2}\\d{2}"}),
        FieldDef("dir", "text", rules={"in": ["D", "K"]}),
    ]
    issues = validate(df, fields)
    # type error first (row 3 'abc'), then rule errors ordered by row then field
    assert [(i.row_index, i.field) for i in issues] == [
        (3, "n"),
        (1, "n"),
        (1, "code"),
        (2, "n"),
        (2, "code"),
        (2, "dir"),
    ]
    assert "minimum" in issues[1].message and "'-1'" in issues[1].message
    assert "maximum" in issues[3].message
    assert "pattern" in issues[2].message
    assert "allowed" in issues[5].message and "'X'" in issues[5].message


def test_date_min_rule():
    df = pl.DataFrame({"d": ["2025-12-31", "2026-01-01"]})
    issues = validate(df, [FieldDef("d", "date", rules={"min": "2026-01-01"})])
    assert [i.row_index for i in issues] == [0]


def test_unique_flags_every_duplicate_row():
    df = pl.DataFrame({"id": ["A", "B", "A", " A ", None, None]})
    issues = validate(df, [FieldDef("id", "text", unique=True)])
    assert [i.row_index for i in issues] == [0, 2, 3]
    assert "2, 3" in issues[0].message
    assert "0, 3" in issues[1].message


def test_unique_numbers_compare_typed_values():
    df = pl.DataFrame({"n": ["1", "1.0", "2"]})
    issues = validate(df, [FieldDef("n", "number", unique=True)])
    assert [i.row_index for i in issues] == [0, 1]


def test_validate_does_not_mutate_input():
    df = pl.DataFrame({"a": [" x "]})
    before = df.clone()
    validate(df, [FieldDef("a", "text", unique=True)])
    coerce(df, [FieldDef("a", "text")])
    assert df.equals(before)


def test_coerce_types_and_missing_optional_column():
    df = bank_df(["1100.0", "1050.0"]).with_columns(
        pl.Series("flag", ["yes", "0"]), pl.Series("doc_no", [" TRX-1 ", "TRX-2"])
    )
    fields = [*BANK_FIELDS, FieldDef("flag", "bool")]
    out = coerce(df, fields)
    assert out.columns == [f.key for f in fields]
    assert out.schema["transaction_date"] == pl.Date
    assert out.schema["amount"] == pl.Float64
    assert out.schema["counterparty"] == pl.Utf8
    assert out.schema["flag"] == pl.Boolean
    assert out["transaction_date"].to_list() == [date(2026, 1, 1), date(2026, 1, 2)]
    assert out["amount"].to_list() == [100.0, 50.0]
    assert out["doc_no"].to_list() == ["TRX-1", "TRX-2"]
    assert out["counterparty"].to_list() == [None, None]
    assert out["flag"].to_list() == [True, False]


def test_coerce_raises_on_validation_errors():
    df = pl.DataFrame({"n": ["1", "x"]})
    with pytest.raises(ValueError, match="1 validation error"):
        coerce(df, [FieldDef("n", "number")])
