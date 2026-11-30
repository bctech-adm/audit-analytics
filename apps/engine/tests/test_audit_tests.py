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
