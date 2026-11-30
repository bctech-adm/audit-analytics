"""Unit tests for the Phase-2 audit tests (tiny fixtures, expected findings)."""

import json
from datetime import date

import polars as pl

from audit_engine._types import Severity
from audit_engine.tests.aging import aging
from audit_engine.tests.fuzzy_duplicates import fuzzy_duplicates
from audit_engine.tests.gaps_dates import gaps_dates
from audit_engine.tests.join_match import join_match
from audit_engine.tests.outliers import outliers
from audit_engine.tests.registry import all_tests
from audit_engine.tests.sampling_mus import sampling_mus
from audit_engine.tests.sampling_random import sampling_random
from audit_engine.tests.stratification import stratification
from audit_engine.tests.summarization import summarization


def _json_ok(findings):
    for f in findings:
        json.dumps(f.data, default=str)


def test_all_registered():
    for code in [
        "fuzzy_duplicates",
        "aging",
        "stratification",
        "summarization",
        "outliers",
        "sampling_random",
        "sampling_mus",
        "gaps_dates",
        "join_match",
    ]:
        assert code in all_tests()


def test_fuzzy_duplicates_groups_similar_names():
    df = pl.DataFrame(
        {
            "row_index": [10, 11, 12, 13],
            "vendor": ["Acme Corp.", "ACME Corp", "Acme  Corp", "Zeta Ltd"],
        }
    )
    out = fuzzy_duplicates(df, {"party": "vendor"}, {})
    assert len(out) == 1
    assert out[0].severity == Severity.WARNING
    assert out[0].row_refs == [10, 11, 12]
    _json_ok(out)


def test_fuzzy_duplicates_threshold_and_none():
    df = pl.DataFrame({"v": ["Alpha Trading", "Alpha Tradng", "Omega"]})
    assert len(fuzzy_duplicates(df, {"party": "v"}, {})) == 1
    assert fuzzy_duplicates(df, {"party": "v"}, {"threshold": 100}) == []


def test_aging_buckets():
    df = pl.DataFrame(
        {
            "row_index": [0, 1, 2],
            "d": [date(2024, 3, 31), date(2024, 3, 1), date(2023, 12, 1)],
            "amt": [100.0, 50.0, 25.0],
        }
    )
    out = aging(df, {"date": "d", "amount": "amt"}, {})
    by = {f.data["bucket"]: f for f in out}
    assert by["0-30"].row_refs == [0, 1]
    assert by["91+"].row_refs == [2]
    assert by["91+"].data["total"] == 25.0
    assert sum(f.data["count"] for f in out) == 3
    _json_ok(out)


def test_stratification_bands():
    df = pl.DataFrame({"a": [5.0, 50.0, 500.0, 600.0]})
    out = stratification(df, {"amount": "a"}, {"bands": [10, 100]})
    counts = [f.data["count"] for f in out]
    assert counts == [1, 1, 2]
    assert out[2].row_refs == [2, 3]
    assert all(f.severity == Severity.INFO for f in out)
    _json_ok(out)


def test_stratification_default_runs():
    df = pl.DataFrame({"a": [1.0, 2.0, 3.0, 10.0]})
    out = stratification(df, {"amount": "a"}, {})
    assert sum(f.data["count"] for f in out) == 4


def test_summarization_groups():
    df = pl.DataFrame({"row_index": [0, 1, 2], "c": ["x", "y", "x"], "a": [1.0, 2.0, 3.0]})
    out = summarization(df, {"category": "c", "amount": "a"}, {})
    assert [f.data["key"] for f in out] == ["x", "y"]
    assert out[0].data["total"] == 4.0
    assert out[0].row_refs == [0, 2]
    _json_ok(out)


def test_summarization_without_amount():
    df = pl.DataFrame({"c": ["x", "x"]})
    out = summarization(df, {"category": "c"}, {})
    assert out[0].data == {"key": "x", "count": 2}


def test_outliers_iqr_and_zscore():
    df = pl.DataFrame(
        {"row_index": list(range(8)), "a": [10.0, 11.0, 10.0, 12.0, 11.0, 10.0, 12.0, 1000.0]}
    )
    out = outliers(df, {"amount": "a"}, {})
    assert len(out) == 1 and out[0].row_refs == [7]
    assert out[0].severity == Severity.WARNING
    z = outliers(df, {"amount": "a"}, {"method": "zscore", "z": 2})
    assert z[0].row_refs == [7]
    _json_ok(out + z)


def test_outliers_none():
    df = pl.DataFrame({"a": [1.0, 2.0, 3.0, 4.0, 5.0]})
    assert outliers(df, {"amount": "a"}, {}) == []


def test_sampling_random_repeatable():
    df = pl.DataFrame({"row_index": list(range(100, 150))})
    a = sampling_random(df, {}, {"n": 5, "seed": 7})
    b = sampling_random(df, {}, {"n": 5, "seed": 7})
    assert a[0].row_refs == b[0].row_refs
    assert len(a[0].row_refs) == 5
    assert all(100 <= r < 150 for r in a[0].row_refs)
    assert a[0].data["seed"] == 7
    assert len(sampling_random(df, {}, {})[0].row_refs) == 25


def test_sampling_mus_picks_high_value_and_is_repeatable():
    df = pl.DataFrame({"row_index": list(range(6)), "a": [1.0, 1.0, 1000.0, 1.0, 1.0, 1.0]})
    p = {"n": 2, "seed": 1}
    a = sampling_mus(df, {"amount": "a"}, p)
    assert 2 in a[0].row_refs
    assert a[0].data["interval"] == 1005 / 2
    assert a[0].data["high_value_items"] == 1
    assert a == sampling_mus(df, {"amount": "a"}, p)
    _json_ok(a)


def test_gaps_dates_missing_days_and_months():
    df = pl.DataFrame({"d": [date(2024, 1, 1), date(2024, 1, 2), date(2024, 1, 5)]})
    out = gaps_dates(df, {"date": "d"}, {})
    assert out[0].data["missing"] == ["2024-01-03", "2024-01-04"]
    dm = pl.DataFrame({"d": [date(2024, 1, 15), date(2024, 4, 2), date(2024, 4, 9)]})
    out = gaps_dates(dm, {"date": "d"}, {"period": "month", "report_duplicates": True})
    assert out[0].data["missing"] == ["2024-02", "2024-03"]
    assert out[1].row_refs == [1, 2]
    _json_ok(out)


def test_join_match_both_sides():
    df = pl.DataFrame({"row_index": [0, 1, 2], "inv": ["A", "B", "C"]})
    other = [{"ref": "B"}, {"ref": "D"}]
    out = join_match(df, {"id": "inv"}, {"other_rows": other, "other_id_key": "ref"})
    assert out[0].row_refs == [0, 2]
    assert out[1].data["ids"] == ["D"]
    assert join_match(df, {"id": "inv"}, {}) == []
    _json_ok(out)
