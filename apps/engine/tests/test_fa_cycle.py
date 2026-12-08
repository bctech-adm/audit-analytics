"""D1 fixed-asset cycle: template + fa_depreciation_recalc + fa_additions_disposals."""

import json
from datetime import date
from pathlib import Path

import polars as pl
import pytest

from audit_engine._types import Severity
from audit_engine.tests._fa import check_params, months_through
from audit_engine.tests.fa_additions_disposals import fa_additions_disposals
from audit_engine.tests.fa_depreciation_recalc import fa_depreciation_recalc
from audit_engine.tests.registry import all_tests, required_roles
from audit_engine.validation.validator import FieldDef, validate

SEED = Path(__file__).parent / "../../../db/seed/templates"
TPL = json.loads((SEED / "fixed-asset-register.v1.json").read_text(encoding="utf-8"))
ROLES = TPL["roles"]
COLS = [
    "asset_no", "description", "acquisition_date", "cost", "useful_life_months", "residual_value",
    "method", "depreciation", "accumulated_depreciation", "disposal_date", "disposal_proceeds",
    "gain_loss",
]  # fmt: skip
SCHEMA = {
    "asset_no": pl.String, "description": pl.String, "acquisition_date": pl.Date,
    "cost": pl.Float64, "useful_life_months": pl.Float64, "residual_value": pl.Float64,
    "method": pl.String, "depreciation": pl.Float64, "accumulated_depreciation": pl.Float64,
    "disposal_date": pl.Date, "disposal_proceeds": pl.Float64, "gain_loss": pl.Float64,
}  # fmt: skip
D = date
P = {"period_start": "2026-01-01", "as_of": "2026-12-31"}


def _far(rows):
    return pl.DataFrame(
        [dict(zip(COLS, r, strict=True)) for r in rows], schema=SCHEMA
    ).with_row_index("row_index", offset=1)


FAR = _far(
    [
        # land: not depreciated
        ("L1", "Tanah", D(2020, 1, 10), 1_000_000.0, None, None, None, 0.0, 0.0, None, None, None),
        # 10,000/month from Mar 2025: 22 months at Dec 2026, 12 in 2026
        ("K1", "Mobil", D(2025, 3, 14), 480_000.0, 48, None, "Garis Lurus", 120_000.0, 220_000.0,
         None, None, None),
        # addition Jul 2026: 6 months = 60,000; register says 50,000
        ("M1", "Mesin", D(2026, 7, 1), 120_000.0, 12, None, None, 50_000.0, 60_000.0,
         None, None, None),
        # disposed 15 Apr 2026: depreciated Jan 2025-Mar 2026 = 15 months, NBV 90,000, gain 10,000
        ("K2", "Truk", D(2025, 1, 1), 240_000.0, 24, None, None, 30_000.0, 150_000.0,
         D(2026, 4, 15), 100_000.0, 10_000.0),
        # fully depreciated before the period
        ("F1", "Laptop", D(2023, 1, 1), 60_000.0, 12, None, None, 0.0, 60_000.0, None, None, None),
        ("S1", "Gedung", D(2024, 1, 1), 500_000.0, 240, None, "Saldo Menurun", 50_000.0, 140_000.0,
         None, None, None),
        ("X1", "Mesin baru", D(2027, 1, 5), 70_000.0, 12, None, None, None, None, None, None, None),
    ]
)  # fmt: skip


def _kind(findings, kind):
    return [f for f in findings if f.data["kind"] == kind]


def test_template_and_registry():
    keys = {f["key"] for f in TPL["fields"]}
    assert set(ROLES.values()) <= keys
    assert {"fa_depreciation_recalc", "fa_additions_disposals"} <= set(all_tests())
    assert set(TPL["default_tests"]) == {"fa_depreciation_recalc", "fa_additions_disposals"}
    for code in TPL["default_tests"]:
        assert set(required_roles(code)) <= set(ROLES)


def test_months_through_conventions():
    acq = D(2025, 3, 14)
    assert months_through(acq, D(2025, 12, 31), None, 48, "acquisition") == 10
    assert months_through(acq, D(2025, 12, 31), None, 48, "next") == 9
    assert months_through(acq, D(2030, 12, 31), None, 48, "acquisition") == 48
    assert months_through(acq, D(2026, 12, 31), D(2026, 4, 15), 48, "acquisition") == 13
    assert months_through(acq, D(2025, 2, 28), None, 48, "acquisition") == 0


def test_depreciation_recalc():
    out = fa_depreciation_recalc(FAR, ROLES, P)
    s = out[0].data
    assert s["recalculated"] == 5  # L1 K1 M1 K2 F1 (X1 after as_of, S1 not straight line)
    assert s["not_recalculated"] == 1
    assert s["fully_depreciated"] == 1
    assert s["expected_charge"] == 120_000 + 60_000 + 30_000
    diffs = _kind(out, "difference")
    assert [f.data["asset"] for f in diffs] == ["M1"]
    m1 = diffs[0]
    assert m1.severity == Severity.WARNING
    assert m1.row_refs == [3]
    assert (m1.data["charge_diff"], m1.data["accum_diff"]) == (-10_000, 0)
    assert [f.data["asset"] for f in _kind(out, "not_recalculated")] == ["S1"]


def test_depreciation_residual_and_tolerance():
    far = _far([("A", None, D(2026, 1, 1), 1_300.0, 12, 100.0, None, 1_200.5, 1_200.5,
                 None, None, None)])  # fmt: skip
    assert _kind(fa_depreciation_recalc(far, ROLES, P), "difference") == []
    out = fa_depreciation_recalc(far, ROLES, P | {"tolerance": 0.1})
    assert _kind(out, "difference")[0].data["expected_charge"] == 1_200


