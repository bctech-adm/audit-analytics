"""Audit adjustments: balance check and adjusted TB = TB + posted entries."""

import pytest

from audit_engine.adjustments import adjusted_tb, check_lines

TB = [
    {"account": "1101", "name": "Kas", "closing": 1000.10},
    {"account": "4101", "name": "Penjualan", "closing": -5000},
    {"account": "6101", "name": "Beban Gaji", "closing": 2000},
]


def _ln(account, debit=0, credit=0):
    return {"account": account, "debit": debit, "credit": credit}


def test_balanced_entry_passes():
    check_lines([_ln("6101", debit=0.1), _ln("6102", debit=0.2), _ln("2101", credit=0.3)])


@pytest.mark.parametrize(
    "lines, msg",
    [
        ([_ln("6101", debit=100)], "minimal dua"),
        ([_ln("6101", debit=100), _ln("2101", credit=99.99)], "tidak seimbang"),
        ([_ln("6101", debit=100, credit=100), _ln("2101", credit=0)], "salah satu"),
        ([_ln("6101"), _ln("2101")], "salah satu"),
        ([_ln("", debit=1), _ln("2101", credit=1)], "akun"),
        ([_ln("6101", debit=-1), _ln("2101", debit=-1)], "negatif"),
    ],
)
def test_bad_entry_rejected(lines, msg):
    with pytest.raises(ValueError, match=msg):
        check_lines(lines)


def test_adjusted_tb_is_tb_plus_posted_entries():
    entries = [
        {"type": "AJE", "lines": [_ln("6101", debit=250), _ln("2103", credit=250)]},
        {"type": "RJE", "lines": [_ln("6102", debit=500), _ln("6101", credit=500)]},
        {"type": "PAJE", "lines": [_ln("4101", debit=75), _ln("1101", credit=75)]},
    ]
    rows = {r["account"]: r for r in adjusted_tb(TB, entries)}
    assert list(rows) == ["1101", "2103", "4101", "6101", "6102"]
    assert rows["6101"] == {"account": "6101", "name": "Beban Gaji", "unadjusted": 2000.0,
                            "aje": 250.0, "rje": -500.0, "adjusted": 1750.0, "paje": 0.0}  # fmt: skip
    assert rows["2103"] | {} == {**rows["2103"], "name": None, "unadjusted": 0.0,
                                 "adjusted": -250.0}  # fmt: skip
    # passed entries are listed but never posted
    assert rows["1101"]["paje"] == -75.0 and rows["1101"]["adjusted"] == 1000.1
    # balanced entries keep the TB total unchanged
    assert round(sum(r["adjusted"] for r in rows.values()), 2) == round(
        sum(r["closing"] for r in TB), 2
    )


def test_no_entries_leaves_tb_unchanged():
    assert [r["adjusted"] for r in adjusted_tb(TB, [])] == [1000.1, -5000.0, 2000.0]
