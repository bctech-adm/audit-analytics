from datetime import date

import polars as pl
import pytest
from audit_engine._types import Finding, Severity

from worker.jobs import build_frame, finding_row, severity_counts

FIELDS = [
    {"key": "doc_no", "data_type": "text"},
    {"key": "transaction_date", "data_type": "date"},
    {"key": "amount", "data_type": "currency"},
    {"key": "qty", "data_type": "number"},
    {"key": "posted", "data_type": "bool"},
]


def test_build_frame_types_and_values():
    rows = [
        {
            "row_index": 0,
            "data": {
                "doc_no": "A1",
                "transaction_date": "2024-01-31",
                "amount": 10,
                "qty": 1.5,
                "posted": True,
            },
        },
        {
            "row_index": 1,
            "data": {
                "doc_no": None,
                "transaction_date": None,
                "amount": 2.25,
                "qty": None,
                "posted": None,
            },
        },
    ]
    df = build_frame(rows, FIELDS)
    assert df.schema == pl.Schema(
        {
            "row_index": pl.Int64,
            "doc_no": pl.Utf8,
            "transaction_date": pl.Date,
            "amount": pl.Float64,
            "qty": pl.Float64,
            "posted": pl.Boolean,
        }
    )
    assert df.row(0) == (0, "A1", date(2024, 1, 31), 10.0, 1.5, True)
    assert df.row(1) == (1, None, None, 2.25, None, None)


def test_build_frame_missing_key_is_null():
    df = build_frame([{"row_index": 0, "data": {}}], FIELDS)
    assert df.row(0) == (0, None, None, None, None, None)


def test_build_frame_empty_keeps_schema():
    df = build_frame([], FIELDS)
    assert df.height == 0
    assert df.schema["transaction_date"] == pl.Date


def test_build_frame_rejects_bad_date():
    with pytest.raises(pl.exceptions.InvalidOperationError):
        build_frame([{"row_index": 0, "data": {"transaction_date": "31/01/2024"}}], FIELDS)


def test_build_frame_rejects_wrong_type():
    with pytest.raises((TypeError, pl.exceptions.PolarsError)):
        build_frame([{"row_index": 0, "data": {"amount": "abc"}}], FIELDS)


def test_finding_row_serialization():
    f = Finding(
        severity=Severity.WARNING,
        summary="s",
        row_refs=[1, 2],
        data={"when": date(2024, 1, 1), "n": 3},
    )
    code, sev, summary, refs, data = finding_row("duplicates", f)
    assert (code, sev, summary) == ("duplicates", "warning", "s")
    assert refs.obj == [1, 2]
    assert data.dumps(data.obj) == '{"when": "2024-01-01", "n": 3}'


def test_severity_counts():
    fs = [Finding(Severity.WARNING, "a"), Finding(Severity.WARNING, "b"), Finding("info", "c")]
    assert severity_counts(fs) == {"warning": 2, "info": 1}


def test_finding_row_nonfinite_numbers_become_null():
    import json

    from audit_engine._types import Finding, Severity

    from worker.jobs import finding_row

    row = finding_row(
        "x", Finding(Severity.INFO, "s", [1], {"a": float("nan"), "b": [float("inf"), 2.0]})
    )
    assert json.loads(row[4].dumps(row[4].obj)) == {"a": None, "b": [None, 2.0]}
