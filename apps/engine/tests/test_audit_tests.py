"""Smoke/unit tests for the core audit tests. Run with: uv run pytest -q"""

import polars as pl

from audit_engine.engine import run_audit
from audit_engine.tests.duplicates import duplicates
from audit_engine.tests.gaps import gaps


def test_duplicates_finds_repeated_ids():
    df = pl.DataFrame({"row_index": [0, 1, 2], "doc": ["A1", "A1", "B2"]})
    out = duplicates(df, roles={"id": "doc"}, params={"key_roles": ["id"]})
    assert len(out) == 1
    assert sorted(out[0].row_refs) == [0, 1]


def test_gaps_finds_missing_sequence():
    df = pl.DataFrame({"inv": ["INV-1", "INV-2", "INV-4"]})
    out = gaps(df, roles={"id": "inv"}, params={})
    assert len(out) == 1
    assert out[0].data["missing"] == [3]


def test_run_audit_orchestrates_registered_tests():
    df = pl.DataFrame({"row_index": [0, 1], "doc": ["X", "X"]})
    result = run_audit(df, roles={"id": "doc"}, test_codes=["duplicates"])
    assert len(result.results) == 1
    assert result.results[0].test_code == "duplicates"


def test_benford_counts_first_digits_exactly():
    from audit_engine.tests.benford import _first_digit_counts, benford

    s = pl.Series([1000.0, 1.0, 999.99, 20.5, -3000.0, 0.5, None])
    counts = _first_digit_counts(s)
    assert counts[1] == 2 and counts[9] == 1 and counts[2] == 1 and counts[3] == 1
    out = benford(pl.DataFrame({"amt": s}), roles={"amount": "amt"}, params={})
    assert len(out) == 1 and "over 5 values" in out[0].summary
