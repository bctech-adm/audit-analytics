"""D1 AR cycle: templates + ar_subsequent_receipts + ar_confirmation_sample."""

import json
from datetime import date
from pathlib import Path

import polars as pl

from audit_engine._types import Severity
from audit_engine.engine import run_audit
from audit_engine.tests.ar_confirmation_sample import ar_confirmation_sample
from audit_engine.tests.ar_subsequent_receipts import ar_subsequent_receipts
from audit_engine.tests.registry import all_tests, required_datasets, required_roles

SEED = Path(__file__).parent / "../../../db/seed/templates"
AR_ROLES = json.loads((SEED / "ar-open-items.v1.json").read_text(encoding="utf-8"))["roles"]
CR_ROLES = json.loads((SEED / "cash-receipts.v1.json").read_text(encoding="utf-8"))["roles"]


def _ar(rows):
    cols = ["customer_code", "customer_name", "invoice_no", "invoice_date", "amount"]
    return pl.DataFrame([dict(zip(cols, r, strict=True)) for r in rows]).with_row_index(
        "row_index", offset=1
    )


def _cr(rows):
    cols = ["receipt_date", "receipt_no", "customer_code", "invoice_no", "amount"]
    return pl.DataFrame([dict(zip(cols, r, strict=True)) for r in rows])


AR = _ar(
    [
        ("C1", "PT Satu", "I-1", date(2026, 10, 1), 100.0),
        ("C1", "PT Satu", "I-2", date(2026, 11, 1), 200.0),
        ("C2", "PT Dua", "I-3", date(2026, 12, 1), 300.0),
        ("C2", "PT Dua", "CN-1", date(2026, 12, 10), -50.0),
        ("C3", None, "I-4", date(2026, 12, 31), 1000.0),
    ]
)


def _run_receipts(receipts, **params):
    p = {"as_of": "2026-12-31", "_datasets": {"receipts": (_cr(receipts), CR_ROLES)}, **params}
    return ar_subsequent_receipts(AR, AR_ROLES, p)


def _kind(findings, kind):
    return [f for f in findings if f.data["kind"] == kind]


def test_templates_roles_cover_tests():
    assert {"ar_subsequent_receipts", "ar_confirmation_sample"} <= set(all_tests())
    for code in ("ar_subsequent_receipts", "ar_confirmation_sample", "aging"):
        assert set(required_roles(code)) <= set(AR_ROLES)
    assert required_datasets("ar_subsequent_receipts") == ["receipts"]
    assert {"date", "id", "party", "amount"} <= set(CR_ROLES)


def test_receipts_by_invoice_then_oldest_first():
    f = _run_receipts(
        [
            (date(2027, 1, 5), "R1", "C1", "I-2", 250.0),  # pays I-2 (200), 50 -> oldest (I-1)
            (date(2027, 1, 10), "R2", "C2", None, 100.0),  # FIFO on C2: I-3 partial
            (date(2026, 12, 31), "R0", "C3", "I-4", 1000.0),  # on as_of: not subsequent
            (date(2027, 3, 15), "R9", "C3", "I-4", 1000.0),  # after 60-day window
        ]
    )
    s = f[0].data
    assert s["kind"] == "summary"
    assert s["window_end"] == "2027-03-01"
    assert s["open_count"] == 4 and s["open_total"] == 1600.0
    assert s["collected_total"] == 350.0
    assert s["credit_items"] == 1 and s["credit_total"] == -50.0
    assert (s["receipts_in_window"], s["receipts_before_as_of"], s["receipts_after_window"]) == (
        2,
        1,
        1,
    )
    un = {x.data["invoice"]: x for x in _kind(f, "uncollected")}
    assert set(un) == {"I-1", "I-3", "I-4"}
    assert un["I-1"].data["remaining"] == 50.0 and un["I-1"].data["status"] == "partial"
    assert un["I-3"].data["collected"] == 100.0
    assert un["I-4"].data["status"] == "none" and un["I-4"].row_refs == [5]
    assert all(x.severity == Severity.WARNING for x in un.values())
    assert not _kind(f, "unapplied")


def test_unapplied_cash_and_unknown_customer():
    f = _run_receipts(
        [
            (date(2027, 1, 5), "R1", "C1", None, 400.0),  # 100 over C1's open 300
            (date(2027, 1, 6), "R2", "C9", None, 70.0),  # no open invoice at all
            (date(2027, 1, 7), "R3", "C2", "I-4", 10.0),  # I-4 belongs to C3 -> C2 FIFO
        ],
        window_days=30,
    )
    un = {x.data["customer"]: x for x in _kind(f, "unapplied")}
    assert un["C1"].data["amount"] == 100.0 and un["C1"].severity == Severity.INFO
    assert un["C9"].severity == Severity.WARNING and not un["C9"].data["customer_in_ar"]
    assert un["C9"].data["receipt_nos"] == ["R2"]
    i3 = next(x for x in _kind(f, "uncollected") if x.data["invoice"] == "I-3")
    assert i3.data["collected"] == 10.0
    assert f[0].data["unapplied_total"] == 170.0


def test_receipts_repeatable_and_via_engine():
    rows = [(date(2027, 1, 5), "R1", "C1", None, 120.0)]
    a = [(x.summary, x.row_refs, x.data) for x in _run_receipts(rows)]
    assert a == [(x.summary, x.row_refs, x.data) for x in _run_receipts(rows)]
    res = run_audit(
        AR,
        AR_ROLES,
        ["ar_subsequent_receipts"],
        {"ar_subsequent_receipts": {"as_of": "2026-12-31"}},
        {"receipts": (_cr(rows), CR_ROLES)},
    )
    assert res.results[0].findings[0].data["collected_total"] == 120.0
    for x in res.results[0].findings:
        json.dumps(x.data)


def test_confirmation_key_items_and_mus():
    f = ar_confirmation_sample(AR, AR_ROLES, {"key_threshold": 900, "n": 1, "seed": 1})
    s = f[0].data
    assert s["population_count"] == 3 and s["population_total"] == 1550.0
    assert s["key_count"] == 1 and s["key_total"] == 1000.0
    assert s["mus_interval"] == 550.0  # (300 + 250) / 1
    sel = {x.data["customer"]: x for x in f[1:]}
    assert sel["C3"].data["reason"] == "key"
    # start 73.9 (seed 1) falls in C1 (0-300); next point 623.9 is past C1+C2 (550)
    assert sel["C1"].data["reason"] == "mus" and sorted(sel["C1"].row_refs) == [1, 2]
    assert set(sel) == {"C1", "C3"}
    f2 = ar_confirmation_sample(AR, AR_ROLES, {"n": 3})
    c2 = next(x for x in f2[1:] if x.data["customer"] == "C2")
    assert c2.data["balance"] == 250.0 and sorted(c2.row_refs) == [3, 4]  # net of credit note
    assert f == ar_confirmation_sample(AR, AR_ROLES, {"key_threshold": 900, "n": 1, "seed": 1})


def test_confirmation_credit_balances_not_sampled():
    df = _ar(
        [
            ("C1", "A", "I-1", date(2026, 12, 1), 100.0),
            ("C2", "B", "CN-1", date(2026, 12, 1), -40.0),
        ]
    )
    f = ar_confirmation_sample(df, AR_ROLES, {})
    assert f[0].data["credit_customers"] == ["C2"]
    assert [x.data["customer"] for x in f[1:]] == ["C1"]
    assert f[1].data["customer_name"] == "A"
