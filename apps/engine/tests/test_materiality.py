"""Materiality calculator: benchmarks from the TB via the confirmed FS map, OM/PM/trivial."""

import pytest

from audit_engine.materiality import benchmarks, calculate

FS_MAP = {"1101": "kas_setara_kas", "1501": "aset_tetap", "2101": "utang_usaha",
          "3101": "modal_saham", "3201": "saldo_laba", "4101": "pendapatan",
          "5101": "beban_pokok", "6101": "beban_umum", "8101": "beban_pajak"}  # fmt: skip
TB = [
    {"account": "1101", "closing": 300_000.10},
    {"account": "1501", "closing": 700_000},
    {"account": "2101", "closing": -250_000},
    {"account": "3101", "closing": -400_000},
    {"account": "3201", "closing": -150_000.10},
    {"account": "4101", "closing": -1_000_000},
    {"account": "5101", "closing": 600_000},
    {"account": "6101", "closing": 180_000},
    {"account": "8101", "closing": 20_000},
    {"account": "9999", "closing": 0},  # unmapped, zero: not reported
]


def test_benchmarks_from_confirmed_map():
    out = benchmarks(TB, FS_MAP)
    assert out["values"] == {
        "revenue": 1_000_000,
        "total_assets": 1_000_000.10,
        "profit_before_tax": 220_000,
        # share capital + retained earnings + current-year profit after tax (200k)
        "equity": 750_000.10,
    }
    assert out["unmapped_accounts"] == []


def test_unmapped_non_zero_accounts_listed_and_excluded():
    out = benchmarks([*TB, {"account": "1999", "closing": 5}], FS_MAP)
    assert out["unmapped_accounts"] == ["1999"]
    assert out["values"]["total_assets"] == 1_000_000.10


def test_calculate_om_pm_trivial():
    values = benchmarks(TB, FS_MAP)["values"]
    out = calculate(values, {"benchmark": "profit_before_tax", "pct": 5, "pm_pct": 75,
                             "trivial_pct": 5})  # fmt: skip
    assert (out["basis"], out["om"], out["pm"], out["trivial"]) == (220_000, 11_000, 8_250, 550)
    assert out["outside_typical"] == []


def test_calculate_flags_percentages_outside_typical_ranges():
    out = calculate({"revenue": 1_000_000}, {"benchmark": "revenue", "pct": 2, "pm_pct": 80,
                                             "trivial_pct": 3})  # fmt: skip
    assert out["om"] == 20_000 and out["outside_typical"] == ["pct", "pm_pct"]


@pytest.mark.parametrize(
    "params",
    [
        {"benchmark": "ebitda", "pct": 5, "pm_pct": 75, "trivial_pct": 5},
        {"benchmark": "revenue", "pct": 0, "pm_pct": 75, "trivial_pct": 5},
        {"benchmark": "revenue", "pct": 1, "pm_pct": 101, "trivial_pct": 5},
        {"benchmark": "equity", "pct": 1, "pm_pct": 75, "trivial_pct": 5},  # equity <= 0
    ],
)
def test_calculate_rejects_bad_input(params):
    with pytest.raises(ValueError):
        calculate({"revenue": 1_000_000, "equity": -5}, params)