def test_depreciation_without_client_columns():
    far = FAR.drop("depreciation", "accumulated_depreciation")
    roles = {k: v for k, v in ROLES.items() if k not in ("depreciation", "accum")}
    out = fa_depreciation_recalc(far, roles, P)
    assert _kind(out, "difference") == []
    assert out[0].data["has_client_charge"] is False
    assert out[0].data["expected_charge"] == 210_000


def test_depreciation_bad_params():
    with pytest.raises(ValueError):
        fa_depreciation_recalc(FAR, ROLES, {"period_start": "2027-01-01", "as_of": "2026-12-31"})
    with pytest.raises(ValueError):
        fa_depreciation_recalc(FAR, ROLES, P | {"first_month": "half"})


def test_additions_disposals_rollforward():
    out = fa_additions_disposals(FAR, ROLES, P)
    s = out[0].data
    assert (s["opening_count"], s["opening_cost"]) == (
        5,
        1_000_000 + 480_000 + 240_000 + 60_000 + 500_000,
    )
    assert (s["additions_count"], s["additions_cost"]) == (1, 120_000)
    assert (s["disposals_count"], s["disposals_cost"]) == (1, 240_000)
    assert s["closing_cost"] == s["opening_cost"] + 120_000 - 240_000
    assert s["closing_count"] == 5
    add = _kind(out, "addition")
    assert [(f.data["asset"], f.data["basis"], f.severity) for f in add] == [
        ("M1", "vouch", Severity.WARNING)
    ]
    disp = _kind(out, "disposal")[0]
    assert disp.severity == Severity.INFO
    assert (disp.data["nbv"], disp.data["expected_gain_loss"], disp.data["gain_loss_diff"]) == (
        90_000,
        10_000,
        0,
    )
    assert [(f.data["asset"], f.data["basis"]) for f in _kind(out, "anomaly")] == [
        ("X1", "acquired_after_as_of")
    ]


def test_additions_threshold_and_disposal_fallback():
    far = FAR.with_columns(
        pl.when(pl.col("asset_no") == "K2").then(None).otherwise(pl.col("accumulated_depreciation"))
        .alias("accumulated_depreciation"),
        pl.when(pl.col("asset_no") == "K2").then(0.0).otherwise(pl.col("gain_loss")).alias("gain_loss"),
    )  # fmt: skip
    out = fa_additions_disposals(far, ROLES, P | {"threshold": 200_000})
    assert _kind(out, "addition")[0].data["basis"] == "below_threshold"
    disp = _kind(out, "disposal")[0]
    assert disp.data["accum_source"] == "recalculated"
    assert disp.data["accum_at_disposal"] == 150_000
    assert disp.data["gain_loss_diff"] == -10_000
    assert disp.severity == Severity.WARNING


def test_register_anomalies():
    far = _far(
        [
            ("A", None, D(2026, 5, 1), 10.0, 12, None, None, None, None, D(2026, 4, 1), None, None),
            ("B", None, D(2024, 1, 1), 10.0, 12, None, None, None, None, D(2025, 6, 1), None, None),
            ("C", None, D(2024, 1, 1), 10.0, 12, None, None, None, None, None, 5.0, None),
            ("E", None, D(2024, 1, 1), 10.0, 12, None, None, None, None, D(2027, 2, 1), None, None),
        ]
    )  # fmt: skip
    out = fa_additions_disposals(far, ROLES, P)
    got = {(f.data["asset"], f.data["basis"], f.severity) for f in _kind(out, "anomaly")}
    assert got == {
        ("A", "disposal_before_acquisition", Severity.WARNING),
        ("B", "disposed_before_period", Severity.INFO),
        ("C", "proceeds_without_disposal", Severity.WARNING),
        ("E", "disposed_after_as_of", Severity.WARNING),
    }
    assert out[0].data["disposals_count"] == 0
    assert out[0].data["opening_count"] == 2  # C, E


def test_default_period_from_register():
    far = FAR.filter(pl.col("asset_no") != "X1")
    s = fa_additions_disposals(far, ROLES, {})[0].data
    assert (s["period_start"], s["as_of"]) == ("2026-01-01", "2026-07-01")


def test_empty_register():
    assert fa_depreciation_recalc(FAR.clear(), ROLES, P) == []
    assert fa_additions_disposals(FAR.clear(), ROLES, P) == []


def test_check_params_shared_by_both_tests():
    check_params(P | {"first_month": "next"})
    check_params({"as_of": "2026-12-31"})  # period_start from the data: not checkable here
    for bad in (P | {"first_month": "Next"}, {"period_start": "2027-01-01", "as_of": "2026-12-31"}):
        with pytest.raises(ValueError):
            check_params(bad)
        with pytest.raises(ValueError):
            fa_additions_disposals(FAR, ROLES, bad)


def test_cost_equal_residual_is_not_fully_depreciated():
    far = _far([("A", None, D(2026, 12, 1), 100.0, 12, 100.0, None, 0.0, 0.0, None, None, None)])
    s = fa_depreciation_recalc(far, ROLES, P)[0].data
    assert (s["fully_depreciated"], s["difference_count"]) == (0, 0)


def test_life_months_must_be_whole_months():
    spec = next(f for f in TPL["fields"] if f["key"] == "useful_life_months")
    field = FieldDef(spec["key"], spec["data_type"], rules=spec["rules"])
    df = pl.DataFrame({"useful_life_months": ["48", "48.0", "0", None, "0.5", "47,6"]})
    bad = sorted(i.row_index for i in validate(df, [field]))  # 0-based, type issues first
    assert bad == [4, 5]
