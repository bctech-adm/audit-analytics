import polars as pl
import pytest

from audit_engine.mapping.transformer import transform


def rule(src, tgt, **t):
    return {"source_column": src, "target_field": tgt, "transform": t}


def one(vals, **t):
    df = pl.DataFrame({"c": vals}, schema={"c": pl.Utf8})
    return transform(df, [rule("c", "x", **t)])["x"].to_list()


def test_rename_trims_and_nulls():
    assert one([" a ", "", None, "  "], kind="rename") == ["a", None, None, None]


def test_number_id_and_en():
    id_ = {"kind": "number", "decimal": ",", "thousands": "."}
    en = {"kind": "number", "decimal": ".", "thousands": ","}
    vals = ["1.000.000,50", "1.500.000,00", "-2.500,5", "(10,00)", "Rp 1.000", "100", "abc", None]
    assert one(vals, **id_) == [
        "1000000.5",
        "1500000.0",
        "-2500.5",
        "-10.0",
        "1000.0",
        "100.0",
        "abc",
        None,
    ]
    assert one(["1,500,000.00", "0.25", "1.000"], **en) == ["1500000.0", "0.25", "1.0"]


def test_number_bad_grouping_passthrough():
    # "1.5" with "." as thousands must not become 15
    assert one(["1.5"], kind="number", decimal=",", thousands=".") == ["1.5"]


def test_date():
    vals = ["02/01/2026", "31/12/2026", "bad", "2026-01-02"]
    assert one(vals, kind="date", format="%d/%m/%Y") == [
        "2026-01-02",
        "2026-12-31",
        "bad",
        "2026-01-02",
    ]
    assert one(["2026-01-31T10:00:00"], kind="date", format="%Y-%m-%dT%H:%M:%S") == ["2026-01-31"]


def test_map_keeps_unmapped():
    values = {"DB": "D", "CR": "K"}
    assert one(["DB", "cr", "X", None], kind="map", values=values) == ["D", "K", "X", None]


def test_debit_credit():
    df = pl.DataFrame(
        {
            "Debit": ["1.500,00", None, "", "x", "0,00"],
            "Kredit": [None, "2.000,00", None, None, None],
        },
        schema={"Debit": pl.Utf8, "Kredit": pl.Utf8},
    )
    base = {"debit": "Debit", "credit": "Kredit", "decimal": ",", "thousands": "."}
    out = transform(
        df,
        [
            {
                "source_column": None,
                "target_field": "amount",
                "transform": {"kind": "debit_credit_amount", **base},
            },
            {
                "source_column": None,
                "target_field": "direction",
                "transform": {
                    "kind": "debit_credit_direction",
                    **base,
                    "debit_value": "D",
                    "credit_value": "K",
                },
            },
        ],
    )
    assert out["amount"].to_list() == ["1500.0", "2000.0", None, "x", "0.0"]
    assert out["direction"].to_list() == ["D", "K", None, "x", None]


def test_output_shape_order_and_input_untouched():
    df = pl.DataFrame({"a": ["1"], "b": ["2"]})
    out = transform(df, [rule("b", "y", kind="rename"), rule("a", "x", kind="rename")])
    assert out.columns == ["y", "x"]
    assert out.dtypes == [pl.Utf8, pl.Utf8]
    assert df.columns == ["a", "b"]


def test_errors():
    df = pl.DataFrame({"a": ["1"]})
    with pytest.raises(ValueError):
        transform(df, [rule("a", "x", kind="nope")])
    with pytest.raises(ValueError):
        transform(df, [rule("zz", "x", kind="rename")])
    with pytest.raises(ValueError):
        transform(df, [rule("a", "x", kind="rename"), rule("a", "x", kind="rename")])
    with pytest.raises(ValueError):
        transform(df, [rule(None, "x", kind="debit_credit_amount", debit="p", credit="q")])
